"""Licenze: token firmati Ed25519, verificabili offline dal desktop.

Il server firma con la chiave privata; il client ha solo la pubblica.
Un token vale al massimo OFFLINE_DAYS dall'ultimo rinnovo online.
"""
import base64
import hashlib
import json
import re
import secrets

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

OFFLINE_DAYS = 60
TOKEN_SECONDS = OFFLINE_DAYS * 86400
KEY_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # niente caratteri ambigui (0/O, 1/I)


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def new_key() -> str:
    """Chiave leggibile: VDP-XXXX-XXXX-XXXX-XXXX."""
    groups = ["".join(secrets.choice(KEY_ALPHABET) for _ in range(4)) for _ in range(4)]
    return "VDP-" + "-".join(groups)


def key_hash(key: str) -> str:
    """Hash della chiave normalizzata: la chiave in chiaro non viene mai salvata."""
    return hashlib.sha256(re.sub(r"[^A-Z0-9]", "", key.upper()).encode()).hexdigest()


def machine_hash(raw_id: str) -> str:
    """Identificatore di installazione: hash dell'ID di piattaforma, mai il valore grezzo."""
    return hashlib.sha256(b"vdp-machine:" + raw_id.strip().encode()).hexdigest()


def issue(priv: Ed25519PrivateKey, *, tenant: str, machine: str, license_expires: int, now: int) -> str:
    """Token = corpo.firma. La scadenza non supera mai la scadenza commerciale della licenza."""
    claims = {"t": tenant, "m": machine, "iat": now, "exp": min(now + TOKEN_SECONDS, license_expires)}
    body = _b64(json.dumps(claims, separators=(",", ":"), sort_keys=True).encode())
    return f"{body}.{_b64(priv.sign(body.encode()))}"


def verify(token: str, pub: Ed25519PublicKey, machine: str, now: int) -> str:
    """'active' entro la scadenza, 'readonly' oltre. ValueError se firma o installazione non corrispondono."""
    try:
        body, sig = token.split(".")
        pub.verify(_unb64(sig), body.encode())
        claims = json.loads(_unb64(body))
    except (ValueError, InvalidSignature) as e:
        raise ValueError("Token non valido") from e
    if claims.get("m") != machine:
        raise ValueError("Token di un'altra installazione")
    return "active" if now < claims["exp"] else "readonly"


def seat_decision(seats: int, active: set[str], machine: str) -> str:
    """'existing' se l'installazione ha già un posto, 'new' se c'è spazio, 'full' altrimenti."""
    if machine in active:
        return "existing"
    return "new" if len(active) < seats else "full"
