"""Lanciatore desktop: backend locale su 127.0.0.1 (SQLite + worker) e finestra nativa."""
import logging
import os
import re
import secrets
import shutil
import socket
import threading
import time
import uuid
from pathlib import Path

import uvicorn

from . import desktop_license as dl


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait(port: int, timeout: float = 15.0) -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("Server locale non avviato")


def _install_secret(root) -> str:
    """Chiave di firma delle sessioni: una per installazione, creata al primo avvio, mai nel repo."""
    path = root / "secret.key"
    if not path.exists():
        path.write_text(secrets.token_urlsafe(48))
        os.chmod(path, 0o600)
    return path.read_text().strip()


def start_backend() -> tuple[int, str]:
    """Avvia server e worker. Restituisce porta e token della sessione."""
    token = secrets.token_urlsafe(32)  # un token per avvio: sblocca il canale /api/desktop/
    port = _free_port()
    root = dl.data_dir()
    root.mkdir(parents=True, exist_ok=True)
    os.environ.update({
        "DESKTOP_TOKEN": token,
        "SECRET_KEY": _install_secret(root),
        "DB_PATH": str(root / "vdp.sqlite3"),
        "DATA_DIR": str(root / "files"),
        "FONT_UPLOAD_DIR": str(root / "fonts"),
        "BASE_URL": f"http://127.0.0.1:{port}",
        "SECURE_COOKIE": "0",  # http://127.0.0.1: i cookie Secure non sono accettati dalle webview
    })
    # importati dopo aver impostato l'ambiente: i moduli leggono la configurazione all'import
    from . import engine, worker
    from .main import app

    threading.Thread(target=uvicorn.run, kwargs={"app": app, "host": "127.0.0.1", "port": port,
                                                 "log_level": "warning", "log_config": None},  # errori in vdp.log
                     daemon=True).start()
    threading.Thread(target=worker.main, daemon=True).start()
    _wait(port)
    threading.Thread(target=engine.warm_fonts, daemon=True).start()
    threading.Thread(target=dl.refresh, daemon=True).start()  # rinnovo del token, se c'è rete
    return port, token


def _dialog(kind: str, **kw):
    """Dialogo nativo di pywebview (OPEN/SAVE); restituisce un percorso o None se annullato."""
    import webview

    const = getattr(getattr(webview, "FileDialog", None), kind, None) or getattr(webview, f"{kind}_DIALOG")
    res = webview.windows[0].create_file_dialog(const, **kw)
    if not res:
        return None
    return Path(res if isinstance(res, str) else res[0])


def _stem(name: str) -> str:
    """Nome file sicuro, senza percorso né estensione .pdf/.vdp."""
    n = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", Path(str(name or "")).name).strip(" .")
    return re.sub(r"\.(pdf|vdp)$", "", n, flags=re.I)[:150]


def split_targets(src: str, folder: Path, stem: str, pages: int) -> list[Path]:
    """File che l'esportazione scriverà: uno solo, o uno ogni `pages` pagine (numero con zeri iniziali)."""
    import pikepdf

    with pikepdf.open(src) as pdf:
        total = len(pdf.pages)
    if not pages or pages >= total:
        return [folder / f"{stem}.pdf"]
    count = -(-total // pages)
    return [folder / f"{stem}_{n:0{len(str(count))}d}.pdf" for n in range(1, count + 1)]


def split_pdf(src: str, folder: Path, stem: str, pages: int) -> list[Path]:
    import pikepdf

    targets = split_targets(src, folder, stem, pages)
    if len(targets) == 1:
        shutil.copyfile(src, targets[0])
        return targets
    with pikepdf.open(src) as pdf:
        for n, path in enumerate(targets):
            with pikepdf.new() as part:
                part.pages.extend(pdf.pages[n * pages:(n + 1) * pages])
                part.save(path)
    return targets


def _tenant() -> str:
    from . import db
    with db.tx("WORKER") as q:
        return str(q("SELECT tenant_id FROM memberships ORDER BY role='owner' DESC LIMIT 1")[0]["tenant_id"])


PROJECT_TYPES = ("Lavoro VDP (*.vdp)",)


class DeskApi:
    """Esposta alla pagina come window.pywebview.api: dialoghi nativi che la webview non offre.
    Un link di download in WKWebView sostituirebbe la pagina, senza modo di tornare indietro."""

    def __init__(self):
        self._picked: Path | None = None  # file scelto con pick_project: open_project apre solo quello
        self._last: Path | None = None    # ultimo lavoro aperto o salvato: proposto al salvataggio
        self._outdir: Path | None = None  # ultima cartella di esportazione: riproposta

    def save_pdf(self, asset_id: str, name: str = "") -> dict:
        """Chiede dove salvare il PDF generato e lo copia lì."""
        from . import db
        try:
            aid = str(uuid.UUID(str(asset_id)))
        except ValueError:
            return {"error": "Identificativo non valido"}
        with db.tx("WORKER") as q:
            r = q("SELECT name, path FROM assets WHERE id=%s AND kind='output' AND path<>''", (aid,))
        if not r:
            return {"error": "File non più disponibile: generalo di nuovo"}
        stem = _stem(name) or Path(r[0]["name"]).stem
        kw = {"directory": str(self._outdir)} if self._outdir else {}
        dest = _dialog("SAVE", save_filename=stem + ".pdf", file_types=("PDF (*.pdf)",), **kw)
        if not dest:
            return {"cancelled": True}
        dest = dest if dest.suffix.lower() == ".pdf" else dest.with_name(dest.name + ".pdf")
        self._outdir = dest.parent
        try:
            shutil.copyfile(r[0]["path"], dest)
        except OSError as e:
            logging.exception("salvataggio fallito")
            return {"error": f"Salvataggio non riuscito: {e.strerror or e}"}
        return {"saved": str(dest)}

    def save_outputs(self, asset_id: str, name: str = "", pages: int = 0) -> dict:
        """Esporta il PDF generato col nome scelto, intero o diviso ogni `pages` pagine, più il report .txt."""
        import json

        import pikepdf

        from . import db
        try:
            aid = str(uuid.UUID(str(asset_id)))
            pages = max(0, int(pages or 0))
        except ValueError:
            return {"error": "Valore non valido"}
        with db.tx("WORKER") as q:
            r = q("SELECT name, path, meta FROM assets WHERE id=%s AND kind='output' AND path<>''", (aid,))
        if not r:
            return {"error": "File non più disponibile: generalo di nuovo"}
        meta = r[0]["meta"] if isinstance(r[0]["meta"], dict) else json.loads(r[0]["meta"] or "{}")
        kw = {"directory": str(self._outdir)} if self._outdir else {}
        dest = _dialog("SAVE", save_filename=(_stem(name) or "Nuovo documento") + ".pdf", file_types=("PDF (*.pdf)",), **kw)
        if not dest:
            return {"cancelled": True}
        folder, stem = dest.parent, _stem(dest.name)
        self._outdir = folder
        try:
            replaced = sum(p.exists() for p in split_targets(r[0]["path"], folder, stem, pages))
            targets = split_pdf(r[0]["path"], folder, stem, pages)
            if meta.get("report"):
                (folder / f"{stem}_report.txt").write_text(meta["report"], encoding="utf-8")
        except (OSError, pikepdf.PdfError) as e:
            logging.exception("esportazione fallita")
            return {"error": f"Salvataggio non riuscito: {getattr(e, 'strerror', None) or e}"}
        return {"saved": str(folder), "files": len(targets), "replaced": replaced}

    def save_project(self, manifest: dict, name: str = "Lavoro") -> dict:
        """Salva il lavoro (.vdp: ZIP con impostazioni e file) dove sceglie l'utente."""
        from . import project
        default = f"{_stem(name) or 'Nuovo documento'}.vdp"
        kw = {"directory": str(self._last.parent)} if self._last else {}
        dest = _dialog("SAVE", save_filename=default, file_types=PROJECT_TYPES, **kw)
        if not dest:
            return {"cancelled": True}
        dest = dest if dest.suffix.lower() == ".vdp" else dest.with_name(dest.name + ".vdp")
        try:
            project.pack(_tenant(), manifest, dest)
        except project.ProjectError as e:
            return {"error": str(e)}
        except OSError as e:
            logging.exception("salvataggio del lavoro fallito")
            return {"error": f"Salvataggio non riuscito: {e.strerror or e}"}
        self._last = dest
        return {"saved": str(dest)}

    def save_terms(self) -> dict:
        """Copia delle condizioni d'uso su supporto durevole, dove sceglie l'utente."""
        from . import terms

        dest = _dialog("SAVE", save_filename=f"Condizioni VDP v{terms.TERMS_VERSION}.html",
                       file_types=("Pagina HTML (*.html)",))
        if not dest:
            return {"cancelled": True}
        try:
            dest.write_text(terms.document(terms.accepted_at()), encoding="utf-8")
        except OSError as e:
            return {"error": f"Salvataggio non riuscito: {e.strerror or e}"}
        return {"saved": str(dest)}

    def quit(self) -> None:
        """Rifiuto delle condizioni d'uso: chiude l'app."""
        import webview

        for w in list(webview.windows):
            w.destroy()

    def pick_project(self) -> dict:
        """Primo passo di Apri: solo la scelta del file. L'interfaccia chiude il lavoro aperto solo dopo."""
        path = _dialog("OPEN", file_types=PROJECT_TYPES + ("Tutti i file (*.*)",))
        self._picked = path
        return {"path": str(path)} if path else {"cancelled": True}

    def open_project(self) -> dict:
        """Secondo passo di Apri: reimporta i file del lavoro scelto e restituisce il progetto."""
        from . import project, terms

        src, self._picked = self._picked, None
        if not src:
            return {"error": "Nessun lavoro scelto"}
        if not terms.accepted():
            return {"error": "Accetta le condizioni d'uso per continuare"}
        try:
            body = project.open_file(_tenant(), src)
        except ValueError as e:  # ProjectError e RenderError: messaggi per l'utente
            return {"error": str(e)}
        except Exception:
            logging.exception("apertura del lavoro fallita")
            return {"error": "Apertura non riuscita: file danneggiato o illeggibile"}
        self._last = src
        return {"project": body, "name": src.name}


def _log_to_file() -> None:
    """App senza console: errori in <dati>/vdp.log, l'unico modo di diagnosticare un avvio fallito."""
    root = dl.data_dir()
    root.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=root / "vdp.log", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def selftest() -> None:
    """Avvia il backend dell'app compilata e ne verifica le pagine: usato dalla CI, senza finestra."""
    import http.cookiejar
    import urllib.request

    import webview  # noqa: F401  verifica che la webview sia nel pacchetto

    port, token = start_backend()
    base = f"http://127.0.0.1:{port}"
    web = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    for path in ("/static/app.js", f"/desk/enter?t={token}", "/", "/api/desktop/license"):
        with web.open(base + path, timeout=10) as r:
            assert r.status == 200, (path, r.status)
    # motori nel pacchetto: un PDF generato, letto da pikepdf e rasterizzato da PDFium
    from reportlab.pdfgen import canvas

    from .main import rasterize
    pdf = dl.data_dir() / "selftest.pdf"
    c = canvas.Canvas(str(pdf))
    c.drawString(72, 720, "VDP")
    c.save()
    assert rasterize(pdf, 1, 36).startswith(b"\x89PNG")
    # font: quello predefinito è nel pacchetto; quelli del computer si leggono dalle cartelle di sistema
    from . import engine
    assert engine._font("DejaVuSans") == "DejaVuSans"
    print("font disponibili:", len(engine.font_names()))
    print("selftest OK", base)


def main() -> None:
    _log_to_file()
    try:
        import webview  # solo nel desktop: i test e la CI non richiedono una GUI

        port, token = start_backend()
        logging.info("backend su 127.0.0.1:%s", port)
        webview.create_window("VDP", f"http://127.0.0.1:{port}/desk/enter?t={token}",
                              width=1280, height=860, min_size=(1024, 700), js_api=DeskApi())
        webview.start()
    except Exception:
        logging.exception("avvio fallito")
        raise
