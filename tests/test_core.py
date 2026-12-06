import io
import subprocess
import zipfile

import pdfplumber
import pytest
from pikepdf import Array, Encryption, Name, Pdf
from openpyxl import Workbook
from PIL import Image
from reportlab.pdfgen import canvas

from app import data, engine
from app.engine import MM, Element, Format, Spec, format_number
from app.impose import Impose, impose



def make_pdf(path, pages=1, w=90, h=55):
    c = canvas.Canvas(str(path), pagesize=(w * MM, h * MM))
    for i in range(pages):
        c.drawString(10, 10, f"FONDO{i + 1}")
        c.showPage()
    c.save()
    return path


def element(**kw):
    return {"box": {"x": 5, "y": 5, "w": 60, "h": 8}, **kw}


def test_csv_keeps_zeros_and_detects_types():
    r = data.analyze("nome;cap;importo;ean\nAndrè;00123;1.234,50;4006381333931\n".encode("cp1252"), "a.csv")
    assert [c["type"] for c in r["columns"]] == ["text", "text", "number", "barcode"]
    assert r["columns"][3]["symbology"] == "ean13"
    assert r["columns"][0]["sample"] == "Andrè" and r["columns"][1]["sample"] == "00123"


def test_xlsx_zero_format():
    wb = Workbook()
    wb.active.append(["cod", "val"])
    wb.active.append([7, 12.5])
    wb.active["A2"].number_format = "0000"
    b = io.BytesIO()
    wb.save(b)
    assert data.read_table(b.getvalue(), "a.xlsx")[1] == [["0007", "12.5"]]


def test_number_format():
    assert format_number("1.234.567,005", Format(thousands=".")) == "1.234.567,01"
    assert format_number("7", Format(decimals=0, pad=4, thousands="")) == "0007"
    assert format_number("-1234.5", Format(thousands=".", decimal_in=".", suffix=" €")) == "-1.234,50 €"
    with pytest.raises(engine.RenderError):
        format_number("abc", Format())


def test_render_all_types(tmp_path):
    img = io.BytesIO()
    Image.new("RGB", (40, 40), "red").save(img, "PNG")
    with zipfile.ZipFile(tmp_path / "i.zip", "w") as z:
        z.writestr("dir/Logo.png", img.getvalue())
    els = [element(type="text", source="n"), element(type="number", source="v", format={"thousands": "."}),
           element(type="counter", format={"pad": 4, "prefix": "A-"}), element(type="image", source="f")]
    els += [element(type="barcode", source=s, symbology=k) for s, k in
            [("n", "code128"), ("n", "qr"), ("e", "ean13"), ("g", "gs1-128"), ("u", "itf"), ("c", "code39"),
             ("e8", "ean8"), ("u", "upca")]]
    for i, e in enumerate(els):  # senza sovrapposizioni
        e["box"] = {"x": 5 + 70 * (i // 5), "y": 5 + 10 * (i % 5), "w": 60, "h": 8}
    row = ["Mario", "1234,5", "logo.png", "4006381333931", "(01)09501101530003(10)AB1", "ABC-1", "96385074", "036000291452"]
    engine.render(make_pdf(tmp_path / "t.pdf", w=230), Spec(elements=els), ["n", "v", "f", "e", "g", "c", "e8", "u"],
                  [row, row], tmp_path / "o.pdf", tmp_path / "i.zip")
    with pdfplumber.open(tmp_path / "o.pdf") as p:
        text = p.pages[1].extract_text()
        used = {c["fontname"] for c in p.pages[1].chars if "FONDO" not in c["text"]}
        assert len(p.pages) == 2
    assert any("DejaVu" in f for f in used)
    missing = [s for s in ("FONDO1", "Mario", "1.234,50", "A-0002") if s not in text]
    assert not missing, (missing, text)


@pytest.mark.parametrize("el,value", [
    (element(type="barcode", source="a", symbology="ean13"), "4006381333930"),
    (element(type="image", source="a"), "manca.png"),
    (element(type="text", source="a", overflow="error"), "x" * 300),
    (element(type="text", source="a"), "漢"),
])
def test_preflight(tmp_path, el, value):
    with pytest.raises(engine.RenderError, match="Record 1"):
        engine.render(make_pdf(tmp_path / "t.pdf"), Spec(elements=[el]), ["a"], [[value]], tmp_path / "o.pdf")


def test_no_unembedded_fonts_added(tmp_path):
    from pikepdf import Pdf
    with Pdf.new() as blank:
        blank.add_blank_page(page_size=(200, 200))
        blank.save(tmp_path / "t.pdf")
    els = [element(type="text", source="a"), element(type="barcode", source="a", symbology="ean8")]
    els[1]["box"] = {"x": 5, "y": 20, "w": 40, "h": 15}
    engine.render(tmp_path / "t.pdf", Spec(elements=els), ["a"], [["96385074"]], tmp_path / "o.pdf")
    out = subprocess.run(["pdffonts", str(tmp_path / "o.pdf")], capture_output=True, text=True, check=True).stdout
    assert [line.split()[-5] for line in out.splitlines()[2:]] == ["yes"] * len(out.splitlines()[2:]), out


def test_placeholders():
    el = engine.Element(**element(type="number", source="v", content="Totale <<v>> € per <<n>> (<<numeratore>>)",
                                  format={"thousands": ".", "pad": 0}))
    col = {"v": 0, "n": 1}
    assert engine.compose(el, ["1500", "Ada"], col, 2) == "Totale 1.500,00 € per Ada (3,00)".replace("3,00", "3")
    assert engine.compose(el.model_copy(update={"content": "N. <<v>>"}), ["", ""], col, 0) == ""
    c = engine.Element(**element(type="counter", content="Pass <<numeratore>>/A", format={"pad": 4}))
    assert engine.compose(c, [], {}, 6) == "Pass 0007/A"


def colored(path, w=60, h=40):
    c = canvas.Canvas(str(path), pagesize=(w * MM, h * MM))
    c.setFillColorRGB(1, 0, 0)
    c.rect(0, 0, w * MM, h * MM, fill=1, stroke=0)
    c.save()
    return path


def pixels(path, dpi=100):
    subprocess.run(["pdftoppm", "-png", "-r", str(dpi), "-f", "1", "-l", "1", "-singlefile",
                    str(path), str(path) + "x"], check=True)
    im = Image.open(str(path) + "x.png").convert("RGB")
    return lambda x, y: im.getpixel((int(x / 25.4 * dpi), int(y / 25.4 * dpi)))


@pytest.mark.parametrize("mode", ["mirror", "scale"])
def test_generated_bleed(tmp_path, mode):
    impose(colored(tmp_path / "t.pdf"), tmp_path / "o.pdf",
           Impose(mode="none", bleed=3, bleed_mode=mode, marks=False))
    [p] = engine.check_pdf(tmp_path / "o.pdf")
    assert [round(v, 1) for v in (p["w"], p["h"], *p["trim"])] == [66, 46, 3, 3, 60, 40]
    at = pixels(tmp_path / "o.pdf")
    for point in ((0.8, 0.8), (65, 45), (33, 0.8), (3, 23), (33, 23)):
        assert at(*point)[0] > 200 and at(*point)[1] < 60, point


def test_bleed_never_covers_neighbour(tmp_path):
    from pikepdf import Pdf
    make = colored(tmp_path / "t.pdf")
    with Pdf.new() as two, Pdf.open(make) as red:
        two.pages.append(red.pages[0])
        two.add_blank_page(page_size=(60 * MM, 40 * MM))
        two.save(tmp_path / "two.pdf")
    # una colonna, due righe, senza interspazio: l'abbondanza rossa sopra non scende sulla bianca
    impose(tmp_path / "two.pdf", tmp_path / "o.pdf",
           Impose(mode="nup", cols=1, rows=2, sheet_w=100, sheet_h=120, bleed=3, bleed_mode="mirror", marks=False))
    at = pixels(tmp_path / "o.pdf")
    assert at(50, 59)[1] < 60 and at(50, 61)[1] > 200


def test_format_per_placeholder():
    el = Element(**element(type="text", content="Totale <<importo>> (<<nome>>)",
                           formats={"importo": {"thousands": ".", "suffix": " €", "decimal_in": "."}}))
    col = {"importo": 0, "nome": 1}
    assert engine.compose(el, ["1234.5", "Ana"], col, 0) == "Totale 1.234,50 € (Ana)"
    with pytest.raises(engine.RenderError):
        engine.compose(el, ["abc", "Ana"], col, 0)


def test_spot_color_written_to_pdf(tmp_path):
    el = Element(**element(type="text", source="n", style={"spot": "Pantone186", "cmyk": [0, 91, 76, 0]}))
    engine.render(make_pdf(tmp_path / "t.pdf"), Spec(elements=[el]), ["n"], [["Mario"]], tmp_path / "o.pdf")
    with Pdf.open(tmp_path / "o.pdf") as p:
        spots = [str(o[1]) for o in p.objects if isinstance(o, Array) and len(o) > 1 and o[0] == Name.Separation]
    assert any("Pantone186" in s for s in spots), spots


def test_font_preflight(tmp_path):
    fonts = {f["name"]: f["embedded"] for f in engine.check_fonts(make_pdf(tmp_path / "h.pdf"))}
    assert fonts == {"Helvetica": False}  # standard non incorporato: va segnalato
    el = Element(**element(type="text", source="n"))  # testo renderizzato con DejaVu incorporato
    engine.render(make_pdf(tmp_path / "t.pdf"), Spec(elements=[el]), ["n"], [["Mario"]], tmp_path / "o.pdf")
    fonts = {f["name"]: f["embedded"] for f in engine.check_fonts(tmp_path / "o.pdf")}
    assert fonts == {"DejaVuSans": True, "Helvetica": False}, fonts


def test_ofl_fonts_bundled_and_embedded(tmp_path):
    assert {"SourceSansPro-Regular", "SourceSerifPro-BoldIt", "SourceCodePro-It"} <= set(engine.fonts())
    el = Element(**element(type="text", source="n", style={"font": "SourceSerifPro-Regular"}))
    engine.render(make_pdf(tmp_path / "t.pdf"), Spec(elements=[el]), ["n"], [["Perché € à"]], tmp_path / "o.pdf")
    fonts = {f["name"]: f["embedded"] for f in engine.check_fonts(tmp_path / "o.pdf")}
    assert fonts["SourceSerifPro-Regular"] is True


def test_font_suggestion_table_and_heuristics():
    from pathlib import Path

    from app import fontsub

    av = {s: Path(s) for s in ["Arimo-Regular", "Arimo-Bold", "Arimo-Italic", "Arimo-BoldItalic", "Tinos-Regular",
                               "Cousine-Regular", "SourceSansPro-Regular", "SourceSerifPro-Regular", "DejaVuSans"]}
    pick = lambda n, b=False, i=False: fontsub.suggest(n, av, b, i)["font"]
    assert pick("ABCDEF+Arial-BoldMT") == "Arimo-Bold"          # sottoinsieme + stile dal nome
    assert pick("Helvetica-Oblique") == "Arimo-Italic"          # base-14 standard
    assert pick("TimesNewRomanPS-BoldItalicMT") == "Tinos-Regular"  # bold/italic mancanti -> base
    assert pick("CourierNewPSMT") == "Cousine-Regular"
    assert pick("MyriadPro-Regular") == "SourceSansPro-Regular"
    assert pick("Minion-Pro-Regular") == "SourceSerifPro-Regular"
    assert pick("Verdana") == "DejaVuSans"
    assert pick("Mystery Serif") == "Tinos-Regular"            # euristica serif sul nome
    assert pick("Helvetica", b=True) == "Arimo-Bold"            # bold dal descrittore


def test_missing_font_gets_suggestion(tmp_path):
    rows = {f["name"]: f for f in engine.check_fonts(make_pdf(tmp_path / "h.pdf"))}
    assert rows["Helvetica"]["embedded"] is False
    assert rows["Helvetica"]["suggestion"]["font"].startswith(("Arimo", "Liberation"))


def test_upload_font_validation(tmp_path, monkeypatch):
    from pathlib import Path

    monkeypatch.setattr(engine, "UPLOAD_DIR", tmp_path / "up")
    monkeypatch.setattr(engine, "FONT_DIRS", [tmp_path / "up"])
    ttf = (Path(engine.OFL_DIR) / "SourceSansPro-Regular.ttf").read_bytes()
    with pytest.raises(engine.RenderError):
        engine.upload_font(b"non e' un font", "x.ttf")
    assert engine.upload_font(ttf, "Mio Font!.ttf") == "SourceSansPro-Regular"   # nome PostScript, come nei menu
    assert (tmp_path / "up" / "MioFont.ttf").exists()
    assert "SourceSansPro-Regular" in engine.font_names()
    with pytest.raises(engine.RenderError):   # duplicato
        engine.upload_font(ttf, "Altro.ttf")


def test_system_fonts_ttc_and_exclusions(tmp_path, monkeypatch):
    """Font del computer: collezioni .ttc (una voce per faccia), esclusi CFF e font non incorporabili."""
    from pathlib import Path

    from fontTools.ttLib import TTCollection, TTFont

    sysdir = tmp_path / "Library" / "Fonts"
    sysdir.mkdir(parents=True)
    ofl = Path(engine.OFL_DIR)
    coll = TTCollection()
    coll.fonts = [TTFont(ofl / "Arimo-Regular.ttf"), TTFont(ofl / "Tinos-Bold.ttf")]
    coll.save(sysdir / "Famiglia.ttc")
    locked = TTFont(ofl / "Cousine-Regular.ttf")
    locked["OS/2"].fsType = 0x0002                       # licenza: solo anteprima
    locked["name"].setName("Bloccato-Regular", 6, 3, 1, 0x409)
    locked.save(sysdir / "Bloccato.ttf")
    (sysdir / "Finto.otf").write_bytes(b"OTTO non valido")
    monkeypatch.setattr(engine, "FONT_DIRS", [sysdir])

    names = engine.font_names()
    assert names == ["Arimo-Regular", "Tinos-Bold"], names
    assert engine.fonts()["Tinos-Bold"].index == 1
    assert engine._font("Tinos-Bold") == "Tinos-Bold"     # ReportLab registra la seconda faccia della collezione
    assert engine.fonts()["Famiglia"].index == 0          # alias per nome di file


def test_license_tokens_and_seats():
    import re as _re

    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from app import license as lic

    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key()
    key = lic.new_key()
    assert _re.fullmatch(r"VDP-([A-Z2-9]{4}-){3}[A-Z2-9]{4}", key)
    assert lic.key_hash(key) == lic.key_hash(key.lower().replace("-", " "))  # normalizzazione
    m1, m2 = lic.machine_hash("uuid-pc-1"), lic.machine_hash("uuid-pc-2")
    now, day = 1_800_000_000, 86400
    tok = lic.issue(priv, tenant="t", machine=m1, license_expires=now + 400 * day, now=now)
    assert lic.verify(tok, pub, m1, now + 59 * day) == "active"
    assert lic.verify(tok, pub, m1, now + 61 * day) == "readonly"     # tolleranza offline di 60 giorni
    with pytest.raises(ValueError):
        lic.verify(tok, pub, m2, now)                                 # token di un'altra installazione
    body, sig = tok.split(".")
    forged = body[:-2] + ("AA" if body[-2:] != "AA" else "BB") + "." + sig
    with pytest.raises(ValueError):
        lic.verify(forged, pub, m1, now)                              # corpo alterato
    short = lic.issue(priv, tenant="t", machine=m1, license_expires=now + 10 * day, now=now)
    assert lic.verify(short, pub, m1, now + 11 * day) == "readonly"   # non oltre la scadenza commerciale
    assert lic.seat_decision(3, {m1, m2}, m1) == "existing"
    assert lic.seat_decision(3, {m1, m2}, lic.machine_hash("pc-3")) == "new"
    assert lic.seat_decision(2, {m1, m2}, lic.machine_hash("pc-3")) == "full"


def test_desktop_license_flow(tmp_path, monkeypatch):
    import base64
    import json as _json
    import urllib.error

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from app import desktop_license as dl
    from app import license as lic

    priv = Ed25519PrivateKey.generate()
    pub_b64 = base64.b64encode(priv.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()
    monkeypatch.setenv("LICENSE_PUBLIC_KEY", pub_b64)
    monkeypatch.setattr(dl, "data_dir", lambda: tmp_path / "app")
    mid = lic.machine_hash("uuid-test-pc")
    monkeypatch.setattr(dl, "machine", lambda: mid)
    key = lic.new_key()
    state = {"online": True, "revoke": False}

    def fake_post(server, path, body):
        if not state["online"]:
            raise OSError("offline")
        if state["revoke"]:
            raise dl.LicenseError("Chiave non valida o scaduta")
        assert body["machine"] == mid
        if path == "deactivate":
            return {"ok": True}
        tok = lic.issue(priv, tenant="t", machine=mid, license_expires=10**10, now=int(__import__("time").time()))
        return {"token": tok}

    monkeypatch.setattr(dl, "_post", fake_post)
    monkeypatch.setattr(dl, "TRIAL_DAYS", 0)  # questo test riguarda la licenza, non la prova
    assert dl.status()["state"] == "none"
    assert dl.activate(key)["state"] == "active"
    state["online"] = False
    assert dl.refresh()["state"] == "active"                 # offline: resta il token salvato
    state["online"] = True
    state["revoke"] = True
    assert dl.refresh()["state"] == "active"                 # revocata: niente rinnovo, token ancora valido
    state["revoke"] = False
    assert dl.deactivate()["state"] == "none"
    assert not dl.license_file().exists()
    # token scaduto -> sola lettura
    stale = lic.issue(priv, tenant="t", machine=mid, license_expires=10**10, now=1_000_000)
    dl._write({"key": key, "token": stale})
    assert dl.status()["state"] == "readonly"
    dl._write({"key": key, "token": "non-un-token"})
    assert dl.status()["state"] == "invalid"
    state["online"] = False
    dl._write({"key": key, "token": stale})
    import pytest as _pytest
    with _pytest.raises(dl.Offline):
        dl.deactivate()


def _asgi(app, method, path, headers=()):
    """Chiamata ASGI minima (senza httpx): restituisce lo status HTTP."""
    import asyncio

    out = {}
    scope = {"type": "http", "method": method, "path": path, "query_string": b"",
             "headers": [(k.lower().encode(), v.encode()) for k, v in headers], "root_path": ""}

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(msg):
        if msg["type"] == "http.response.start":
            out["status"] = msg["status"]
            out["headers"] = msg["headers"]

    asyncio.run(app(scope, receive, send))
    return out


def test_desktop_gate_readonly_and_token(monkeypatch):
    from starlette.applications import Starlette
    from starlette.responses import PlainTextResponse
    from starlette.routing import Route

    from app import desktop_gate as gate
    from app import desktop_license as dl

    async def ok(request):
        return PlainTextResponse("ok")

    inner = Starlette(routes=[Route("/api/jobs", ok, methods=["GET", "POST"]),
                              Route("/api/desktop/license", ok)])
    app = gate.Gate(inner)
    monkeypatch.setenv("DESKTOP_TOKEN", "t" * 43)
    monkeypatch.setattr(gate.terms, "accepted", lambda: False)
    monkeypatch.setattr(dl, "status", lambda: {"state": "active"})
    assert _asgi(app, "POST", "/api/jobs")["status"] == 403             # condizioni d'uso non accettate
    monkeypatch.setattr(gate.terms, "accepted", lambda: True)
    monkeypatch.setattr(dl, "status", lambda: {"state": "none"})
    assert _asgi(app, "GET", "/api/jobs")["status"] == 200              # lettura sempre permessa
    assert _asgi(app, "POST", "/api/jobs")["status"] == 402             # scrittura senza licenza
    monkeypatch.setattr(dl, "status", lambda: {"state": "readonly"})
    assert _asgi(app, "POST", "/api/jobs")["status"] == 402
    monkeypatch.setattr(dl, "status", lambda: {"state": "active"})
    assert _asgi(app, "POST", "/api/jobs")["status"] == 200
    monkeypatch.setattr(dl, "status", lambda: {"state": "trial", "days_left": 3})
    assert _asgi(app, "POST", "/api/jobs")["status"] == 200              # prova in corso
    monkeypatch.setattr(dl, "status", lambda: {"state": "expired"})
    assert _asgi(app, "POST", "/api/jobs")["status"] == 402             # prova scaduta
    # canale locale: il token va in un cookie HttpOnly; senza cookie o con valore errato è negato
    from starlette.requests import Request

    def req(cookie):
        h = [(b"cookie", f"vdp_desk={cookie}".encode())] if cookie is not None else []
        return Request({"type": "http", "method": "GET", "path": "/", "headers": h, "query_string": b""})

    assert gate._authorized(req("t" * 43)) is True
    assert gate._authorized(req("x" * 43)) is False
    assert gate._authorized(req(None)) is False


def test_unlock_encrypted_pdf(tmp_path):
    src = tmp_path / "p.pdf"
    with Pdf.new() as p:
        p.add_blank_page(page_size=(200, 200))
        p.save(src, encryption=Encryption(user="utente-1234567", owner="titolare-1234567"))
    with pytest.raises(engine.RenderError, match="protetto"):  # senza password
        engine.unlock(src, "")
    with pytest.raises(engine.RenderError, match="protetto"):  # password errata
        engine.unlock(src, "sbagliata")
    engine.unlock(src, "utente-1234567")
    with Pdf.open(src) as p:
        assert not p.is_encrypted and len(p.pages) == 1
    engine.unlock(src)  # già sbloccato: nessuna modifica né errore


def test_desktop_offline_trial(tmp_path, monkeypatch):
    import json as _json

    from app import desktop_license as dl

    monkeypatch.setattr(dl, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(dl, "TRIAL_DAYS", 10)
    day, t0 = 86400, 1_800_000_000
    assert dl.status(t0) == {"state": "trial", "days_left": 10}        # primo avvio: parte la prova
    assert dl.status(t0 + 9 * day + 1)["days_left"] == 1                # ultimo giorno
    assert dl.status(t0 + 10 * day)["state"] == "expired"               # 10 giorni esatti
    assert dl.status(t0 + day)["state"] == "expired"                    # orologio riportato indietro
    (tmp_path / "trial.json").write_text("{manomesso")
    assert dl.status(t0)["state"] == "expired"                          # file illeggibile: niente prova
    (tmp_path / "trial.json").write_text(_json.dumps({"start": t0, "seen": t0}))
    assert dl.status(t0 + 2 * day)["state"] == "trial"
    monkeypatch.setattr(dl, "TRIAL_DAYS", 0)
    assert dl.status(t0)["state"] == "none"                             # build senza prova


def test_project_file_roundtrip_and_safety(tmp_path, monkeypatch):
    """.vdp: riferimenti ai file reimportati con nuovi id; rifiutati percorsi fuori da files/ e file estranei."""
    import json as _json
    import zipfile as _zip

    from app import project, storage

    monkeypatch.setattr(storage, "ROOT", tmp_path / "data")

    def build(manifest, files):
        path = tmp_path / f"l{len(list(tmp_path.glob('*.vdp')))}.vdp"
        with _zip.ZipFile(path, "w") as z:
            z.writestr("project.json", _json.dumps(manifest))
            for arc, raw in files.items():
                z.writestr(arc, raw)
        return path

    seen = []

    def ingest(kind, path, name):
        seen.append((kind, name, path.read_bytes()))
        return f"id-{len(seen)}", {"ok": True}

    ref = {"$file": "files/1-dati.csv", "name": "dati.csv", "kind": "data"}
    good = build({"format": "vdp", "version": 1, "editor": {"data": ref, "elements": [{"x": 1}]},
                  "impose": {"ops": [{"op": "insert", "input_id": {"$file": "files/2-out.pdf", "kind": "output"}}]}},
                 {"files/1-dati.csv": b"a\n1\n", "files/2-out.pdf": b"%PDF"})
    body = project.unpack("t1", good, ingest)
    assert body["editor"]["data"]["$asset"] == "id-1" and body["editor"]["elements"] == [{"x": 1}]
    assert body["impose"]["ops"][0]["input_id"]["kind"] == "pdf"     # un PDF generato torna PDF normale
    assert [s[:2] for s in seen] == [("data", "dati.csv"), ("pdf", "2-out.pdf")]

    for bad in (
        build({"format": "vdp", "version": 1, "x": {"$file": "../../etc/passwd", "kind": "data"}}, {}),
        build({"format": "vdp", "version": 1, "x": {"$file": "files/a", "kind": "script"}}, {"files/a": b"1"}),
        build({"format": "altro", "version": 1}, {}),
        build({"format": "vdp", "version": 99}, {}),
    ):
        with pytest.raises(project.ProjectError):
            project.unpack("t1", bad, ingest)
    (tmp_path / "rotto.vdp").write_bytes(b"non zip")
    with pytest.raises(project.ProjectError):
        project.unpack("t1", tmp_path / "rotto.vdp", ingest)


def test_terms_acceptance(tmp_path, monkeypatch):
    """Condizioni d'uso: versione corrente, approvazione specifica, testo non modificato."""
    from app import terms

    monkeypatch.setenv("VDP_HOME", str(tmp_path))
    assert terms.accepted() is False
    with pytest.raises(ValueError):
        terms.accept(terms.TERMS_VERSION + 1, True, True)          # versione diversa da quella mostrata
    with pytest.raises(ValueError):
        terms.accept(terms.TERMS_VERSION, False, True)       # manca l'approvazione artt. 1341-1342
    with pytest.raises(ValueError):
        terms.accept(terms.TERMS_VERSION, True, False)       # manca l'assunzione del rischio
    terms.accept(terms.TERMS_VERSION, True, True)
    assert terms.accepted() is True
    d = tmp_path
    assert list(d.rglob("terms-log.jsonl")) and list(d.rglob(f"terms-v{terms.TERMS_VERSION}-accettate.html"))
    assert terms.digest() in terms.document(1)
    monkeypatch.setattr(terms, "digest", lambda: "testo-cambiato")
    assert terms.accepted() is False                          # nuovo testo: nuova accettazione


def test_pdfvt_struttura_e_mappa_record(tmp_path):
    from app import vt
    # 4 record da 2 pagine
    src = make_pdf(tmp_path / "vdp.pdf", pages=8)
    leaves = [{"start": 2 * r, "end": 2 * r + 1, "dpm": {"Record": r + 1, "Nome": f"n{r}"}} for r in range(4)]
    dst = tmp_path / "vt.pdf"
    vt.build(src, dst, leaves, vt.builtin_srgb(), "sRGB", "sRGB", "Prova")
    with Pdf.open(dst) as pdf:
        root = pdf.Root
        assert root.DPartRoot.RecordLevel == 1
        nodes = root.DPartRoot.DPartRootNode.DParts[0]
        assert len(nodes) == 4 and int(nodes[2].DPM.VDPStudio.Record) == 3
        assert nodes[1].Start.objgen == pdf.pages[2].obj.objgen and nodes[1].End.objgen == pdf.pages[3].obj.objgen
        assert all("/DPart" in p.obj and "/TrimBox" in p.obj for p in pdf.pages)
        oi = root.OutputIntents[0]
        assert oi.S == "/GTS_PDFX" and int(oi.DestOutputProfile.N) == 3
        assert str(pdf.docinfo.GTS_PDFVTVersion) == "PDF/VT-1"
        assert b"GTS_PDFVTVersion" in root.Metadata.read_bytes()
    with pytest.raises(engine.RenderError):  # mappa che non copre tutte le pagine
        vt.build(src, tmp_path / "x.pdf", leaves[:3], vt.builtin_srgb(), "s", "s", "t")
    with pytest.raises(engine.RenderError):
        vt.icc_info(b"x" * 500)
    # il profilo del PDF di partenza viene riletto
    assert vt.source_intent(dst)[1] == "sRGB"
