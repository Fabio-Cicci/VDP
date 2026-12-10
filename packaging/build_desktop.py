"""Compila l'app desktop con PyInstaller. PyInstaller non fa cross-compile: eseguire su macOS per macOS, su Windows per Windows.
macOS: app firmata ad hoc e VDP-<architettura>.dmg; Windows: cartella dist/VDP con VDP.exe."""
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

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
    "--hidden-import", "uvicorn.loops.auto", "--hidden-import", "uvicorn.protocols.http.auto",
    "packaging/entry.py",
]
subprocess.run(cmd, check=True, cwd=ROOT)

if sys.platform == "darwin":
    app = ROOT / "dist" / "VDP.app"
    # firma ad hoc coerente di tutto il pacchetto: senza, macOS può dichiarare l'app "danneggiata"
    subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(app)], check=True)
    subprocess.run(["codesign", "--verify", "--deep", "--strict", str(app)], check=True)
    arch = "AppleSilicon" if platform.machine() == "arm64" else "Intel"
    stage = ROOT / "dmg"
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir()
    subprocess.run(["cp", "-R", str(app), str(stage)], check=True)
    (stage / "Applicazioni").symlink_to("/Applications")
    subprocess.run(["hdiutil", "create", "-volname", "VDP", "-srcfolder", str(stage), "-format", "UDZO", "-ov",
                    str(ROOT / f"VDP-{arch}.dmg")], check=True)
    shutil.rmtree(stage, ignore_errors=True)
