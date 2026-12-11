"""Lanciatore desktop senza GUI: backend SQLite reale, worker, canale locale con token, sola lettura."""
import http.cookiejar
import json
import os
import urllib.error
import urllib.request

from app import desktop

port, token = desktop.start_backend()
base = f"http://127.0.0.1:{port}"
jar = http.cookiejar.CookieJar()


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar), _NoRedirect)


def call(method, path, body=None):
    headers = {"X-Requested-With": "vdp", "Content-Type": "application/json"}
    req = urllib.request.Request(base + path, json.dumps(body).encode() if body is not None else None,
                                 headers, method=method)
    try:
        with opener.open(req) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


assert call("GET", "/desk/enter?t=sbagliato")[0] == 403
assert call("GET", "/api/desktop/license")[0] == 403                       # senza cookie: negato
status, _ = call("GET", f"/desk/enter?t={token}")
assert status == 200 and any(c.name == "vdp_desk" for c in jar), status    # cookie del canale locale
s, body = call("GET", "/api/desktop/license")
assert s == 200 and json.loads(body) == {"state": "trial", "days_left": 10}, body   # prova offline al primo avvio
assert json.loads(call("GET", "/api/desktop/setup")[1]) == {"needed": False, "auto": True}  # accesso automatico
assert call("POST", "/api/desktop/setup", {"email": "b@test.local", "password": "password-lunga-1"})[0] == 409
status, _ = call("GET", f"/desk/enter?t={token}")
assert status == 200                                                       # secondo avvio: stesso titolare
s, body = call("GET", "/api/me")
assert s == 200 and json.loads(body)["role"] == "owner", body              # SQLite + cliente creato
assert json.loads(call("GET", "/api/desktop/terms")[1])["accepted"] is False  # condizioni d'uso
assert call("POST", "/api/jobs", {"input_id": "x"})[0] == 403              # niente scritture prima di accettarle
assert call("POST", "/api/desktop/terms", {"version": 3, "specific": False, "risk": True})[0] == 400
assert call("POST", "/api/desktop/terms", {"version": 3, "specific": True, "risk": False})[0] == 400
assert call("POST", "/api/desktop/terms", {"version": 3, "specific": True, "risk": True})[0] == 200
DEFAULT_PREFS = {"lang": "it", "units": "mm", "paper": "eu", "bleed_mode": "existing", "bleed": 0.0, "icc": "auto"}
assert json.loads(call("GET", "/api/desktop/prefs")[1]) == DEFAULT_PREFS                                   # preferenze
call("POST", "/api/desktop/prefs", {"lang": "de", "units": "in", "paper": "xx"})                          # valore ignoto: scartato
call("POST", "/api/desktop/prefs", {"bleed": 3, "bleed_mode": "mirror"})
call("POST", "/api/desktop/prefs", {"icc": "../etc"})                                                    # id non valido: scartato
call("POST", "/api/desktop/prefs", {"bleed": 99})                                                          # oltre il limite: scartato
assert json.loads(call("GET", "/api/desktop/prefs")[1]) == {**DEFAULT_PREFS, "lang": "de", "units": "in", "bleed": 3.0, "bleed_mode": "mirror"}
s, body = call("POST", "/api/jobs", {"input_id": "x"})
assert s != 402, (s, body)                                                 # in prova si scrive
import pathlib, tempfile                                                    # Chiudi: file del lavoro cancellati
from app import db
f = pathlib.Path(tempfile.mkdtemp()) / "lavoro.pdf"
f.write_bytes(b"%PDF-1.4")
with db.tx("WORKER") as q:
    t = q("SELECT tenant_id FROM memberships LIMIT 1")[0]["tenant_id"]
    q("INSERT INTO assets(id,tenant_id,kind,name,path,bytes) VALUES (%s,%s,'pdf','lavoro.pdf',%s,8)",
      ("00000000-0000-4000-8000-000000000001", t, str(f)))
s, body = call("POST", "/api/desktop/close", {})
assert s == 200 and json.loads(body)["closed"] >= 1 and not f.exists(), body
assert json.loads(call("GET", "/api/assets")[1]) == []                     # nessun file nel menu
from app import desktop_license as dl                                      # prova scaduta da 1 giorno
dl._write({"start": int(__import__("time").time()) - 11 * 86400, "seen": int(__import__("time").time())},
          dl.data_dir() / "trial.json")
assert json.loads(call("GET", "/api/desktop/license")[1])["state"] == "expired"
s, body = call("POST", "/api/jobs", {"input_id": "x"})
assert s == 402, (s, body)                                                 # sola lettura dopo la prova
# .vdp trascinato nella finestra: apertura come «Apri…»
from pathlib import Path
from app import project
vdp = Path(os.environ["VDP_HOME"]) / "prova.vdp"
project.pack(str(t), {"editor": {"elements": [], "docName": "Prova"}}, vdp)
def drop(data, name="prova.vdp"):
    b = "XBOUNDARY"
    body = (f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n\r\n').encode() + data + f"\r\n--{b}--\r\n".encode()
    req = urllib.request.Request(base + "/api/desktop/open", body, {"Content-Type": f"multipart/form-data; boundary={b}"}, method="POST")
    try:
        with opener.open(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())
s, r = drop(vdp.read_bytes())
assert s == 200 and r["project"]["editor"]["docName"] == "Prova" and r["name"] == "prova.vdp", (s, r)
assert drop(b"non e' uno zip")[0] == 400
print("Desktop smoke OK")
os._exit(0)
