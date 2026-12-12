"""Client di licenza del desktop: attivazione, verifica offline, rinnovo, disattivazione.

Il file di licenza contiene chiave e token. Resta nella cartella utente, mai nel repo.
"""
import base64
import functools
import json
import math
import os
import platform
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from . import license as lic

APP_NAME = "VDP"
DEFAULT_SERVER = os.environ.get("VDP_LICENSE_SERVER", "https://vdp.example.com")
TRIAL_DAYS = int(os.environ.get("VDP_TRIAL_DAYS", "10"))  # prova offline dal primo avvio; 0 = nessuna prova
# Procedura di licenza sospesa: attiva solo con VDP_LICENSE_ENFORCE=1
ENFORCE = os.environ.get("VDP_LICENSE_ENFORCE") == "1"
CLOCK_SKEW = 86400  # tolleranza per l'orologio riportato indietro


def data_dir() -> Path:
    if os.environ.get("VDP_HOME"):  # override per test e installazioni portabili
        return Path(os.environ["VDP_HOME"])
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home())) / APP_NAME
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "vdp"


def license_file() -> Path:
    return data_dir() / "license.json"


def public_key() -> Ed25519PublicKey:
    """Chiave pubblica incorporata nel client. Solo lettura: la privata non esce mai dal server."""
    raw = os.environ.get("LICENSE_PUBLIC_KEY") or (Path(__file__).parent / "license_pubkey.b64").read_text().strip()
    return Ed25519PublicKey.from_public_bytes(base64.b64decode(raw))


@functools.lru_cache(maxsize=1)  # ioreg/reg costano decine di ms: una volta per processo
def _raw_machine_id() -> str:
    if sys.platform == "darwin":
        out = subprocess.run(["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
                             capture_output=True, text=True, check=True).stdout
        m = re.search(r'"IOPlatformUUID" = "([^"]+)"', out)
    elif sys.platform == "win32":
        out = subprocess.run(["reg", "query", r"HKLM\SOFTWARE\Microsoft\Cryptography", "/v", "MachineGuid"],
                             capture_output=True, text=True, check=True).stdout
        m = re.search(r"MachineGuid\s+REG_SZ\s+(\S+)", out)
    else:
        m = None
        for p in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
            if Path(p).exists():
                return Path(p).read_text().strip()
    if not m:
        raise RuntimeError("Identificativo di installazione non disponibile")
    return m.group(1)


def machine() -> str:
    """Hash dell'ID di piattaforma: è quello che il server conserva."""
    return lic.machine_hash(_raw_machine_id())


def _read() -> dict | None:
    try:
        return json.loads(license_file().read_text())
    except (OSError, ValueError):
        return None


def _write(data: dict, path: Path | None = None) -> None:
    path = path or license_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    tmp.write_text(json.dumps(data))
    tmp.replace(path)


def _post(server: str, path: str, body: dict) -> dict:
    req = urllib.request.Request(f"{server}/api/license/{path}", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        detail = json.loads(e.read() or b"{}").get("error", "Errore del server di licenza")
        raise LicenseError(detail) from e


class LicenseError(Exception):
    """Errore comunicato dal server (chiave, posti) o dalla verifica del token."""


class Offline(Exception):
    """Server non raggiungibile: non è un errore di licenza."""


def trial(now: int) -> dict:
    """Prova senza server: TRIAL_DAYS dal primo avvio. 'trial' (scritture permesse) o 'expired'.

    Limite: senza server la data d'inizio resta in un file locale; cancellando la cartella dati
    (e quindi anche il database) la prova riparte.
    """
    if TRIAL_DAYS <= 0:
        return {"state": "none"}
    path = data_dir() / "trial.json"
    try:
        t = json.loads(path.read_text())
        start, seen = int(t["start"]), int(t["seen"])
    except FileNotFoundError:
        start = seen = now
        _write({"start": start, "seen": seen}, path)
    except (OSError, ValueError, KeyError, TypeError):
        return {"state": "expired"}  # file manomesso o illeggibile: nessuna prova
    if now + CLOCK_SKEW < seen:
        return {"state": "expired"}  # orologio riportato indietro
    if now - seen > 3600:  # al massimo una scrittura l'ora: status() gira a ogni richiesta di scrittura
        _write({"start": start, "seen": now}, path)
    left = start + TRIAL_DAYS * 86400 - now
    if left <= 0:
        return {"state": "expired"}
    return {"state": "trial", "days_left": math.ceil(left / 86400)}


def status(now: int | None = None) -> dict:
    """Stato locale senza rete: 'trial', 'expired', 'none', 'active', 'readonly' o 'invalid'."""
    if not ENFORCE:
        return {"state": "active"}
    data = _read()
    if not data:
        return trial(now or int(time.time()))
    try:
        state = lic.verify(data["token"], public_key(), machine(), now or int(time.time()))
    except (ValueError, KeyError, OSError):  # OSError: chiave pubblica o ID macchina mancanti
        return {"state": "invalid"}
    return {"state": state}


def activate(key: str, server: str = DEFAULT_SERVER) -> dict:
    body = {"key": key, "machine": machine()}
    try:
        res = _post(server, "activate", body)
    except (urllib.error.URLError, OSError) as e:
        raise Offline("Impossibile contattare il server di licenza") from e
    _write({"key": key, "token": res["token"]})
    return status()


def refresh(server: str = DEFAULT_SERVER) -> dict:
    """Rinnovo a ogni avvio con rete. Offline il token resta quello salvato."""
    data = _read()
    if not data:
        return status()
    try:
        res = _post(server, "refresh", {"key": data["key"], "machine": machine()})
    except (urllib.error.URLError, OSError):
        return status()
    except LicenseError:
        # licenza revocata o posto perso: il token attuale non va più rinnovato
        return status()
    _write({"key": data["key"], "token": res["token"]})
    return status()


def deactivate(server: str = DEFAULT_SERVER) -> dict:
    """Libera il posto e rimuove la licenza locale. Offline il posto resta occupato: va liberato dal server."""
    data = _read()
    if data:
        try:
            _post(server, "deactivate", {"key": data["key"], "machine": machine()})
        except (urllib.error.URLError, OSError) as e:
            raise Offline("Connettiti per liberare il posto, poi riprova") from e
    license_file().unlink(missing_ok=True)
    return status()
