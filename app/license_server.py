"""Server di licenza: attivazione, rinnovo, disattivazione e gestione da riga di comando.

Chiave privata in LICENSE_PRIVATE_KEY (seed Ed25519 in base64). Mai nel repo.
Uso CLI: python -m app.license_server {keygen|create|seats|free} ...
"""
import argparse
import base64
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse

from . import db, license as lic

MACHINE_RE = re.compile(r"^[0-9a-f]{64}$")


def fail(msg: str, code: int = 400):
    raise HTTPException(code, msg)


def _private_key() -> Ed25519PrivateKey:
    raw = os.environ.get("LICENSE_PRIVATE_KEY", "")
    if not raw:
        raise RuntimeError("LICENSE_PRIVATE_KEY non impostata")
    return Ed25519PrivateKey.from_private_bytes(base64.b64decode(raw))


def _fields(b: dict) -> tuple[str, str]:
    key, machine = str(b.get("key", "")), str(b.get("machine", ""))
    if not (8 <= len(key) <= 64) or not MACHINE_RE.match(machine):
        fail("Richiesta non valida")
    return lic.key_hash(key), machine


def _claim(kh: str, machine: str, refresh: bool) -> str:
    """Assegna o rinnova un posto. Le scritture avvengono nella stessa transazione del lock sulla licenza."""
    with db.tx("AUTH") as q:
        rows = q("SELECT tenant_id, seats, expires_at FROM licenses "
                 "WHERE key_hash=%s AND revoked_at IS NULL AND expires_at>now() FOR UPDATE", (kh,))
        if not rows:
            fail("Chiave non valida o scaduta", 403)
        license_row = rows[0]
        active = {r["machine_hash"] for r in q("SELECT machine_hash FROM activations WHERE key_hash=%s", (kh,))}
        decision = lic.seat_decision(license_row["seats"], active, machine)
        if refresh and decision != "existing":  # il rinnovo non assegna mai nuovi posti
            fail("Installazione non attivata", 403)
        if decision == "full":
            fail("Nessun posto disponibile: disattiva un'altra installazione", 409)
        if decision == "new":
            q("INSERT INTO activations(key_hash, machine_hash) VALUES (%s,%s)", (kh, machine))
        else:
            q("UPDATE activations SET last_seen=now() WHERE key_hash=%s AND machine_hash=%s", (kh, machine))
    return lic.issue(_private_key(), tenant=str(license_row["tenant_id"]), machine=machine,
                     license_expires=db.epoch(license_row["expires_at"]), now=int(time.time()))


async def activate(request: Request):
    kh, machine = _fields(await _json(request))
    token = await run_in_threadpool(_claim, kh, machine, False)
    return JSONResponse({"token": token, "offline_days": lic.OFFLINE_DAYS})


async def refresh(request: Request):
    kh, machine = _fields(await _json(request))
    token = await run_in_threadpool(_claim, kh, machine, True)
    return JSONResponse({"token": token, "offline_days": lic.OFFLINE_DAYS})


async def deactivate(request: Request):
    kh, machine = _fields(await _json(request))

    def release():
        with db.tx("AUTH") as q:
            q("DELETE FROM activations WHERE key_hash=%s AND machine_hash=%s", (kh, machine))

    await run_in_threadpool(release)
    return JSONResponse({"ok": True})


PREFIX_RE = re.compile(r"^[0-9a-f]{12,64}$")


async def seats(request: Request):
    """Elenco installazioni. La chiave di licenza è la credenziale: nessun dato personale."""
    kh = lic.key_hash(str((await _json(request)).get("key", "")))

    def rows():
        with db.tx("AUTH") as q:
            return [{"prefix": r["machine_hash"][:12], "activated_at": str(r["activated_at"])[:16],
                     "last_seen": str(r["last_seen"])[:16]}
                    for r in q("SELECT machine_hash, activated_at, last_seen FROM activations "
                               "WHERE key_hash=%s ORDER BY activated_at", (kh,))]

    return JSONResponse({"seats": await run_in_threadpool(rows)})


async def free_seat(request: Request):
    b = await _json(request)
    kh = lic.key_hash(str(b.get("key", "")))
    prefix = str(b.get("prefix", "")).lower()
    if not PREFIX_RE.match(prefix):
        fail("Installazione non valida")

    def release():
        with db.tx("AUTH") as q:
            return q("DELETE FROM activations WHERE key_hash=%s AND machine_hash LIKE %s RETURNING machine_hash",
                     (kh, prefix + "%"))

    if not await run_in_threadpool(release):
        fail("Installazione non trovata", 404)
    return JSONResponse({"ok": True})


PORTAL = """<!doctype html><html lang="it"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Licenze VDP</title>
<style>body{font:16px system-ui,sans-serif;max-width:640px;margin:2rem auto;padding:0 16px;color:#1a1a1a}
input,button{font:inherit;padding:.5rem;margin:.25rem 0}input{width:100%;box-sizing:border-box}
table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:.4rem;border-bottom:1px solid #ddd}
.err{color:#b00020}</style></head><body>
<h1>Installazioni attive</h1>
<form id="f"><input name="key" placeholder="VDP-XXXX-XXXX-XXXX-XXXX" autocomplete="off" required>
<button>Mostra</button></form><p id="msg" class="err"></p><div id="out"></div>
<script>
const $=s=>document.querySelector(s);
function cell(t){const td=document.createElement("td");td.textContent=t;return td}
async function post(url,body){const r=await fetch(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
 const j=await r.json().catch(()=>({}));if(!r.ok)throw new Error(j.error||"Errore "+r.status);return j}
let key="";
async function show(){
 const {seats}=await post("/api/license/seats",{key});
 const t=document.createElement("table");
 t.innerHTML="<tr><th>Installazione</th><th>Attivata</th><th>Ultimo accesso (UTC)</th><th></th></tr>";
 for(const s of seats){const tr=document.createElement("tr");
  tr.append(cell(s.prefix),cell(s.activated_at),cell(s.last_seen));
  const td=document.createElement("td");const b=document.createElement("button");b.textContent="Libera";
  b.onclick=async()=>{try{await post("/api/license/free",{key,prefix:s.prefix});await show()}catch(e){$("#msg").textContent=e.message}};
  td.append(b);tr.append(td);t.append(tr)}
 $("#out").replaceChildren(seats.length?t:document.createTextNode("Nessuna installazione attiva."));
}
$("#f").onsubmit=async e=>{e.preventDefault();$("#msg").textContent="";key=e.target.key.value.trim();
 try{await show()}catch(err){$("#msg").textContent=err.message;$("#out").replaceChildren()}};
</script></body></html>"""


async def portal(request: Request):
    return HTMLResponse(PORTAL, headers={"Content-Security-Policy": "default-src 'self' 'unsafe-inline'"})


async def _json(request: Request) -> dict:
    try:
        b = await request.json()
    except ValueError:
        fail("JSON non valido")
    return b if isinstance(b, dict) else fail("JSON non valido")


# ---- amministrazione (CLI) -------------------------------------------------

def _cli(argv: list[str]) -> None:
    p = argparse.ArgumentParser(prog="python -m app.license_server")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("keygen", help="genera la coppia di chiavi di firma")
    c = sub.add_parser("create", help="crea una licenza e stampa la chiave (mostrata una sola volta)")
    c.add_argument("--tenant", required=True)
    c.add_argument("--seats", type=int, default=3)
    c.add_argument("--days", type=int, default=365)
    s = sub.add_parser("seats", help="elenca le installazioni attive")
    s.add_argument("key")
    f = sub.add_parser("free", help="libera un posto (prefisso dell'hash installazione)")
    f.add_argument("key")
    f.add_argument("machine_prefix")
    a = p.parse_args(argv)

    if a.cmd == "keygen":
        priv = Ed25519PrivateKey.generate()
        seed = priv.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                                  serialization.NoEncryption())
        pub = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        print(f"LICENSE_PRIVATE_KEY={base64.b64encode(seed).decode()}  # solo sul server")
        print(f"pubkey (da inserire nel client): {base64.b64encode(pub).decode()}")
    elif a.cmd == "create":
        key = lic.new_key()
        with db.tx("AUTH") as q:
            expires = datetime.now(timezone.utc) + timedelta(days=a.days)
            q("INSERT INTO licenses(key_hash, tenant_id, seats, expires_at) VALUES (%s,%s,%s,%s)",
              (lic.key_hash(key), a.tenant, a.seats, expires.strftime("%Y-%m-%d %H:%M:%S")))
        print(key)
    elif a.cmd == "seats":
        with db.tx("AUTH") as q:
            for r in q("SELECT a.machine_hash, a.activated_at, a.last_seen FROM activations a "
                       "JOIN licenses l USING (key_hash) WHERE l.key_hash=%s", (lic.key_hash(a.key),)):
                print(r["machine_hash"], r["activated_at"], r["last_seen"])
    elif a.cmd == "free":
        with db.tx("AUTH") as q:
            n = q("DELETE FROM activations WHERE key_hash=%s AND machine_hash LIKE %s RETURNING machine_hash",
                  (lic.key_hash(a.key), a.machine_prefix + "%"))
        print(f"liberati: {len(n)}")


if __name__ == "__main__":
    _cli(sys.argv[1:])
