import base64
import json
import os
import io
import secrets
import tempfile
import threading
import time
import uuid
import zipfile
from collections import defaultdict
from functools import wraps
from pathlib import Path

import pypdfium2 as pdfium
from pikepdf import Pdf
from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import auth, data, db, desktop_gate, engine, license_server, mailer, storage, vt
from .impose import Impose, impose, preview_geometry

raster_lock = threading.Semaphore(1)  # 1 CPU, e PDFium non è thread-safe: una rasterizzazione alla volta


class RasterError(Exception):
    """Pagina non rasterizzabile (PDF illeggibile o pagina fuori intervallo)."""

MAX_UPLOAD = int(os.environ.get("MAX_UPLOAD_MB", "100")) * 1024 * 1024
SECURE_COOKIE = os.environ.get("SECURE_COOKIE", "1") == "1"
STATIC = Path(__file__).resolve().parent.parent / "static"
LIMITS = {
    "job_page_limit": "Il lavoro supera il limite di pagine del piano",
    "month_page_limit": "Limite mensile di pagine raggiunto",
    "storage_limit": "Spazio del piano esaurito",
    "user_limit": "Numero massimo di utenti raggiunto",
}
failures: dict[str, list[float]] = defaultdict(list)


def fail(msg, code=400):
    raise HTTPException(code, msg)


def as_uuid(value) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except ValueError:
        fail("Identificativo non valido")


def public(fn):
    @wraps(fn)
    async def wrapper(request):
        # header custom obbligatorio: blocca le richieste cross-site (CSRF)
        if request.method != "GET" and request.headers.get("x-requested-with") != "vdp":
            fail("Richiesta rifiutata", 403)
        if int(request.headers.get("content-length") or 0) > MAX_UPLOAD:
            fail("File troppo grande", 413)
        return await fn(request)

    return wrapper


def private(fn):
    @wraps(fn)
    async def wrapper(request):
        session = auth.read(request.cookies.get("session", ""))
        if not session:
            fail("Accesso richiesto", 401)
        with db.tx("API", session[1]) as q:
            m = q("SELECT role FROM memberships WHERE user_id=%s AND tenant_id=%s", session)
        if not m:
            fail("Accesso revocato", 401)
        request.state.user, request.state.tenant = session
        request.state.role = m[0]["role"]
        return await fn(request)

    return public(wrapper)


async def body(request) -> dict:
    try:
        b = await request.json()
    except ValueError:
        fail("JSON non valido")
    return b if isinstance(b, dict) else fail("JSON non valido")


def session_response(user, tenant):
    r = JSONResponse({"ok": True})
    r.set_cookie("session", auth.sign(str(user), str(tenant)), max_age=auth.SESSION_SECONDS,
                 httponly=True, samesite="strict", secure=SECURE_COOKIE)
    return r


@public
async def register(request):
    b = await body(request)
    email, pw = str(b.get("email", "")).strip().lower(), str(b.get("password", ""))
    if "@" not in email or len(pw) < 10:
        fail("Email valida e password di almeno 10 caratteri")
    with db.tx("AUTH") as q:  # tutto o niente: un errore lascia l'invito utilizzabile
        inv = q("UPDATE invitations SET accepted_at=now() WHERE token_hash=%s AND email=%s "
                "AND accepted_at IS NULL AND expires_at>now() RETURNING tenant_id",
                (auth.token_hash(str(b.get("token", ""))), email))
        if not inv:
            fail("Invito non valido o scaduto", 403)
        if q("SELECT 1 FROM users WHERE lower(email)=%s", (email,)):
            fail("Email già registrata")
        tenant, role = inv[0]["tenant_id"], "operator"
        if tenant is None:
            tenant, role = str(uuid.uuid4()), "owner"
            q("INSERT INTO tenants(id,name) VALUES (%s,%s)", (tenant, str(b.get("company") or email)[:100]))
        user = q("INSERT INTO users(email,password_hash) VALUES (%s,%s) RETURNING id",
                 (email, auth.hash_password(pw)))[0]["id"]
        q("INSERT INTO memberships(tenant_id,user_id,role) VALUES (%s,%s,%s)", (tenant, user, role))
    return session_response(user, tenant)


@public
async def login(request):
    b = await body(request)
    email = str(b.get("email", "")).strip().lower()
    recent = failures[email] = [t for t in failures[email] if t > time.time() - 900]
    if len(recent) >= 5:
        fail("Troppi tentativi: riprova più tardi", 429)
    with db.tx("AUTH") as q:
        rows = q("SELECT u.id, u.password_hash, m.tenant_id FROM users u "
                 "JOIN memberships m ON m.user_id=u.id WHERE lower(u.email)=%s LIMIT 1", (email,))
    if not rows or not auth.verify_password(str(b.get("password", "")), rows[0]["password_hash"]):
        recent.append(time.time())
        fail("Credenziali errate", 401)
    return session_response(rows[0]["id"], rows[0]["tenant_id"])


@public
async def logout(request):
    r = JSONResponse({"ok": True})
    r.delete_cookie("session")
    return r


@public
async def forgot(request):
    """Risposta uguale per ogni email: non rivela quali indirizzi sono registrati."""
    email = str((await body(request)).get("email", "")).strip().lower()
    token = None
    with db.tx("AUTH") as q:
        u = q("SELECT id FROM users WHERE lower(email)=%s", (email,))
        if u:
            token = secrets.token_urlsafe(32)
            q("INSERT INTO password_resets(token_hash,user_id,expires_at) "
              "VALUES (%s,%s,now()+interval '1 hour')", (auth.token_hash(token), u[0]["id"]))
    if token:
        link = f"{os.environ.get('BASE_URL', 'http://localhost:8000')}/#reset={token}"
        text = (f"Per reimpostare la password di VDP apri questo link (valido un'ora):\n\n{link}\n\n"
                "Se non l'hai richiesto tu, ignora questo messaggio.")
        try:
            await run_in_threadpool(mailer.send, email, "Reimposta la password di VDP", text)
        except Exception:
            fail("Invio email non riuscito, riprova più tardi", 503)
    return JSONResponse({"ok": True})


@public
async def reset(request):
    b = await body(request)
    pw = str(b.get("password", ""))
    if len(pw) < 10:
        fail("Password di almeno 10 caratteri")
    with db.tx("AUTH") as q:
        r = q("UPDATE password_resets SET used_at=now() WHERE token_hash=%s AND used_at IS NULL "
              "AND expires_at>now() RETURNING user_id", (auth.token_hash(str(b.get("token", ""))),))
        if not r:
            fail("Link non valido o scaduto", 403)
        q("UPDATE users SET password_hash=%s WHERE id=%s", (auth.hash_password(pw), r[0]["user_id"]))
        q("UPDATE password_resets SET used_at=now() WHERE user_id=%s AND used_at IS NULL", (r[0]["user_id"],))
    return JSONResponse({"ok": True})


@private
async def me(request):
    with db.tx("API", request.state.tenant) as q:
        plan = q("SELECT t.name, p.max_job_pages, p.month_pages, p.max_storage, p.max_users "
                 "FROM tenants t JOIN plans p ON p.id=t.plan_id WHERE t.id=%s", (request.state.tenant,))[0]
        used = q("SELECT coalesce(sum(pages),0) AS n FROM jobs WHERE status<>'failed' "
                 "AND created_at>=date_trunc('month',now())")[0]["n"]
        space = q("SELECT coalesce(sum(bytes),0) AS n FROM assets")[0]["n"]
    return JSONResponse({"role": request.state.role, **plan, "used_pages": int(used),
                         "used_storage": int(space), "fonts": engine.font_names(), "font_info": engine.font_info(),
                         "barcodes": list(engine.BARCODES)})


@private
async def invite(request):
    if request.state.role != "owner":
        fail("Solo il titolare può invitare", 403)
    email = str((await body(request)).get("email", "")).strip().lower()
    if "@" not in email:
        fail("Email non valida")
    token = secrets.token_urlsafe(32)
    with db.tx("AUTH") as q:
        q("INSERT INTO invitations(token_hash,tenant_id,email,expires_at) "
          "VALUES (%s,%s,%s,now()+interval '7 days')", (auth.token_hash(token), request.state.tenant, email))
    return JSONResponse({"token": token})


def normalize(path: Path, password: str = ""):
    """Sblocca il PDF. Rotazione e box restano come nel file: l'editor lavora sulla pagina come appare."""
    engine.unlock(path, password)


def inspect(kind: str, path: Path, name: str, password: str = "") -> dict:
    if kind == "pdf":
        normalize(path, password)
        fonts = engine.check_fonts(path)
        warnings = [
            f"Font non incorporato: {f['name']}" + (f" → suggerito {f['suggestion']['font']}" if f.get("suggestion") else "")
            for f in fonts if not f["embedded"]
        ]
        pages = engine.check_pdf(path)
        # box e rotazione dell'import: il preflight le confronta con il file dopo ogni riscrittura
        return {"pages": pages, "source": pages, "fonts": fonts, "warnings": warnings}
    if kind == "data":
        return data.analyze(path.read_bytes(), name)
    if not zipfile.is_zipfile(path):
        raise engine.RenderError("Serve un archivio ZIP")
    with zipfile.ZipFile(path) as z:
        if len(z.infolist()) > 20_000 or sum(i.file_size for i in z.infolist()) > 1_000_000_000:
            raise engine.RenderError("ZIP troppo grande")
        return {"files": len(z.infolist())}


@private
async def upload(request):
    kind = request.path_params["kind"]
    suffix = {"pdf": ".pdf", "data": "", "images": ".zip"}.get(kind)
    if suffix is None:
        fail("Tipo non valido", 404)
    if not request.headers.get("content-length"):
        fail("Lunghezza richiesta", 411)
    async with request.form(max_files=1) as form:
        f = form.get("file")
        if not getattr(f, "filename", None):
            fail("File mancante")
        name = Path(f.filename).name
        password = str(form.get("password", ""))[:200]  # solo PDF protetti; non viene salvata
        if kind == "data":
            suffix = Path(name).suffix.lower() if Path(name).suffix.lower() in data.EXTENSIONS else ""
        path = storage.new_path(request.state.tenant, suffix)
        with path.open("wb") as out:
            while chunk := await f.read(1 << 20):
                out.write(chunk)
    try:
        meta = await run_in_threadpool(inspect, kind, path, name, password)
    except ValueError as e:
        path.unlink(missing_ok=True)
        fail(str(e))
    aid = storage.register("API", request.state.tenant, kind, path, name, meta)
    return JSONResponse({"id": aid, "name": name, "meta": meta})


def vt_part(t, output_id) -> tuple[dict, dict]:
    """Lavoro d'origine e file di output (una parte): il PDF/VT vale per pagine non imposte."""
    a = asset(t, output_id, "output")
    if a["meta"].get("imposed"):
        fail("Il PDF/VT è disponibile solo per l'output standard, non imposto", 409)
    if a["meta"].get("parts"):
        fail("Il PDF/VT richiede un solo file: aumenta i record per file", 409)
    with db.tx("API", t) as q:
        job = q("SELECT * FROM jobs WHERE output_id=%s", (as_uuid(output_id),))
        if not job:  # parti successive: il lavoro punta alla prima, che le elenca
            job = [j for j in q("SELECT * FROM jobs WHERE kind='vdp' AND output_id IS NOT NULL")
                   if any(str(p["id"]) == str(a["id"]) for p in
                          (asset(t, j["output_id"], "output")["meta"].get("parts") or []))]
    if not job:
        fail("Lavoro non trovato", 404)
    return job[0], a


def vt_columns(t, vdp):
    """Colonne e numero di record dei dati; None se il file dei dati è scaduto."""
    try:
        a = asset(t, vdp["data_id"], "data")
    except HTTPException:
        return None, None
    cols, rows = data.read_table(Path(a["path"]).read_bytes(), a["name"])
    return cols, rows


@private
async def vt_info(request):
    t = request.state.tenant
    out = request.query_params.get("asset")
    try:
        vdp, _ = vt_part(t, out)
    except HTTPException as e:
        if e.status_code == 409:
            return JSONResponse({"eligible": False})
        raise
    cols, rows = await run_in_threadpool(vt_columns, t, vdp)
    src = asset(t, vdp["input_id"], "pdf", "output")
    intent = await run_in_threadpool(vt.source_intent, Path(src["path"]))
    return JSONResponse({
        "eligible": True, "columns": cols or [], "data_ok": cols is not None,
        "records": len(rows) if rows is not None else None,
        "source_profile": intent[2] if intent else None, "profiles": vt.list_profiles(t),
    })


@private
async def vt_export(request):
    t = request.state.tenant
    b = await body(request)
    vdp, out_asset = vt_part(t, b.get("asset"))
    cols, rows = await run_in_threadpool(vt_columns, t, vdp)
    chosen = [c for c in (b.get("columns") or []) if isinstance(c, str)][: vt.MAX_COLUMNS]
    choice = str(b.get("profile") or "auto")
    src = asset(t, vdp["input_id"], "pdf", "output")
    if rows is None:
        fail("I dati di origine non sono più disponibili: genera di nuovo il PDF")
    per_record = vdp["pages"] // len(rows)
    first = int(out_asset["meta"].get("first", 1))
    records = int(out_asset["meta"].get("last", len(rows))) - first + 1  # record di questa parte

    def run():
        if choice == "auto":
            found = vt.source_intent(Path(src["path"]))
            icc, cid, cond = found if found else (*vt.load_profile(t, "srgb"),)
        else:
            icc, cid, cond = vt.load_profile(t, choice)
        used: set = set()
        keys = {c: vt.key_name(c, used) for c in chosen if c in cols}
        idx = [cols.index(c) for c in keys]

        def record_dpm(r):
            g = first - 1 + r
            return {"Record": g + 1, **{keys[c]: rows[g][i] for c, i in zip(keys, idx)}}

        leaves = [{"start": r * per_record, "end": (r + 1) * per_record - 1, "dpm": record_dpm(r)} for r in range(records)]
        dst = storage.new_path(t, ".pdf")
        try:
            vt.build(Path(out_asset["path"]), dst, leaves, icc, cond, cid, Path(out_asset["name"]).stem)
            return dst, vt.content_warnings(Path(out_asset["path"]), vt.icc_info(icc)["n"]), cond
        except Exception:
            dst.unlink(missing_ok=True)
            raise

    dst, warnings, cond = await guarded(run)
    name = f"{Path(out_asset['name']).stem} (PDF-VT).pdf"
    aid = storage.register("API", t, "output", dst, name, {"pages": [], "count": out_asset["meta"].get("count", 0)})
    return JSONResponse({"id": aid, "name": name, "warnings": warnings, "profile": cond})


@private
async def icc_profiles(request):
    t = request.state.tenant
    if request.method == "GET":
        return JSONResponse({"profiles": vt.list_profiles(t)})
    if request.state.role != "owner":
        fail("Solo il titolare può gestire i profili", 403)
    if request.method == "DELETE":
        b = await body(request)
        try:
            vt.delete_profile(t, b.get("id"))
        except engine.RenderError as e:
            fail(str(e))
        return JSONResponse({"profiles": vt.list_profiles(t)})
    if not request.headers.get("content-length"):
        fail("Lunghezza richiesta", 411)
    async with request.form(max_files=1) as form:
        f = form.get("file")
        if not getattr(f, "filename", None):
            fail("File mancante")
        raw = await f.read(vt.MAX_ICC + 1)
    try:
        added = await run_in_threadpool(vt.add_profile, t, raw, Path(f.filename).name)
    except engine.RenderError as e:
        fail(str(e))
    return JSONResponse({"added": added, "profiles": vt.list_profiles(t)})


@private
async def font_file(request):
    """Il font come TTF singolo, per l'anteprima nella finestra «Scegli font»."""
    ref = engine.fonts().get(request.query_params.get("name", ""))
    if not ref:
        fail("Font non trovato", 404)
    headers = {"Cache-Control": "private, max-age=86400"}
    kind = "font/otf" if ref.cff else "font/ttf"
    if ref.path.suffix.lower() in (".ttf", ".otf"):
        return FileResponse(ref.path, media_type=kind, headers=headers)

    def single():  # una faccia di una collezione .ttc/.otc
        from fontTools.ttLib import TTFont as FT
        buf = io.BytesIO()
        f = FT(ref.path, fontNumber=ref.index, lazy=True)
        try:
            f.save(buf)
        finally:
            f.close()
        return buf.getvalue()

    return Response(await run_in_threadpool(single), media_type=kind, headers=headers)


@private
async def font_upload(request):
    if request.state.role != "owner":
        fail("Solo il titolare può caricare font", 403)
    if not request.headers.get("content-length"):
        fail("Lunghezza richiesta", 411)
    async with request.form(max_files=1) as form:
        f = form.get("file")
        if not getattr(f, "filename", None):
            fail("File mancante")
        raw = await f.read(engine.FONT_MAX + 1)
    try:
        name = await run_in_threadpool(engine.upload_font, raw, Path(f.filename).name)
    except engine.RenderError as e:
        fail(str(e))
    return JSONResponse({"font": name, "fonts": engine.font_names()})


@private
async def font_refresh(request):
    """Rilegge i font attivi del computer (attivati o disattivati dopo l'avvio) e restituisce l'elenco."""
    def run():
        engine.refresh_fonts()
        return {"fonts": engine.font_names(), "font_info": engine.font_info()}
    return JSONResponse(await run_in_threadpool(run))


@private
async def font_restricted(request):
    """GET: font del computer bloccati dalla licenza. POST {name, accept}: li rende disponibili dopo l'avviso."""
    if request.method == "GET":
        return JSONResponse({"fonts": await run_in_threadpool(engine.restricted_fonts)})
    if request.state.role != "owner":
        fail("Solo il titolare può aggiungere font", 403)
    body = await request.json()
    if body.get("accept") is not True:  # l'accettazione è esplicita, mai implicita
        fail("Serve l'accettazione dell'avviso sulla licenza")
    try:
        name = await run_in_threadpool(engine.accept_restricted_font, str(body.get("name", "")))
    except engine.RenderError as e:
        fail(str(e))
    return JSONResponse({"font": name, "fonts": engine.font_names(), "font_info": engine.font_info()})


def asset(tenant, aid, *kinds) -> dict:
    with db.tx("API", tenant) as q:
        r = q("SELECT * FROM assets WHERE id=%s", (as_uuid(aid),))
    if not r or r[0]["kind"] not in kinds or not r[0]["path"]:
        fail("File non trovato", 404)
    return r[0]


@private
async def assets(request):
    with db.tx("API", request.state.tenant) as q:
        r = q("SELECT id,kind,name,meta FROM assets WHERE path<>'' ORDER BY expires_at DESC LIMIT 100")
    return JSONResponse([{**x, "id": str(x["id"])} for x in r])


def rasterize(pdf: Path, page: int, dpi=150) -> bytes:
    return rasterize_range(pdf, page, page, dpi)[0]


def rasterize_range(pdf: Path, first: int, last: int, dpi: int) -> list[bytes]:
    """PNG delle pagine first..last (CropBox) con PDFium, incluso nel pacchetto: nessun programma esterno."""
    with raster_lock:
        try:
            doc = pdfium.PdfDocument(str(pdf))
        except pdfium.PdfiumError as e:
            raise RasterError(str(e)) from e
        try:
            if not 1 <= first <= len(doc):
                raise RasterError("Pagina fuori intervallo")
            out = []
            for i in range(first - 1, min(last, len(doc))):
                page = doc[i]
                img = page.render(scale=dpi / 72, may_draw_forms=True).to_pil()
                page.close()
                buf = io.BytesIO()
                img.save(buf, "PNG", compress_level=1)  # velocità prima della dimensione: resta in locale
                out.append(buf.getvalue())
            return out
        finally:
            doc.close()


def dpi_of(value, default=150) -> int:
    """Risoluzione dell'anteprima: bassa per le miniature, mai oltre 300."""
    try:
        return max(18, min(300, int(value)))
    except (TypeError, ValueError):
        return default


def page_number(value) -> int:
    try:
        return max(1, int(value))
    except (TypeError, ValueError):
        fail("Pagina non valida")


@private
async def page_png(request):
    a = asset(request.state.tenant, request.path_params["id"], "pdf", "output")
    dpi = dpi_of(request.query_params.get("dpi"))
    try:
        png = await run_in_threadpool(rasterize, Path(a["path"]), page_number(request.path_params["page"]), dpi)
    except RasterError:
        fail("Anteprima non disponibile")
    return Response(png, media_type="image/png")


def parse_spec(raw) -> engine.Spec:
    try:
        return engine.Spec.model_validate(raw)
    except ValidationError as e:
        err = e.errors()[0]
        fail(f"Modello non valido: {'.'.join(map(str, err['loc']))}: {err['msg']}")


def inputs(tenant, b):
    pdf = asset(tenant, b.get("pdf_id"), "pdf")
    engine.check_pdf(Path(pdf["path"]))
    table = asset(tenant, b.get("data_id"), "data")
    zipped = asset(tenant, b["images_id"], "images") if b.get("images_id") else None
    return pdf, table, zipped


@private
async def preview(request):
    b = await body(request)
    spec = parse_spec(b.get("spec"))
    pdf, table, zipped = inputs(request.state.tenant, b)
    index, page = page_number(b.get("record")) - 1, page_number(b.get("page"))
    dpi = dpi_of(b.get("dpi"))

    def run():
        cols, rows = data.read_table(Path(table["path"]).read_bytes(), table["name"])
        i = min(index, len(rows) - 1)
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "o.pdf"
            engine.render(Path(pdf["path"]), spec, cols, [rows[i]], out,
                          Path(zipped["path"]) if zipped else None, first_index=i)
            return rasterize(out, page, dpi)

    try:
        return Response(await run_in_threadpool(run), media_type="image/png")
    except ValueError as e:
        fail(str(e))
    except RasterError:
        fail("Anteprima non disponibile")


@private
async def templates(request):
    t = request.state.tenant
    if request.method == "POST":
        b = await body(request)
        spec = parse_spec(b.get("spec"))
        pdf = asset(t, b.get("pdf_id"), "pdf")
        with db.tx("API", t) as q:
            tid = q("INSERT INTO templates(tenant_id,name,pdf_id,spec) VALUES (%s,%s,%s,%s::jsonb) RETURNING id",
                    (t, str(b.get("name") or "Senza nome")[:100], pdf["id"], spec.model_dump_json()))[0]["id"]
        return JSONResponse({"id": str(tid)})
    with db.tx("API", t) as q:
        r = q("SELECT id,name,pdf_id,spec FROM templates ORDER BY name LIMIT 200")
    return JSONResponse([{**x, "id": str(x["id"]), "pdf_id": str(x["pdf_id"])} for x in r])


def enqueue(tenant, kind, input_id, pages, params, template_id=None, data_id=None) -> str:
    with db.tx("API", tenant) as q:
        return str(q("INSERT INTO jobs(tenant_id,kind,template_id,input_id,data_id,params,pages) "
                     "VALUES (%s,%s,%s,%s,%s,%s::jsonb,%s) RETURNING id",
                     (tenant, kind, template_id, input_id, data_id, json.dumps(params), pages))[0]["id"])


async def guarded(fn):
    try:
        return await run_in_threadpool(fn)
    except ValueError as e:
        fail(str(e))
    except RasterError:
        fail("Anteprima non disponibile")


b64 = lambda png: base64.b64encode(png).decode()


@private
async def bleed(request):
    """Crea una copia del PDF con le abbondanze, da usare come base del lavoro."""
    t = request.state.tenant
    b = await body(request)
    src = asset(t, b.get("pdf_id"), "pdf")
    if len(src["meta"]["pages"]) > 500:
        fail("Per PDF oltre 500 pagine usa un lavoro «Solo pagine»")
    mode = b.get("mode")
    try:
        mm = float(b.get("mm"))
    except (TypeError, ValueError):
        fail("Misura non valida")
    if not 0 < mm <= 20 or mode not in ("existing", "mirror", "scale"):
        fail("Abbondanza non valida (0-20 mm)")
    if mode == "existing":  # il file include già l'abbondanza: si definisce il rifilo
        params = Impose(mode="none", marks=False, bleed=mm, trim_left=mm, trim_right=mm, trim_top=mm, trim_bottom=mm)
    else:
        params = Impose(mode="none", marks=False, bleed=mm, bleed_mode=mode)
    path = storage.new_path(t, ".pdf")

    def run():
        impose(Path(src["path"]), path, params)
        return {"pages": engine.check_pdf(path), "source": src["meta"].get("source", src["meta"]["pages"])}

    try:
        meta = await guarded(run)
    except HTTPException:
        path.unlink(missing_ok=True)
        raise
    name = f"{Path(src['name']).stem}_abb{mm:g}.pdf"
    aid = storage.register("API", t, "pdf", path, name, meta)
    return JSONResponse({"id": aid, "name": name, "meta": meta})


@private
async def jobs(request):
    t = request.state.tenant
    if request.method == "GET":
        with db.tx("API", t) as q:
            r = q("SELECT id,kind,status,pages,done,error,output_id FROM jobs ORDER BY created_at DESC LIMIT 30")
        return JSONResponse([{**x, "id": str(x["id"]),
                              "output_id": x["output_id"] and str(x["output_id"])} for x in r])
    b = await body(request)
    spec = parse_spec(b.get("spec"))
    pdf, table, zipped = inputs(t, b)
    output = parse_output(b.get("output"))
    found = await guarded(lambda: check_job(pdf, table, zipped, spec, output))
    if found["errors"]:  # gli errori del preflight bloccano l'export anche se l'interfaccia è aggirata
        fail("Preflight: " + "; ".join(found["errors"][:5]))
    with db.tx("API", t) as q:  # il modello viene congelato insieme al lavoro
        tid = q("INSERT INTO templates(tenant_id,name,pdf_id,spec) VALUES (%s,%s,%s,%s::jsonb) RETURNING id",
                (t, f"job {pdf['name']}"[:100], pdf["id"], spec.model_dump_json()))[0]["id"]
    try:
        split = max(1, min(100_000, int(b.get("split") or SPLIT)))
    except (TypeError, ValueError):
        fail("Suddivisione non valida")
    params = {"spec": spec.model_dump(), "images_id": str(zipped["id"]) if zipped else None,
              "output": output.model_dump() if output else None, "split": split,
              "name": str(b.get("name") or "")[:150],
              "accepted": [str(w)[:500] for w in (b.get("accepted") or [])][:200]}
    pages = table["meta"]["records"] * len(pdf["meta"]["pages"])
    return JSONResponse({"id": enqueue(t, "vdp", pdf["id"], pages, params, tid, table["id"])})


SPLIT = 500  # record per file


def parse_output(raw) -> Impose | None:
    """Layout di output: None per il PDF standard (pagine come il modello)."""
    if not raw or raw.get("mode", "none") == "none":
        return None
    if raw.get("mode") not in ("cut_stack", "nup", "saddle"):
        fail("Tipo di output non valido")
    try:
        return Impose.model_validate({k: v for k, v in raw.items() if k != "record_pages"})
    except ValidationError as e:
        err = e.errors()[0]
        fail(f"Output non valido: {'.'.join(map(str, err['loc']))}: {err['msg']}")


def check_job(pdf, table, zipped, spec, output: Impose | None, split: int = SPLIT) -> dict:
    """Preflight completo: oggetti e dati record per record, box del PDF, layout di output."""
    cols, rows = data.read_table(Path(table["path"]).read_bytes(), table["name"])
    pages = pdf["meta"]["pages"]
    current = engine.check_pdf(Path(pdf["path"]))
    r = engine.preflight(current, spec, cols, rows, Path(zipped["path"]) if zipped else None)
    r["warnings"] += [f"Box cambiate rispetto all'import: {m}"
                      for m in engine.box_changes(pdf["meta"].get("source", pages), current)]
    if output:
        per = len(current)
        o = output.model_copy(update={"record_pages": per})
        trim = current[0]["trim"]
        if any(abs(p["trim"][2] - trim[2]) > 0.5 or abs(p["trim"][3] - trim[3]) > 0.5 for p in current):
            r["errors"].append("Pagine di formato diverso: l'imposizione richiede un formato unico")
        try:
            geo = preview_geometry(min(len(rows), split) * per, trim[2], trim[3], o, 0)
            r["warnings"] += geo["warnings"]
            r["info"]["sheets"] = geo["sides"]
        except engine.RenderError as e:
            r["errors"].append(str(e))
        bleed = current[0]["bleed"]
        if o.bleed and min(trim[0] - bleed[0], trim[1] - bleed[1]) < o.bleed - 0.05:
            r["warnings"].append("Il PDF non contiene tutta l'abbondanza richiesta: verrà presa dal contenuto oltre il rifilo")
    r["info"]["files"] = -(-len(rows) // split)
    return r


@private
async def preflight(request):
    b = await body(request)
    spec = parse_spec(b.get("spec"))
    pdf, table, zipped = inputs(request.state.tenant, b)
    output = parse_output(b.get("output"))
    try:
        split = max(1, min(100_000, int(b.get("split") or SPLIT)))
    except (TypeError, ValueError):
        split = SPLIT
    return JSONResponse(await guarded(lambda: check_job(pdf, table, zipped, spec, output, split)))


@private
async def sheet(request):
    """Geometria di una facciata imposta, per l'anteprima del foglio nell'editor."""
    b = await body(request)
    pdf = asset(request.state.tenant, b.get("pdf_id"), "pdf")
    table = asset(request.state.tenant, b.get("data_id"), "data")
    output = parse_output(b.get("output")) or Impose(mode="none", marks=False)
    pages = pdf["meta"]["pages"]
    try:
        split = max(1, min(100_000, int(b.get("split") or SPLIT)))
        side = max(0, int(b.get("side") or 0))
    except (TypeError, ValueError):
        fail("Parametri non validi")
    records = min(table["meta"]["records"], split)  # il foglio riguarda il primo file
    o = output.model_copy(update={"record_pages": len(pages)})
    trim = pages[0]["trim"]
    geo = await guarded(lambda: preview_geometry(records * len(pages), trim[2], trim[3], o, side))
    for s in geo["slots"]:  # pagina globale → record e pagina del modello
        if s["page"] is not None:
            s["record"], s["page"] = divmod(s["page"], len(pages))
            s["record"] += 1
            s["page"] += 1
    return JSONResponse({**geo, "records": records, "trim": trim, "page": [pages[0]["w"], pages[0]["h"]]})


@private
async def report(request):
    a = asset(request.state.tenant, request.path_params["id"], "output")
    text = a["meta"].get("report")
    if not text:
        fail("Report non disponibile", 404)
    return Response(text, media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{a["meta"].get("report_name", "report.txt")}"'})


@private
async def download(request):
    a = asset(request.state.tenant, request.path_params["id"], "output")
    return FileResponse(a["path"], filename=a["name"], media_type="application/pdf")


async def on_http(request, exc):
    return JSONResponse({"error": exc.detail}, exc.status_code)


async def on_error(request, exc):
    for key, msg in LIMITS.items():
        if key in str(exc):
            return JSONResponse({"error": msg}, 402)
    return JSONResponse({"error": "Errore interno"}, 500)


async def index(request):
    return FileResponse(STATIC / "index.html")


app = Starlette(
    routes=[
        Route("/", index),
        Route("/api/register", register, methods=["POST"]),
        Route("/api/login", login, methods=["POST"]),
        Route("/api/logout", logout, methods=["POST"]),
        Route("/api/password/forgot", forgot, methods=["POST"]),
        Route("/api/password/reset", reset, methods=["POST"]),
        Route("/api/me", me),
        Route("/api/invites", invite, methods=["POST"]),
        Route("/api/upload/{kind}", upload, methods=["POST"]),
        Route("/api/vt/info", vt_info),
        Route("/api/vt/export", vt_export, methods=["POST"]),
        Route("/api/icc", icc_profiles, methods=["GET", "POST", "DELETE"]),
        Route("/api/fonts", font_upload, methods=["POST"]),
        Route("/api/fonts/file", font_file),
        Route("/api/fonts/refresh", font_refresh, methods=["POST"]),
        Route("/api/fonts/restricted", font_restricted, methods=["GET", "POST"]),
        Route("/api/license/activate", license_server.activate, methods=["POST"]),
        Route("/api/license/refresh", license_server.refresh, methods=["POST"]),
        Route("/api/license/deactivate", license_server.deactivate, methods=["POST"]),
        Route("/api/license/seats", license_server.seats, methods=["POST"]),
        Route("/api/license/free", license_server.free_seat, methods=["POST"]),
        Route("/licenze", license_server.portal),
        Route("/api/assets", assets),
        Route("/api/assets/{id}/page/{page}", page_png),
        Route("/api/assets/{id}/download", download),
        Route("/api/assets/{id}/report", report),
        Route("/api/preflight", preflight, methods=["POST"]),
        Route("/api/sheet", sheet, methods=["POST"]),
        Route("/api/preview", preview, methods=["POST"]),
        Route("/api/templates", templates, methods=["GET", "POST"]),
        Route("/api/jobs", jobs, methods=["GET", "POST"]),
        Route("/api/bleed", bleed, methods=["POST"]),
        Mount("/static", StaticFiles(directory=STATIC)),
        *(desktop_gate.routes() if os.environ.get("DESKTOP_TOKEN") else []),
    ],
    exception_handlers={HTTPException: on_http, Exception: on_error},
)
if os.environ.get("DESKTOP_TOKEN"):
    app = desktop_gate.Gate(app)
