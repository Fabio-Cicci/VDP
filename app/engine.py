"""Motore VDP: overlay ReportLab a blocchi + fondo condiviso come unico XObject."""
import io
import os
import re
import sys
import tempfile
import zipfile
from functools import lru_cache
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Literal, NamedTuple

from fontTools.ttLib import TTCollection
from fontTools.ttLib import TTFont as SfntFont
from pikepdf import Array, Dictionary, Name, Pdf, PasswordError
from PIL import Image
from pydantic import BaseModel, Field
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode import createBarcodeDrawing
from reportlab.graphics.shapes import STATE_DEFAULTS
from reportlab.lib.colors import CMYKColor, CMYKColorSep
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from . import fontsub

MM = 72 / 25.4
STATE_DEFAULTS["fontName"] = "DejaVuSans"  # il default Times-Roman non verrebbe incorporato
CHUNK = 500
# font del progetto (licenze libere, testi in fonts-ofl/licenses): sempre presenti, anche nell'app desktop
OFL_DIR = Path(__file__).resolve().parent.parent / "fonts-ofl"
# font caricati dall'utente (solo TrueType, vedi upload_font)
UPLOAD_DIR = Path(os.environ.get("FONT_UPLOAD_DIR", "/data/fonts"))


def system_font_dirs() -> list[Path]:
    """Cartelle dei font installati sul computer (app desktop) o sul server."""
    home = Path.home()
    if sys.platform == "darwin":
        return [Path("/System/Library/Fonts"), Path("/Library/Fonts"), home / "Library/Fonts"]
    if sys.platform == "win32":
        local = Path(os.environ.get("LOCALAPPDATA", home / "AppData/Local"))
        return [Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts", local / "Microsoft/Windows/Fonts"]
    return [Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), home / ".local/share/fonts"]


# a parità di nome vince la prima cartella: progetto, poi sistema, poi caricati. FONT_DIRS usa os.pathsep
_env_dirs = os.environ.get("FONT_DIRS")
FONT_DIRS = ([Path(p) for p in _env_dirs.split(os.pathsep)] if _env_dirs else [OFL_DIR, *system_font_dirs()]) \
    + [UPLOAD_DIR]
BARCODES = {
    "code128": "Code128", "gs1-128": "Code128", "code39": "Standard39", "ean13": "EAN13",
    "ean8": "EAN8", "upca": "UPCA", "itf": "I2of5", "qr": "QR",
}


class RenderError(ValueError):
    pass


class Box(BaseModel):
    x: float
    y: float
    w: float = Field(gt=0, le=2000)
    h: float = Field(gt=0, le=2000)


class Style(BaseModel):
    font: str = "DejaVuSans"
    size: float = Field(11, gt=1, le=500)
    cmyk: tuple[float, float, float, float] = (0, 0, 0, 100)  # anche alternativa della tinta piatta
    spot: str = Field("", max_length=40)  # nome della tinta piatta (es. Pantone 186 C)
    align: Literal["left", "center", "right"] = "left"


class Format(BaseModel):
    thousands: Literal["", ".", ",", " ", "'"] = ""
    decimal: Literal[",", "."] = ","
    decimals: int = Field(2, ge=0, le=6)
    decimal_in: Literal[",", "."] = ","
    pad: int = Field(0, ge=0, le=30)  # cifre minime della parte intera
    prefix: str = Field("", max_length=50)
    suffix: str = Field("", max_length=50)


class Counter(BaseModel):
    start: int = 1
    step: int = 1
    repeat: int = Field(1, ge=1)  # record consecutivi con lo stesso numero


class Element(BaseModel):
    page: int = Field(1, ge=1)
    type: Literal["text", "number", "barcode", "image", "counter"]
    source: str = ""
    content: str = Field("", max_length=2000)  # testo libero con <<campo>>
    box: Box
    style: Style = Style()
    format: Format = Format()
    counter: Counter = Counter()
    formats: dict[str, Format] = Field({}, max_length=20)  # formato numerico per colonna, nel testo libero
    symbology: str = "code128"
    show_text: bool = True
    overflow: Literal["shrink", "wrap", "error"] = "shrink"


class Spec(BaseModel):
    elements: list[Element] = Field(max_length=200)


class FontRef(NamedTuple):
    path: Path
    index: int  # faccia dentro una collezione .ttc; 0 per i .ttf


FONT_EXT = {".ttf", ".ttc"}


def _faces(path: Path) -> list[tuple[str, int]]:
    """Facce incorporabili di un file: TrueType (glyf), cmap Unicode, licenza che consente l'incorporamento.
    Esclusi i CFF/.otf (ReportLab non li incorpora) e i font a colori o bitmap."""
    try:
        faces = TTCollection(path, lazy=True).fonts if path.suffix.lower() == ".ttc" else [SfntFont(path, lazy=True)]
    except Exception:  # file danneggiati o formati non gestiti: si ignorano
        return []
    out = []
    try:
        for i, f in enumerate(faces):
            if "glyf" not in f or "OS/2" not in f or f["OS/2"].fsType & FSTYPE_RESTRICTED:
                continue
            if not any(t.isUnicode() for t in f["cmap"].tables):
                continue
            name = re.sub(r"[^A-Za-z0-9_.+-]", "", f["name"].getDebugName(6) or "") or path.stem
            out.append((name, i))
    except Exception:
        return []
    finally:
        for f in faces:
            f.close()
    return out


def _dirs_signature() -> tuple:
    """Cambia quando si aggiunge o toglie un font: l'indice si ricostruisce."""
    sig = []
    for d in FONT_DIRS:
        if d.is_dir():
            sig.extend((str(x), x.stat().st_mtime_ns) for x in [d, *(y for y in d.rglob("*") if y.is_dir())])
    return tuple(sig)


@lru_cache(maxsize=2)
def _index(signature: tuple) -> tuple[dict[str, FontRef], dict[str, FontRef]]:
    """(facce per nome PostScript, alias per nome di file usati dai modelli esistenti)."""
    faces: dict[str, FontRef] = {}
    aliases: dict[str, FontRef] = {}
    for d in FONT_DIRS:
        if not d.is_dir():
            continue
        for p in sorted(d.rglob("*")):
            if p.suffix.lower() in FONT_EXT and p.is_file():
                for name, i in _faces(p):
                    faces.setdefault(name, FontRef(p, i))
                    if i == 0:
                        aliases.setdefault(p.stem, FontRef(p, 0))
    return faces, aliases


def fonts() -> dict[str, FontRef]:
    """Font utilizzabili (progetto, computer, caricati), per nome PostScript o nome del file."""
    faces, aliases = _index(_dirs_signature())
    return {**aliases, **faces}


def font_names() -> list[str]:
    """Nomi da mostrare nei menu: uno per faccia."""
    return sorted(_index(_dirs_signature())[0], key=str.lower)


FONT_MAX = 20 << 20
FSTYPE_RESTRICTED = 0x0002  # licenza "solo anteprima": non incorporabile


def upload_font(raw: bytes, filename: str) -> str:
    """Valida un TrueType installabile e lo salva in UPLOAD_DIR. Restituisce il nome del font."""
    if len(raw) > FONT_MAX:
        raise RenderError("Font troppo grande (max 20 MB)")
    try:
        sfnt = SfntFont(io.BytesIO(raw))
    except Exception as e:
        raise RenderError("File font non valido") from e
    if "glyf" not in sfnt:  # OTF/CFF: ReportLab non li incorpora
        raise RenderError("Serve un font TrueType (.ttf); i .otf CFF non sono supportati")
    if sfnt["OS/2"].fsType & FSTYPE_RESTRICTED:
        raise RenderError("La licenza del font non ne consente l'incorporamento")
    stem = re.sub(r"[^A-Za-z0-9_-]", "", Path(filename).stem)[:60] or "Font"
    # nei menu compare il nome PostScript: è quello che non deve esistere già (file o computer)
    name = re.sub(r"[^A-Za-z0-9_.+-]", "", sfnt["name"].getDebugName(6) or "") or stem
    if name in fonts() or stem in fonts():
        raise RenderError(f"Esiste già un font chiamato {name if name in fonts() else stem}")
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    tmp = UPLOAD_DIR / f".{stem}.part"
    tmp.write_bytes(raw)
    tmp.replace(UPLOAD_DIR / f"{stem}.ttf")
    return name


def _ink(style: Style):
    c, m, y, k = (v / 100 for v in style.cmyk)
    return CMYKColorSep(c, m, y, k, spotName=style.spot) if style.spot else CMYKColor(c, m, y, k)


def _font(name: str) -> str:
    if name not in pdfmetrics.getRegisteredFontNames():
        ref = fonts().get(name)
        if not ref:
            raise RenderError(f"Font non disponibile: {name}")
        try:
            pdfmetrics.registerFont(TTFont(name, str(ref.path), subfontIndex=ref.index))
        except Exception as e:  # tabelle che ReportLab non sa leggere
            raise RenderError(f"Font non utilizzabile: {name}") from e
    return name


def format_number(raw: str, f: Format) -> str:
    s = re.sub(r"[\s€$']", "", raw)
    if not s:
        return ""
    s = s.replace("." if f.decimal_in == "," else ",", "").replace(f.decimal_in, ".")
    try:
        d = Decimal(s)
        if not d.is_finite():
            raise InvalidOperation
        d = d.quantize(Decimal(1).scaleb(-f.decimals), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        raise RenderError(f"Numero non valido: {raw!r}")
    integer, _, frac = f"{abs(d):f}".partition(".")
    integer = integer.zfill(f.pad)
    if f.thousands:
        integer = re.sub(r"(?<=\d)(?=(\d{3})+$)", f.thousands, integer)
    sign = "-" if d < 0 else ""
    return f"{f.prefix}{sign}{integer}{f.decimal + frac if frac else ''}{f.suffix}"


TOKEN = re.compile(r"<<([^<>]+)>>")
COUNTER = "numeratore"


def template_of(el: Element) -> str:
    return el.content or f"<<{COUNTER if el.type == 'counter' else el.source}>>"


def compose(el: Element, row: list[str], col: dict[str, int], index: int) -> str:
    """Sostituisce i segnaposto; se tutti i dati sono vuoti non stampa nemmeno il testo fisso."""
    values = []

    def value(m):
        name = m.group(1).strip()
        if name == COUNTER and (el.type == "counter" or name not in col):
            n = el.counter.start + index // el.counter.repeat * el.counter.step
            f = el.format.model_copy(update={"decimals": 0, "decimal_in": ",", "prefix": "", "suffix": ""})
            v = format_number(str(n), f)
            if el.type == "counter":
                v = el.format.prefix + v + el.format.suffix
        else:
            v = row[col[name]]
            if name == el.source and el.type == "number":
                v = format_number(v, el.format)
            elif name == el.source and el.type == "text" and v:
                v = el.format.prefix + v + el.format.suffix
            elif name in el.formats and v:
                v = format_number(v, el.formats[name])  # formato proprio del segnaposto
        values.append(v)
        return v

    text = TOKEN.sub(value, template_of(el))
    return "" if values and not any(values) else text


def _wrap(text, font, size, width):
    lines = []
    for para in text.splitlines():
        line = ""
        for word in para.split():
            probe = f"{line} {word}".strip()
            if line and pdfmetrics.stringWidth(probe, font, size) > width:
                lines.append(line)
                line = word
            else:
                line = probe
        lines.append(line)
    return lines


def _draw_text(c, el: Element, text: str, w: float, h: float):
    if not text:
        return
    font = _font(el.style.font)
    face = pdfmetrics.getFont(font).face
    missing = {ch for ch in text if not ch.isspace() and ord(ch) not in face.charToGlyph}
    if missing:
        raise RenderError(f"Il font {font} non contiene: {''.join(sorted(missing))}")
    size = el.style.size
    if el.overflow == "wrap":
        lines = _wrap(text, font, size, w)
    else:
        lines = text.splitlines() or [""]
    widest = max(pdfmetrics.stringWidth(t, font, size) for t in lines)
    if widest > w + 0.01:
        if el.overflow != "shrink":
            raise RenderError(f"Testo fuori dal riquadro: {text[:40]!r}")
        size *= w / widest
    leading = size * 1.2
    if leading * len(lines) > h + 0.2 * size:
        if el.overflow != "shrink":
            raise RenderError(f"Testo troppo alto per il riquadro: {text[:40]!r}")
        size *= h / (leading * len(lines))
        leading = size * 1.2
    c.setFont(font, size)
    c.setFillColor(_ink(el.style))
    y = h - size * 0.95
    for line in lines:
        if el.style.align == "right":
            c.drawRightString(w, y, line)
        elif el.style.align == "center":
            c.drawCentredString(w / 2, y, line)
        else:
            c.drawString(0, y, line)
        y -= leading


def _check_digit(body: str) -> str:
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return str((10 - total % 10) % 10)


def _draw_barcode(c, el: Element, value: str, w: float, h: float):
    if not value:
        return
    sym = el.symbology
    if sym not in BARCODES:
        raise RenderError(f"Simbologia non supportata: {sym}")
    lengths = {"ean13": 13, "ean8": 8, "upca": 12}
    if sym in lengths:
        n = lengths[sym]
        if not (value.isascii() and value.isdigit() and len(value) in (n - 1, n)):
            raise RenderError(f"{sym}: servono {n - 1} o {n} cifre, ricevuto {value!r}")
        if len(value) == n and _check_digit(value[:-1]) != value[-1]:
            raise RenderError(f"{sym}: cifra di controllo errata in {value!r}")
        value = value[: n - 1]  # ReportLab ricalcola la cifra di controllo
    elif sym == "itf" and not (value.isascii() and value.isdigit() and len(value) % 2 == 0):
        raise RenderError(f"itf: serve un numero pari di cifre, ricevuto {value!r}")
    elif sym == "code39" and not re.fullmatch(r"[0-9A-Z\-. $/+%]+", value):
        raise RenderError(f"code39: caratteri non ammessi in {value!r}")
    elif sym in ("code128", "gs1-128") and not all(32 <= ord(ch) < 127 for ch in value):
        raise RenderError(f"{sym}: solo ASCII stampabile, ricevuto {value!r}")
    color = _ink(el.style)
    kw = {"value": value, "barFillColor": color}
    if sym == "qr":
        kw.update(barLevel="M", barBorder=4)
    else:
        font = _font("DejaVuSans")  # il default Helvetica non verrebbe incorporato
        kw.update(humanReadable=el.show_text, fontName=font)
        if sym in lengths:
            kw.update(barStrokeColor=color, barStrokeWidth=0.01, textColor=color)
        else:
            kw.update(barStrokeColor=None, textColor=color)
        if sym == "gs1-128":
            # input "(01)...": AI a lunghezza variabile separati da FNC1
            parts = re.findall(r"\((\d{2,4})\)([^()]+)", value)
            if not parts or "".join(f"({a}){v}" for a, v in parts) != value:
                raise RenderError(f"gs1-128: usare il formato (AI)valore, ricevuto {value!r}")
            fixed = ("00", "01", "02", "11", "12", "13", "15", "16", "17", "20")
            data = "\xf1"
            for i, (ai, v) in enumerate(parts):
                data += ai + v + ("\xf1" if ai not in fixed and i < len(parts) - 1 else "")
            kw.update(value=data, humanReadable=False)
        if sym in ("code39", "itf"):
            kw.update(checksum=0)  # il valore del file non va alterato
    try:
        if sym == "qr":
            d = createBarcodeDrawing("QR", **kw)
        else:
            # si adatta l'altezza delle barre, così testo e moduli non si deformano
            d = createBarcodeDrawing(BARCODES[sym], barHeight=100, **kw)
            bar = max(15, h * d.width / w - (d.height - 100))
            d = createBarcodeDrawing(BARCODES[sym], barHeight=bar, **kw)
    except Exception as e:
        raise RenderError(f"{sym}: valore non codificabile {value!r}") from e
    k = min(w / d.width, h / d.height)  # zone di rispetto incluse nel riquadro
    c.saveState()
    c.translate((w - d.width * k) / 2, (h - d.height * k) / 2)
    c.scale(k, k)
    renderPDF.draw(d, c, 0, 0)
    c.restoreState()


class Images:
    """Immagini da ZIP, abbinate per nome file; nessun percorso del ZIP viene usato su disco."""

    def __init__(self, zip_path: Path | None, tmp: Path):
        self.zip = zipfile.ZipFile(zip_path) if zip_path else None
        self.index = {}
        if self.zip:
            self.index = {Path(i.filename).name.lower(): i for i in self.zip.infolist() if not i.is_dir()}
        self.tmp, self.cache = tmp, {}

    def get(self, name: str) -> str:
        key = Path(name.strip().replace("\\", "/")).name.lower()
        if key not in self.cache:
            info = self.index.get(key)
            if not info:
                raise RenderError(f"Immagine mancante: {name!r}")
            if info.file_size > 50_000_000:
                raise RenderError(f"Immagine troppo grande: {name!r}")
            path = self.tmp / f"img{len(self.cache)}{Path(key).suffix}"
            path.write_bytes(self.zip.read(info))
            try:
                with Image.open(path) as im:
                    im.verify()
            except Exception as e:
                raise RenderError(f"Immagine illeggibile: {name!r}") from e
            self.cache[key] = str(path)
        return self.cache[key]


FONT_FILES = ("/FontFile", "/FontFile2", "/FontFile3")


def check_fonts(path: Path) -> list[dict]:
    """Font usati dal PDF (anche nei moduli) e se sono incorporati."""
    found: dict[str, bool] = {}
    flags: dict[str, tuple[bool, bool]] = {}  # grassetto/corsivo dal descrittore, per il suggerimento
    seen: set[tuple[int, int]] = set()
    try:
        with Pdf.open(path) as pdf:
            stack = [p.resources for p in pdf.pages]
            while stack:
                res = stack.pop()
                if res is None or not res.keys():
                    continue
                if res.is_indirect:
                    if res.objgen in seen:
                        continue
                    seen.add(res.objgen)
                for f in (res.get("/Font") or {}).values():
                    kind = str(f.get("/Subtype", ""))
                    desc = f.get("/FontDescriptor")
                    if kind == "/Type0":
                        desc = f.DescendantFonts[0].get("/FontDescriptor")
                    name = re.sub(r"^[A-Z]{6}\+", "", str(f.get("/BaseFont", "?"))[1:])
                    embedded = kind == "/Type3" or (desc is not None and any(k in desc for k in FONT_FILES))
                    found[name] = found.get(name, True) and embedded
                    if not embedded and desc is not None:
                        flags.setdefault(name, (
                            int(desc.get("/FontWeight", 400)) >= 600 or int(desc.get("/StemV", 0)) >= 140,
                            float(desc.get("/ItalicAngle", 0)) != 0,
                        ))
                for x in (res.get("/XObject") or {}).values():
                    if x.get("/Subtype") == "/Form":
                        stack.append(x.get("/Resources"))
    except Exception as e:
        raise RenderError("PDF illeggibile o protetto") from e
    available = fonts()
    out = []
    for n, e in sorted(found.items()):
        row = {"name": n, "embedded": e}
        if not e:  # font mancante: il motore propone il più simile installato
            row["suggestion"] = fontsub.suggest(n, available, *flags.get(n, (False, False)))
        out.append(row)
    return out


def unlock(path: Path, password: str = "") -> None:
    """Rimuove la cifratura in place: i passi successivi aprono il file senza password."""
    tmp = path.with_suffix(".unlocked.pdf")
    try:
        with Pdf.open(path, password=password) as pdf:
            if not pdf.is_encrypted:  # pikepdf al salvataggio non cifra: nessuna opzione encryption
                return
            pdf.save(tmp)
    except PasswordError as e:
        raise RenderError("PDF protetto: password mancante o errata") from e
    except Exception as e:  # file corrotti: qpdf tenta la riparazione all'apertura
        raise RenderError("PDF illeggibile") from e
    tmp.replace(path)


def check_pdf(path: Path) -> list[dict]:
    """Valida un PDF e restituisce dimensioni e rifilo (mm, dall'angolo alto sinistro)."""
    try:
        with Pdf.open(path) as pdf:
            out = []
            for p in pdf.pages:
                if int(p.obj.get("/Rotate", 0)) % 360:
                    raise RenderError("Pagine ruotate non supportate: riesporta il PDF senza rotazione")
                x1, y1, x2, y2 = map(float, p.cropbox)
                t = [float(v) for v in p.trimbox]
                out.append({"w": (x2 - x1) / MM, "h": (y2 - y1) / MM,
                            "trim": [(t[0] - x1) / MM, (y2 - t[3]) / MM,
                                     (t[2] - t[0]) / MM, (t[3] - t[1]) / MM]})
    except RenderError:
        raise
    except Exception as e:
        raise RenderError("PDF illeggibile o protetto") from e
    if not out:
        raise RenderError("PDF senza pagine")
    return out


def render(template: Path, spec: Spec, columns: list[str], rows: list[list[str]], out_path: Path,
           images_zip: Path | None = None, first_index: int = 0, progress=lambda done: None):
    col = {c: i for i, c in enumerate(columns)}
    for el in spec.elements:
        names = [el.source] if el.type == "image" else [n.strip() for n in TOKEN.findall(template_of(el))]
        for name in names:
            if name not in col and (name != COUNTER or el.type == "image"):
                raise RenderError(f"Colonna inesistente: {name!r}")
    with tempfile.TemporaryDirectory() as td, Pdf.open(template) as base, Pdf.new() as out:
        images = Images(images_zip, Path(td))
        n_pages = len(base.pages)
        if any(el.page > n_pages for el in spec.elements):
            raise RenderError("Elemento su una pagina inesistente")
        backgrounds, geometry = [], []
        for p in base.pages:
            boxes = {k: [float(v) for v in getattr(p, k.lower())]
                     for k in ("MediaBox", "CropBox", "TrimBox", "BleedBox")}
            form = p.as_form_xobject()
            form.BBox = Array(boxes["MediaBox"])  # di default taglierebbe le abbondanze
            backgrounds.append(out.copy_foreign(base.make_indirect(form)))
            geometry.append(boxes)
        errors: list[str] = []
        keep = []  # i PDF sorgente devono restare aperti fino al salvataggio
        for start in range(0, len(rows), CHUNK):
            chunk = rows[start : start + CHUNK]
            buf = io.BytesIO()
            c = canvas.Canvas(buf, pageCompression=1, initialFontName=_font("DejaVuSans"))
            for offset, row in enumerate(chunk):
                index = first_index + start + offset
                for page_no, boxes in enumerate(geometry, 1):
                    mx1, my1, mx2, my2 = boxes["MediaBox"]
                    cx1, _, _, cy2 = boxes["CropBox"]
                    c.setPageSize((mx2, my2))
                    for el in (e for e in spec.elements if e.page == page_no):
                        w, h = el.box.w * MM, el.box.h * MM
                        c.saveState()
                        c.translate(cx1 + el.box.x * MM, cy2 - el.box.y * MM - h)
                        try:
                            if el.type == "image":
                                value = row[col[el.source]].strip()
                                if value:
                                    c.drawImage(images.get(value), 0, 0, w, h,
                                                preserveAspectRatio=True, mask="auto")
                            elif el.type == "barcode":
                                _draw_barcode(c, el, compose(el, row, col, index).strip(), w, h)
                            else:
                                _draw_text(c, el, compose(el, row, col, index), w, h)
                        except RenderError as e:
                            errors.append(f"Record {index + 1}: {e}")
                        c.restoreState()
                    c.showPage()
                if len(errors) >= 20:
                    raise RenderError("\n".join(errors))
            c.save()
            buf.seek(0)
            overlay = Pdf.open(buf)
            keep.append(overlay)
            for i, ov_page in enumerate(overlay.pages):
                boxes = geometry[i % n_pages]
                ov = out.copy_foreign(overlay.make_indirect(ov_page.as_form_xobject()))
                page = out.add_blank_page()
                for k, v in boxes.items():
                    page.obj[Name("/" + k)] = Array(v)
                page.obj.Resources = Dictionary(XObject=Dictionary(Bg=backgrounds[i % n_pages], Ov=ov))
                page.obj.Contents = out.make_stream(b"q /Bg Do Q q /Ov Do Q")
            progress(start + len(chunk))
        if errors:
            raise RenderError("\n".join(errors))
        out.save(out_path)
        for o in keep:
            o.close()
        if images.zip:
            images.zip.close()
