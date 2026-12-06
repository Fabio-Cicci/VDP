"""Compila l'app desktop con PyInstaller. PyInstaller non fa cross-compile: eseguire su macOS per macOS, su Windows per Windows."""
import subprocess
import sys

sep = ";" if sys.platform == "win32" else ":"  # separatore di --add-data per sistema
cmd = [
    sys.executable, "-m", "PyInstaller", "--noconfirm", "--windowed", "--name", "VDP",
    "--add-data", f"static{sep}static",
    "--add-data", f"fonts-ofl{sep}fonts-ofl",
    "--add-data", f"db/schema_sqlite.sql{sep}db",
    "--add-data", f"app/license_pubkey.b64{sep}app",
    "--collect-all", "webview",
    # ReportLab carica i moduli dei codici a barre per nome (exec) e usa i propri font: PyInstaller non li vede
    "--collect-all", "reportlab",
    # il desktop usa solo SQLite: libpq non serve e alzerebbe la versione minima di macOS
    "--exclude-module", "psycopg", "--exclude-module", "psycopg_binary", "--exclude-module", "psycopg_c",
    "--hidden-import", "uvicorn.loops.auto", "--hidden-import", "uvicorn.protocols.http.auto",
    "packaging/entry.py",
]
subprocess.run(cmd, check=True)
