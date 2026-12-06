import base64
import hashlib
import hmac
import os
import secrets
import time

SESSION_SECONDS = 12 * 3600


def _secret() -> bytes:
    s = os.environ["SECRET_KEY"]
    if len(s) < 32:
        raise RuntimeError("SECRET_KEY deve avere almeno 32 caratteri")
    return s.encode()


def hash_password(pw: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}${h.hex()}"


def verify_password(pw: str, stored: str) -> bool:
    return hmac.compare_digest(hash_password(pw, bytes.fromhex(stored.split("$")[0])), stored)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def sign(user_id: str, tenant_id: str) -> str:
    body = f"{user_id}:{tenant_id}:{int(time.time()) + SESSION_SECONDS}"
    mac = hmac.new(_secret(), body.encode(), "sha256").hexdigest()
    return base64.urlsafe_b64encode(f"{body}:{mac}".encode()).decode()


def read(cookie: str) -> tuple[str, str] | None:
    try:
        user, tenant, exp, mac = base64.urlsafe_b64decode(cookie).decode().split(":")
        good = hmac.new(_secret(), f"{user}:{tenant}:{exp}".encode(), "sha256").hexdigest()
        if hmac.compare_digest(mac, good) and int(exp) > time.time():
            return user, tenant
    except (ValueError, UnicodeDecodeError):
        pass
    return None
