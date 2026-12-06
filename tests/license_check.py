"""Integrazione licenze contro PostgreSQL reale e il server avviato da run.sh."""
import base64
import json
import os
import urllib.error
import urllib.request

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization

from app import db, license as lic

API = "http://127.0.0.1:8765/api/license"


def post(path, body):
    req = urllib.request.Request(f"{API}/{path}", json.dumps(body).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


with db.tx("AUTH") as q:
    tid = q("INSERT INTO tenants(name) VALUES ('Licenze test') RETURNING id")[0]["id"]
key = lic.new_key()
with db.tx("AUTH") as q:
    q("INSERT INTO licenses(key_hash, tenant_id, seats, expires_at) VALUES (%s,%s,3, now()+interval '365 days')",
      (lic.key_hash(key), tid))
m = [lic.machine_hash(f"pc-{i}") for i in range(1, 5)]

s, r = post("activate", {"key": key, "machine": m[0]}); assert s == 200, r
pub = Ed25519PrivateKey.from_private_bytes(base64.b64decode(os.environ["LICENSE_PRIVATE_KEY"])).public_key()
assert lic.verify(r["token"], pub, m[0], int(__import__("time").time())) == "active"
assert post("activate", {"key": key, "machine": m[1]})[0] == 200
assert post("activate", {"key": key, "machine": m[2]})[0] == 200
s, r = post("activate", {"key": key, "machine": m[3]}); assert s == 409, (s, r)      # 3 posti pieni
assert post("refresh", {"key": key, "machine": m[0]})[0] == 200                       # rinnovo di un posto esistente
assert post("refresh", {"key": key, "machine": m[3]})[0] == 403                       # non attivata
assert post("deactivate", {"key": key, "machine": m[0]})[0] == 200                    # libera un posto
assert post("activate", {"key": key, "machine": m[3]})[0] == 200                      # ora c'è spazio
assert post("activate", {"key": key, "machine": m[0]})[0] == 409                      # di nuovo pieno
assert post("activate", {"key": "VDP-NON-VALIDA-0000", "machine": m[0]})[0] == 403
assert post("activate", {"key": key, "machine": "zz"})[0] == 400
# web area: elenco e liberazione tramite prefisso
s, r = post("seats", {"key": key}); assert s == 200 and len(r["seats"]) == 3, r
assert post("free", {"key": key, "prefix": m[3][:12]})[0] == 200                     # libera m[3]
assert post("free", {"key": key, "prefix": m[3][:12]})[0] == 404                     # già libero
assert post("free", {"key": key, "prefix": "zz"})[0] == 400
assert post("seats", {"key": "VDP-NON-VALIDA-0000"})[0] == 200                       # chiave errata: nessun posto
assert post("seats", {"key": "VDP-NON-VALIDA-0000"})[1]["seats"] == []
assert post("activate", {"key": key, "machine": m[1]})[0] == 200                     # posto liberato dal portale
print("License OK")
