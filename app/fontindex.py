"""Font del computer: elenco dei file attivi nel sistema operativo e cache persistente delle facce.

Elenco: macOS CoreText (system_profiler come ripiego), Windows registro di sistema, Linux fontconfig.
Cache: SQLite, chiave (percorso, mtime, dimensione): a ogni avvio si rileggono solo i file nuovi o modificati.
"""
import json
import logging
import os
import sqlite3
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

log = logging.getLogger("fonts")
VERSION = 1  # da incrementare quando cambia ciò che _faces() estrae: la cache si ricostruisce


# ---- font attivi nel sistema operativo ---------------------------------------
def _macos() -> list[Path]:
    try:
        from CoreText import CTFontManagerCopyAvailableFontURLs  # pyobjc-framework-CoreText

        return [Path(u.path()) for u in CTFontManagerCopyAvailableFontURLs() or []]
    except Exception:  # pyobjc assente: system_profiler elenca gli stessi file, più lentamente
        pass
    try:
        out = subprocess.run(["system_profiler", "-json", "SPFontsDataType"], capture_output=True, timeout=60).stdout
        return [Path(f["path"]) for f in json.loads(out).get("SPFontsDataType", []) if f.get("path")]
    except Exception:
        log.warning("elenco font di macOS non disponibile", exc_info=True)
        return []


def _windows() -> list[Path]:
    import winreg

    base = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    out: list[Path] = []
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):  # i font per utente hanno percorsi assoluti
        try:
            with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts") as key:
                for i in range(winreg.QueryInfoKey(key)[1]):
                    value = winreg.EnumValue(key, i)[1]
                    if isinstance(value, str):
                        p = Path(value)
                        out.append(p if p.is_absolute() else base / p)
        except OSError:
            continue
    return out


def _linux() -> list[Path]:
    try:
        out = subprocess.run(["fc-list", "--format", "%{file}\\n"], capture_output=True, text=True, timeout=30).stdout
        return [Path(x) for x in out.splitlines() if x]
    except Exception:  # fontconfig assente
        return []


_os_cache: tuple[float, list[Path]] = (0.0, [])
_os_lock = threading.Lock()


def os_font_files(ttl: float = 15.0) -> list[Path]:
    """File dei font attivi, compresi quelli attivati da Font Book, Adobe Fonts o gestori di font. Memorizzato per `ttl` s."""
    global _os_cache
    with _os_lock:
        if time.monotonic() - _os_cache[0] > ttl or not _os_cache[0]:
            probe = _macos if sys.platform == "darwin" else _windows if sys.platform == "win32" else _linux
            try:
                files = sorted({p for p in probe() if p.is_file()})
            except Exception:
                log.warning("elenco font del sistema non disponibile", exc_info=True)
                files = []
            _os_cache = (time.monotonic(), files)
        return _os_cache[1]


def forget_os_files() -> None:
    global _os_cache
    _os_cache = (0.0, [])


# ---- cache persistente --------------------------------------------------------
class FaceCache:
    """Facce di ogni file di font. `session()` carica la tabella una volta e salva solo le novità."""

    def __init__(self, db_path):
        self._db_path = db_path  # callable: il percorso può cambiare (variabili d'ambiente, test)
        self._lock = threading.Lock()

    @contextmanager
    def session(self, full: bool = True):
        """full=True: i file non visti nella sessione escono dalla cache (disinstallati)."""
        with self._lock:
            conn = self._open()
            rows: dict[str, tuple] = {}
            if conn:
                try:
                    rows = {r[0]: (r[1], r[2], r[3]) for r in conn.execute("SELECT path, mtime, size, faces FROM files")}
                except sqlite3.Error:
                    conn = self._close(conn)
            s = _Session(rows)
            try:
                yield s
            finally:
                if conn:
                    try:
                        with conn:
                            conn.executemany("INSERT OR REPLACE INTO files VALUES (?,?,?,?)", s.new)
                            if full and s.seen:
                                conn.executemany("DELETE FROM files WHERE path=?",
                                                 [(p,) for p in rows if p not in s.seen])
                    except sqlite3.Error:
                        log.warning("cache dei font non scrivibile", exc_info=True)
                    self._close(conn)

    def _open(self):
        try:
            path = Path(self._db_path())
            path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(path, timeout=10)
            conn.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v)")
            if (conn.execute("SELECT v FROM meta WHERE k='version'").fetchone() or (None,))[0] != VERSION:
                conn.execute("DROP TABLE IF EXISTS files")
                conn.execute("INSERT OR REPLACE INTO meta VALUES ('version', ?)", (VERSION,))
            conn.execute("CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, mtime INTEGER, size INTEGER, faces TEXT)")
            conn.commit()
            return conn
        except (sqlite3.Error, OSError):  # cartella non scrivibile: si lavora senza cache
            log.warning("cache dei font non disponibile", exc_info=True)
            return None

    @staticmethod
    def _close(conn):
        try:
            conn.close()
        except sqlite3.Error:
            pass


class _Session:
    def __init__(self, rows):
        self.rows, self.new, self.seen = rows, [], set()

    def get(self, path: Path, parse) -> list:
        """Facce del file (liste JSON); `parse(path)` solo se il file è nuovo o cambiato."""
        try:
            st = path.stat()
        except OSError:
            return []
        key = str(path)
        self.seen.add(key)
        hit = self.rows.get(key)
        if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
            return json.loads(hit[2])
        faces = [list(f) for f in parse(path)]
        self.new.append((key, st.st_mtime_ns, st.st_size, json.dumps(faces)))
        return faces
