"""Condizioni d'uso dell'app desktop: accettazione obbligatoria al primo avvio e a ogni nuova versione.

Il testo è static/termini.html. Si registrano versione, impronta del testo e data: un testo cambiato
senza aggiornare la versione richiede comunque una nuova accettazione. A prova del contenuto accettato
si conservano una copia del testo e un registro di tutte le accettazioni (solo in aggiunta).
"""
import hashlib
import json
import platform
import time
from pathlib import Path

from . import desktop_license as dl

TERMS_VERSION = 3
TEXT = Path(__file__).resolve().parent.parent / "static" / "termini.html"


def digest() -> str:
    return hashlib.sha256(TEXT.read_bytes()).hexdigest()


def _file() -> Path:
    return dl.data_dir() / "terms.json"


def accepted() -> bool:
    try:
        t = json.loads(_file().read_text())
    except (OSError, ValueError):
        return False
    return (t.get("version") == TERMS_VERSION and t.get("sha256") == digest()
            and t.get("specific") is True and t.get("risk") is True)


def document(accepted_at: int | None = None) -> str:
    """Testo completo come pagina autonoma: la copia che l'Utente salva o che resta come prova."""
    when = time.strftime("%d/%m/%Y %H:%M:%S", time.localtime(accepted_at)) if accepted_at else "non ancora accettate"
    return ("<!doctype html><meta charset=utf-8><title>Condizioni d'uso di VDP Studio</title>"
            "<style>body{font:15px/1.5 system-ui,sans-serif;max-width:46em;margin:2em auto;padding:0 1em}"
            ".terms-key{border-left:4px solid #e0a400;padding-left:1em}</style>"
            f"<h1>Condizioni d'uso di VDP Studio</h1>{TEXT.read_text(encoding='utf-8')}"
            f"<hr><p>Versione {TERMS_VERSION} · impronta SHA-256 {digest()} · accettazione: {when}</p>")


def accepted_at() -> int | None:
    try:
        return json.loads(_file().read_text()).get("accepted_at") if accepted() else None
    except (OSError, ValueError):
        return None


def accept(version: int, specific: bool, risk: bool) -> None:
    """Accettazione, assunzione del rischio d'uso e approvazione specifica (artt. 1341-1342 c.c.)."""
    if version != TERMS_VERSION:
        raise ValueError("Le condizioni sono cambiate: rileggile prima di accettare")
    if risk is not True:
        raise ValueError("Serve la dichiarazione di uso a proprio rischio")
    if specific is not True:
        raise ValueError("Serve anche l'approvazione specifica delle clausole indicate")
    now = int(time.time())
    rec = {"version": TERMS_VERSION, "sha256": digest(), "specific": True, "risk": True,
           "accepted_at": now, "platform": platform.platform()}
    d = _file().parent
    d.mkdir(parents=True, exist_ok=True)
    (d / f"terms-v{TERMS_VERSION}-accettate.html").write_text(document(now), encoding="utf-8")
    with (d / "terms-log.jsonl").open("a", encoding="utf-8") as log:  # registro: solo in aggiunta
        log.write(json.dumps(rec) + "\n")
    _file().write_text(json.dumps(rec))

