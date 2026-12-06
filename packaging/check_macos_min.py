"""Versione minima di macOS di ogni binario nell'app (LC_BUILD_VERSION / LC_VERSION_MIN_MACOSX).

Uso: python packaging/check_macos_min.py "dist/VDP.app" 10.15   # esce con 1 se un binario richiede di più
     python packaging/check_macos_min.py "dist/VDP.app" report  # solo elenco
"""
import subprocess
import sys
from pathlib import Path

MACHO = {b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca"}  # 64/32 bit, fat


def is_macho(path: Path) -> bool:
    try:
        with path.open("rb") as f:
            return f.read(4) in MACHO
    except OSError:
        return False


def minos(path: Path) -> list[str]:
    """Una versione per architettura (i file fat ne hanno più d'una)."""
    lines = subprocess.run(["otool", "-l", str(path)], capture_output=True, text=True).stdout.splitlines()
    found = []
    for i, line in enumerate(lines):
        key = {"cmd LC_BUILD_VERSION": "minos", "cmd LC_VERSION_MIN_MACOSX": "version"}.get(line.strip())
        if key:
            for nxt in lines[i + 1:i + 6]:
                parts = nxt.split()
                if parts and parts[0] == key:
                    found.append(parts[1])
                    break
    return found


def as_tuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split("."))


def main(root: str, limit: str) -> int:
    rows = []
    for path in sorted(Path(root).rglob("*")):
        if path.is_file() and not path.is_symlink() and is_macho(path):
            vers = minos(path)
            if vers:
                rows.append((max(vers, key=as_tuple), path.relative_to(root)))
    if not rows:
        print("Nessun binario Mach-O trovato")
        return 1
    rows.sort(key=lambda r: as_tuple(r[0]), reverse=True)
    for v, p in rows[:25]:
        print(f"{v:>8}  {p}")
    top = rows[0][0]
    print(f"Binari: {len(rows)} · versione minima richiesta dall'app: macOS {top}")
    if limit == "report":
        return 0
    bad = [r for r in rows if as_tuple(r[0]) > as_tuple(limit)]
    for v, p in bad:
        print(f"::error::{p} richiede macOS {v} (limite {limit})")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
