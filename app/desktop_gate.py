"""Guardia desktop: sola lettura senza licenza attiva, e canale locale protetto da token.

Attiva solo con DESKTOP_TOKEN impostato (dal lanciatore). Il server SaaS non la usa.
"""
import hmac
import json
import re
import os
import secrets
import uuid
from pathlib import Path

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Route

from . import auth, db, terms
from . import desktop_license as dl

WRITE = {"POST", "PUT", "PATCH", "DELETE"}
WRITABLE = {"active", "trial"}  # licenza attiva o prova offline in corso
COOKIE = "vdp_desk"
# versione di prova: niente credenziali, si entra con un titolare locale. VDP_AUTO_LOGIN=0 nella definitiva
AUTO_LOGIN = os.environ.get("VDP_AUTO_LOGIN", "1") == "1"
# accesso e recupero password restano disponibili senza licenza: altrimenti non si entra nell'app
OPEN_WRITES = {"/api/register", "/api/login", "/api/logout", "/api/password/forgot", "/api/password/reset",
               "/api/license/seats", "/api/license/free",  # liberare un posto serve anche con licenza scaduta
               "/api/preview",  # anteprima: calcola, non salva
               "/api/desktop/close", "/api/desktop/prefs"}  # chiudere il lavoro cancella file, non ne crea


def _token() -> str:
    return os.environ.get("DESKTOP_TOKEN", "")


class Gate:
    """Middleware ASGI: blocca le scritture quando la licenza non è attiva."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        if scope["type"] != "http" or not path.startswith("/api/") or path.startswith("/api/desktop/"):
            return await self.app(scope, receive, send)
        if scope["method"] in WRITE and not terms.accepted():  # anche se l'interfaccia venisse aggirata
            res = JSONResponse({"error": "Accetta le condizioni d'uso per continuare"}, 403)
            return await res(scope, receive, send)
        if scope["method"] in WRITE and path not in OPEN_WRITES and dl.status()["state"] not in WRITABLE:
            res = JSONResponse({"error": "Licenza non attiva: app in sola lettura"}, 402)
            return await res(scope, receive, send)
        return await self.app(scope, receive, send)


def _authorized(request: Request) -> bool:
    expected = _token()
    got = request.cookies.get(COOKIE, "")
    return bool(expected) and hmac.compare_digest(got, expected)


async def enter(request: Request):
    """Il lanciatore apre /desk/enter?t=TOKEN una sola volta e salva il cookie."""
    if not hmac.compare_digest(request.query_params.get("t", ""), _token() or "\0"):
        return JSONResponse({"error": "Accesso negato"}, 403)
    # pagina 200 invece di un 303: WKWebView (macOS) può ignorare i Set-Cookie dei reindirizzamenti
    res = HTMLResponse('<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url=/">'
                       '<title>VDP</title>', headers={"Cache-Control": "no-store"})
    res.set_cookie(COOKIE, _token(), httponly=True, samesite="strict", path="/")
    if AUTO_LOGIN:
        _session_cookie(res, *await run_in_threadpool(_local_owner))
    return res


def _session_cookie(res, user: str, tenant: str) -> None:
    res.set_cookie("session", auth.sign(str(user), str(tenant)), max_age=auth.SESSION_SECONDS, httponly=True,
                   samesite="strict", secure=os.environ.get("SECURE_COOKIE", "0") == "1")


def _create_owner(q, email: str, password: str, company: str) -> tuple[str, str]:
    tenant, user = str(uuid.uuid4()), str(uuid.uuid4())
    q("INSERT INTO tenants(id,name) VALUES (%s,%s)", (tenant, company[:100]))
    q("INSERT INTO users(id,email,password_hash) VALUES (%s,%s,%s)", (user, email, auth.hash_password(password)))
    q("INSERT INTO memberships(tenant_id,user_id,role) VALUES (%s,%s,'owner')", (tenant, user))
    return user, tenant


def _local_owner() -> tuple[str, str]:
    """Titolare dell'installazione, creato al primo avvio con una password casuale mai mostrata."""
    with db.tx("AUTH") as q:
        r = q("SELECT user_id, tenant_id FROM memberships WHERE role='owner' LIMIT 1")
        if r:
            return str(r[0]["user_id"]), str(r[0]["tenant_id"])
        return _create_owner(q, "titolare@vdp.locale", secrets.token_urlsafe(32), "La mia tipografia")


async def license_status(request: Request):
    if not _authorized(request):
        return JSONResponse({"error": "Accesso negato"}, 403)
    return JSONResponse(await run_in_threadpool(dl.status))


async def license_activate(request: Request):
    if not _authorized(request):
        return JSONResponse({"error": "Accesso negato"}, 403)
    try:
        key = str((await request.json()).get("key", "")).strip()
    except (ValueError, AttributeError):
        return JSONResponse({"error": "Richiesta non valida"}, 400)
    try:
        state = await run_in_threadpool(dl.activate, key)
    except dl.LicenseError as e:
        return JSONResponse({"error": str(e)}, 403)
    except dl.Offline as e:
        return JSONResponse({"error": str(e)}, 503)
    return JSONResponse(state)


async def license_deactivate(request: Request):
    if not _authorized(request):
        return JSONResponse({"error": "Accesso negato"}, 403)
    try:
        state = await run_in_threadpool(dl.deactivate)
    except dl.Offline as e:
        return JSONResponse({"error": str(e)}, 503)
    return JSONResponse(state)


def _needs_setup() -> bool:
    with db.tx("AUTH") as q:
        return not q("SELECT 1 FROM tenants LIMIT 1")


async def setup_status(request: Request):
    if not _authorized(request):
        return JSONResponse({"error": "Accesso negato"}, 403)
    return JSONResponse({"needed": await run_in_threadpool(_needs_setup), "auto": AUTO_LOGIN})


async def setup(request: Request):
    """Primo avvio: crea il cliente locale e il titolare. Chiuso appena esiste un cliente."""
    if not _authorized(request):
        return JSONResponse({"error": "Accesso negato"}, 403)
    try:
        b = await request.json()
    except ValueError:
        return JSONResponse({"error": "Richiesta non valida"}, 400)
    email = str(b.get("email", "")).strip().lower()
    pw = str(b.get("password", ""))
    if "@" not in email or len(pw) < 10:
        return JSONResponse({"error": "Email valida e password di almeno 10 caratteri"}, 400)

    def create():
        with db.tx("AUTH") as q:
            if q("SELECT 1 FROM tenants LIMIT 1"):
                return None
            return _create_owner(q, email, pw, str(b.get("company") or email))

    made = await run_in_threadpool(create)
    if made is None:
        return JSONResponse({"error": "Installazione già configurata"}, 409)
    res = JSONResponse({"ok": True})
    _session_cookie(res, *made)
    return res


def _close_work() -> int:
    """Un solo lavoro in memoria: alla chiusura si cancellano i file; le righe restano per vincoli e quote."""
    with db.tx("WORKER") as q:
        q("UPDATE jobs SET status='failed', error='Lavoro chiuso' WHERE status IN ('queued','running')")
        files = q("SELECT id, path FROM assets WHERE path<>''")
        for a in files:
            Path(a["path"]).unlink(missing_ok=True)
            q("UPDATE assets SET path='', bytes=0 WHERE id=%s", (str(a["id"]),))
    return len(files)


async def close_work(request: Request):
    if not _authorized(request):
        return JSONResponse({"error": "Accesso negato"}, 403)
    return JSONResponse({"closed": await run_in_threadpool(_close_work)})


async def open_dropped(request: Request):
    """Apre un lavoro .vdp trascinato nella finestra (il file non ha un percorso: arriva come caricamento)."""
    from . import project, storage

    if not _authorized(request):
        return JSONResponse({"error": "Accesso negato"}, 403)
    if not terms.accepted():
        return JSONResponse({"error": "Accetta le condizioni d'uso per continuare"}, 403)
    if not request.headers.get("content-length"):
        return JSONResponse({"error": "Lunghezza richiesta"}, 411)
    tenant = (await run_in_threadpool(_local_owner))[1]
    path = storage.new_path(tenant, ".vdp")
    try:
        async with request.form(max_files=1) as form:
            f = form.get("file")
            if not getattr(f, "filename", None):
                return JSONResponse({"error": "File mancante"}, 400)
            name = Path(f.filename).name
            with path.open("wb") as out:
                while chunk := await f.read(1 << 20):
                    out.write(chunk)
        body = await run_in_threadpool(project.open_file, tenant, path)
    except ValueError as e:
        return JSONResponse({"error": str(e)}, 400)
    finally:
        path.unlink(missing_ok=True)
    return JSONResponse({"project": body, "name": name})


async def terms_status(request: Request):
    if not _authorized(request):
        return JSONResponse({"error": "Accesso negato"}, 403)
    return JSONResponse({"accepted": await run_in_threadpool(terms.accepted), "version": terms.TERMS_VERSION})


async def terms_accept(request: Request):
    if not _authorized(request):
        return JSONResponse({"error": "Accesso negato"}, 403)
    try:
        b = await request.json()
        await run_in_threadpool(terms.accept, int(b.get("version", 0)), b.get("specific"), b.get("risk"))
    except (ValueError, AttributeError, TypeError) as e:
        return JSONResponse({"error": str(e) or "Richiesta non valida"}, 400)
    return JSONResponse({"accepted": True})


PREFS = {"lang": ("it", "en", "es", "pt", "de"), "units": ("mm", "in"), "paper": ("eu", "us"),
         "bleed_mode": ("existing", "mirror", "scale")}
BLEED_MAX = 20.0  # mm


def _prefs_file():
    return dl.data_dir() / "prefs.json"


async def prefs(request: Request):
    """Preferenze di interfaccia (lingua, unità, formati carta): l'origine locale cambia a ogni avvio, quindi non basta localStorage."""
    if not _authorized(request):
        return JSONResponse({"error": "Accesso negato"}, 403)
    f = _prefs_file()
    cur = {}
    try:
        cur = json.loads(f.read_text())
    except (OSError, ValueError):
        pass
    if request.method == "POST":
        try:
            b = await request.json()
            cur.update({k: b[k] for k in PREFS if k in b and b[k] in PREFS[k]})
            if isinstance(b.get("icc"), str) and re.fullmatch(r"auto|srgb|[0-9a-f]{32}", b["icc"]):
                cur["icc"] = b["icc"]
            if "bleed" in b and isinstance(b["bleed"], (int, float)) and not isinstance(b["bleed"], bool) \
                    and 0 <= b["bleed"] <= BLEED_MAX:
                cur["bleed"] = float(b["bleed"])  # sempre in mm: la conversione in pollici è dell'interfaccia
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(cur))
        except (ValueError, TypeError, OSError):
            return JSONResponse({"error": "Richiesta non valida"}, 400)
    return JSONResponse({**{k: cur.get(k, v[0]) for k, v in PREFS.items()}, "bleed": cur.get("bleed", 0.0),
                         "icc": cur.get("icc", "auto")})


def routes() -> list[Route]:
    """Rotte aggiunte solo in modalità desktop."""
    return [
        Route("/desk/enter", enter),
        Route("/api/desktop/license", license_status),
        Route("/api/desktop/license/activate", license_activate, methods=["POST"]),
        Route("/api/desktop/license/deactivate", license_deactivate, methods=["POST"]),
        Route("/api/desktop/setup", setup_status),
        Route("/api/desktop/setup", setup, methods=["POST"]),
        Route("/api/desktop/close", close_work, methods=["POST"]),
        Route("/api/desktop/open", open_dropped, methods=["POST"]),
        Route("/api/desktop/terms", terms_status),
        Route("/api/desktop/terms", terms_accept, methods=["POST"]),
        Route("/api/desktop/prefs", prefs, methods=["GET", "POST"]),
    ]
