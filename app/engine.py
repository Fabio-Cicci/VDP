"""Motore VDP: overlay ReportLab a blocchi + fondo condiviso come unico XObject."""
import hashlib
import io
import os
import re
import sys
import tempfile
import time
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
from reportlab.lib.colors import CMYKColor, CMYKColorSep, Color
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from . import fontindex, fontsub

MM = 72 / 25.4
STATE_DEFAULTS["fontName"] = "DejaVuSans"  # il default Times-Roman non verrebbe incorporato
CHUNK = 500
# font del progetto (licenze libere, testi in fonts-ofl/licenses): sempre presenti, anche nell'app desktop
OFL_DIR = Path(__file__).resolve().parent.parent / "fonts-ofl"
# font caricati dall'utente (solo TrueType, vedi upload_font)
UPLOAD_DIR = Path(os.environ.get("FONT_UPLOAD_DIR", "/data/fonts"))
# font del computer con licenza restrittiva, resi disponibili dall'utente dopo l'avviso (vedi accept_restricted_font)
RESTRICTED_DIR = Path(os.environ.get("FONT_RESTRICTED_DIR", str(UPLOAD_DIR.parent / "fonts-licenza")))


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
    + [UPLOAD_DIR, RESTRICTED_DIR]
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


CMYK = tuple[float, float, float, float]


class Style(BaseModel):
    font: str = "DejaVuSans"
    size: float = Field(11, gt=1, le=500)
    color_mode: Literal["cmyk", "rgb"] = "cmyk"  # RGB solo per l'anteprima: il preflight avvisa
    cmyk: CMYK = (0, 0, 0, 100)  # anche alternativa della tinta piatta
    rgb: tuple[float, float, float] = (0, 0, 0)  # 0-255
    spot: str = Field("", max_length=40)  # nome della tinta piatta (es. Pantone 186 C)
    align: Literal["left", "center", "right", "justify"] = "left"
    valign: Literal["top", "middle", "bottom"] = "top"
    bold: bool = False
    italic: bool = False
    underline: bool = False
    strike: bool = False
    leading: float = Field(1.2, ge=0.5, le=5)  # interlinea, multiplo della dimensione
    tracking: float = Field(0, ge=-20, le=100)  # punti tipografici tra i caratteri
    case: Literal["none", "upper", "lower", "smallcaps"] = "none"
    min_size: float = Field(6, gt=1, le=500)  # riduzione automatica fino a qui
    background: bool = False
    bg_cmyk: CMYK = (0, 0, 0, 0)
    neg_color: bool = False  # numeri negativi in un altro colore
    neg_cmyk: CMYK = (0, 100, 100, 0)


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
    end: int | None = None  # ultimo numero atteso: con dati generati fissa le copie, altrimenti è un controllo
    step: int = 1
    repeat: int = Field(1, ge=1)  # record consecutivi con lo stesso numero
    scope: Literal["record", "page"] = "record"  # un numero per record o per pagina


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
    module: float = Field(0, ge=0, le=5)  # mm, larghezza del modulo; 0 = adatta al riquadro
    min_module: float = Field(0.25, ge=0, le=5)  # sotto questo valore il preflight avvisa
    overflow: Literal["shrink", "wrap", "error"] = "shrink"
    wrap: bool = False  # a capo automatico
    rotate: Literal[0, 90, 180, 270] = 0  # gradi in senso orario
    fit: Literal["contain", "fill", "cover"] = "contain"  # immagini: contieni, riempi, ritaglia
    border: float = Field(0, ge=0, le=20)  # pt, bordo dell'immagine


class Spec(BaseModel):
    elements: list[Element] = Field(max_length=200)


class FontRef(NamedTuple):
    path: Path
    index: int  # faccia dentro una collezione .ttc/.otc; 0 per i font singoli
    cff: bool = False  # OpenType con contorni CFF: per ReportLab si converte in TrueType (vedi _truetype)


FONT_EXT = {".ttf", ".ttc", ".otf", ".otc"}
CFF_MAX_GLYPHS = 30_000  # oltre (CJK completi) la conversione dura minuti: il font non si offre


class FaceInfo(NamedTuple):
    family: str
    bold: bool
    italic: bool
    source: str  # program | system | uploaded | accepted


class Face(NamedTuple):
    name: str
    index: int
    family: str
    bold: bool
    italic: bool
    locked: bool  # fsType: licenza che vieta l'incorporamento
    license: str
    url: str
    cff: bool = False


def _faces(path: Path) -> list[Face]:
    """Facce utilizzabili di un file: TrueType (glyf) o OpenType CFF, con cmap Unicode. `locked` segnala la licenza
    che vieta l'incorporamento: chi chiama decide se escluderle. I CFF2 (variabili) e i CFF enormi sono esclusi."""
    try:
        faces = TTCollection(path, lazy=True).fonts if path.suffix.lower() in (".ttc", ".otc") \
            else [SfntFont(path, lazy=True)]
    except Exception:  # file danneggiati o formati non gestiti: si ignorano
        return []
    out = []
    try:
        for i, f in enumerate(faces):
            cff = "CFF " in f
            if not (cff or "glyf" in f) or "OS/2" not in f or (cff and f["maxp"].numGlyphs > CFF_MAX_GLYPHS):
                continue
            if not any(t.isUnicode() for t in f["cmap"].tables):
                continue
            name = re.sub(r"[^A-Za-z0-9_.+-]", "", f["name"].getDebugName(6) or "") or path.stem
            os2, names = f["OS/2"], f["name"]
            family = (names.getDebugName(16) or names.getDebugName(1) or name).strip()
            bold = bool(os2.fsSelection & 0x20) or os2.usWeightClass >= 600
            italic = bool(os2.fsSelection & 0x01) or "italic" in (names.getDebugName(2) or "").lower() \
                or "oblique" in (names.getDebugName(2) or "").lower()
            out.append(Face(name, i, family, bold, italic, bool(os2.fsType & FSTYPE_RESTRICTED),
                            (names.getDebugName(13) or "").strip()[:600], (names.getDebugName(14) or "").strip()[:200], cff))
    except Exception:
        return []
    finally:
        for f in faces:
            f.close()
    return out


_SIG: tuple[float, tuple, tuple] = (0.0, (), ())


def _dirs_signature() -> tuple:
    """Cambia quando si aggiunge o toglie un font: l'indice si ricostruisce.
    La scansione delle cartelle si ripete al massimo ogni 3 secondi (render e preflight la chiedono per record)."""
    global _SIG
    now, dirs = time.monotonic(), tuple(map(str, FONT_DIRS))
    if now - _SIG[0] < 3 and _SIG[1] == dirs:
        return _SIG[2]
    sig = []
    for d in FONT_DIRS:
        if d.is_dir():
            sig.extend((str(x), x.stat().st_mtime_ns) for x in [d, *(y for y in d.rglob("*") if y.is_dir())])
    if _scans_system():  # font attivi nel sistema, riletti solo con refresh_fonts()
        sig.append(hash(tuple(map(str, fontindex.os_font_files()))))
    _SIG = (time.monotonic(), dirs, tuple(sig))
    return _SIG[2]


def refresh_fonts() -> None:
    """Rilegge i font attivi e le cartelle: da chiamare su richiesta dell'utente (apertura di «Scegli font»)."""
    global _SIG
    fontindex.forget_os_files()
    _SIG = (0.0, (), ())


def warm_fonts() -> None:
    """Costruisce l'indice in anticipo (all'avvio dell'app), così la prima apertura dei menu è immediata."""
    try:
        font_names()
    except Exception:
        pass


def _source(p: Path) -> str:
    return "program" if OFL_DIR in p.parents else "uploaded" if UPLOAD_DIR in p.parents \
        else "accepted" if RESTRICTED_DIR in p.parents else "system"


_faces_cache = fontindex.FaceCache(lambda: os.environ.get("FONT_INDEX_DB") or UPLOAD_DIR.parent / "font-index.sqlite3")


def _scans_system() -> bool:
    return any(d in FONT_DIRS for d in system_font_dirs())


def _candidates() -> list[Path]:
    """File di font in ordine di priorità: cartelle configurate e, per il computer, i font attivi nel sistema."""
    files = [p for d in FONT_DIRS if d.is_dir() for p in sorted(d.rglob("*"))
             if p.suffix.lower() in FONT_EXT and p.is_file()]
    if _scans_system():  # attivati da Font Book, Adobe Fonts o altri gestori: fuori dalle cartelle standard
        known, own = set(files), (OFL_DIR, UPLOAD_DIR, RESTRICTED_DIR)
        files += [p for p in fontindex.os_font_files()
                  if p.suffix.lower() in FONT_EXT and p not in known and not any(o in p.parents for o in own)]
    return files


@lru_cache(maxsize=2)
def _scan(signature: tuple) -> list[tuple[Path, list[Face]]]:
    """Facce di ogni file candidato; la cache su disco evita di rileggere i file già visti."""
    with _faces_cache.session() as cache:
        return [(p, [Face(*f) for f in cache.get(p, _faces)]) for p in _candidates()]


@lru_cache(maxsize=2)
def _index(signature: tuple) -> tuple[dict[str, FontRef], dict[str, FontRef], dict[str, FaceInfo]]:
    """(facce per nome PostScript, alias per nome di file usati dai modelli esistenti, famiglia e stile)."""
    faces: dict[str, FontRef] = {}
    aliases: dict[str, FontRef] = {}
    info: dict[str, FaceInfo] = {}
    for p, found in _scan(signature):
        for f in found:
            if f.locked and RESTRICTED_DIR not in p.parents:  # solo quelli accettati dall'utente
                continue
            if f.name not in faces:
                faces[f.name] = FontRef(p, f.index, f.cff)
                info[f.name] = FaceInfo(f.family, f.bold, f.italic, _source(p))
            if f.index == 0:
                aliases.setdefault(p.stem, FontRef(p, 0, f.cff))
    return faces, aliases, info


@lru_cache(maxsize=2)
def _locked(signature: tuple) -> dict[str, tuple[FontRef, Face]]:
    """Font del computer compatibili ma esclusi dai menu per la licenza, per nome PostScript."""
    present = _index(signature)[0]
    out: dict[str, tuple[FontRef, Face]] = {}
    for p, found in _scan(signature):
        if _source(p) != "system":
            continue
        for f in found:
            if f.locked and f.name not in present and f.name not in out:
                out[f.name] = (FontRef(p, f.index, f.cff), f)
    return out


def restricted_fonts() -> list[dict]:
    """Font installati sul computer, compatibili ma non nei menu perché la licenza ne vieta l'incorporamento."""
    found = _locked(_dirs_signature())
    return [{"name": n, "family": f.family, "bold": f.bold, "italic": f.italic, "license": f.license, "url": f.url}
            for n, (_, f) in sorted(found.items(), key=lambda kv: kv[0].lower())]


def accept_restricted_font(name: str) -> str:
    """Rende disponibile un font con licenza restrittiva (copia locale). L'avviso all'utente è a carico di chi chiama."""
    found = _locked(_dirs_signature()).get(name)
    if not found:
        raise RenderError("Font non trovato tra quelli bloccati dalla licenza")
    ref, _ = found
    RESTRICTED_DIR.mkdir(parents=True, exist_ok=True)
    target = RESTRICTED_DIR / f"{re.sub(r'[^A-Za-z0-9_.+-]', '', name)}{'.otf' if ref.cff else '.ttf'}"
    tmp = target.with_name(f".{target.name}.part")
    f = SfntFont(ref.path, fontNumber=ref.index, lazy=True)  # una sola faccia, anche se arriva da una .ttc
    try:
        f.save(tmp)
    finally:
        f.close()
    if tmp.stat().st_size > FONT_MAX:
        tmp.unlink()
        raise RenderError("Font troppo grande (max 20 MB)")
    tmp.replace(target)
    global _SIG
    _SIG = (0.0, (), ())
    return name


def fonts() -> dict[str, FontRef]:
    """Font utilizzabili (progetto, computer, caricati), per nome PostScript o nome del file."""
    faces, aliases, _ = _index(_dirs_signature())
    return {**aliases, **faces}


def font_names() -> list[str]:
    """Nomi da mostrare nei menu: uno per faccia."""
    return sorted(_index(_dirs_signature())[0], key=str.lower)


def font_info() -> dict[str, dict]:
    """Famiglia, stile e provenienza (programma, sistema, caricato) di ogni faccia."""
    return {n: i._asdict() for n, i in _index(_dirs_signature())[2].items()}


def face_for(name: str, bold: bool, italic: bool) -> tuple[str, bool]:
    """Faccia della stessa famiglia con lo stile richiesto. Se manca: la più vicina e False (avviso)."""
    _, _, info = _index(_dirs_signature())
    base = info.get(name)
    if base is None:  # alias per nome di file: nessuna famiglia nota
        return name, not (bold or italic)
    if (base.bold, base.italic) == (bold, italic):
        return name, True
    siblings = {(i.bold, i.italic): n for n, i in sorted(info.items()) if i.family == base.family}
    if (bold, italic) in siblings:
        return siblings[bold, italic], True
    for key in ((bold, False), (False, italic), (False, False)):  # prima il grassetto, poi il corsivo
        if key in siblings:
            return siblings[key], False
    return name, False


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
    cff = "CFF " in sfnt
    if not (cff or "glyf" in sfnt) or "OS/2" not in sfnt:  # CFF2 e bitmap non sono utilizzabili
        raise RenderError("Serve un font TrueType o OpenType CFF (.ttf, .otf)")
    if cff and sfnt["maxp"].numGlyphs > CFF_MAX_GLYPHS:
        raise RenderError("Font troppo complesso (oltre 30.000 glifi)")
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
    tmp.replace(UPLOAD_DIR / f"{stem}{'.otf' if cff else '.ttf'}")
    global _SIG
    _SIG = (0.0, (), ())  # il nuovo font è subito disponibile
    return name


def _ink(style: Style, cmyk: CMYK | None = None, spot: bool = True):
    """Colore di stampa: tinta piatta, CMYK o RGB. cmyk sostituisce il colore principale (sfondo, negativi)."""
    if cmyk is None and style.color_mode == "rgb":
        return Color(*(v / 255 for v in style.rgb))
    c, m, y, k = (v / 100 for v in (cmyk or style.cmyk))
    return CMYKColorSep(c, m, y, k, spotName=style.spot) if spot and style.spot and cmyk is None \
        else CMYKColor(c, m, y, k)


FONT_CACHE = Path(os.environ.get("FONT_CACHE_DIR") or UPLOAD_DIR.parent / "fonts-cache")


def cff_to_truetype(font: SfntFont) -> None:
    """Sostituisce i contorni CFF (cubici) con contorni TrueType (quadratici, errore max 1/1000 em): ReportLab
    incorpora solo TrueType. Metriche, cmap, kerning e nomi restano quelli del font."""
    from fontTools.pens.cu2quPen import Cu2QuPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.ttLib import newTable

    order, gs = font.getGlyphOrder(), font.getGlyphSet()
    upem = font["head"].unitsPerEm
    glyphs = {}
    for name in order:
        pen = TTGlyphPen(gs)
        gs[name].draw(Cu2QuPen(pen, max_err=upem / 1000, reverse_direction=True))
        glyphs[name] = pen.glyph()
    glyf = newTable("glyf")
    glyf.glyphOrder, glyf.glyphs = order, glyphs
    font["loca"], font["glyf"] = newTable("loca"), glyf
    for tag in ("CFF ", "VORG"):
        if tag in font:
            del font[tag]
    font.sfntVersion = "\000\001\000\000"
    maxp = font["maxp"]
    maxp.tableVersion = 0x00010000
    maxp.maxZones, maxp.maxTwilightPoints, maxp.maxStorage, maxp.maxFunctionDefs = 1, 0, 0, 0
    maxp.maxInstructionDefs, maxp.maxStackElements, maxp.maxSizeOfInstructions = 0, 0, 0
    maxp.maxComponentElements = max((len(g.components) if g.isComposite() else 0) for g in glyphs.values())
    maxp.maxPoints = maxp.maxContours = maxp.maxCompositePoints = maxp.maxCompositeContours = maxp.maxComponentDepth = 0
    font["head"].glyphDataFormat = 0
    font["post"].formatType = 2.0
    font["post"].extraNames, font["post"].mapping = [], {}
    font["post"].glyphOrder = order


def _truetype(ref: FontRef) -> tuple[Path, int]:
    """File TrueType per ReportLab: quello originale, o per i CFF una copia convertita (una volta, poi dalla cache)."""
    if not ref.cff:
        return ref.path, ref.index
    st = ref.path.stat()
    key = hashlib.sha1(f"{ref.path}|{ref.index}|{st.st_mtime_ns}|{st.st_size}".encode()).hexdigest()[:20]
    target = FONT_CACHE / f"{key}.ttf"
    if not target.exists():
        font = SfntFont(ref.path, fontNumber=ref.index)  # intero: la conversione legge ogni glifo
        try:
            cff_to_truetype(font)
            FONT_CACHE.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(f".{key}.part")
            font.save(tmp)
            tmp.replace(target)
        finally:
            font.close()
    return target, 0


def _font(name: str) -> str:
    if name not in pdfmetrics.getRegisteredFontNames():
        ref = fonts().get(name)
        if not ref:
            raise RenderError(f"Font non disponibile: {name}")
        try:
            path, index = _truetype(ref)
            pdfmetrics.registerFont(TTFont(name, str(path), subfontIndex=index))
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


def counter_value(el: Element, index: int, page_no: int = 1, pages: int = 1) -> int:
    """Numero del record (o della pagina, con ambito «pagina») a partire dall'indice 0."""
    n = index // el.counter.repeat
    if el.counter.scope == "page":
        n = n * pages + page_no - 1
    return el.counter.start + n * el.counter.step


def compose(el: Element, row: list[str], col: dict[str, int], index: int, page_no: int = 1, pages: int = 1) -> str:
    """Sostituisce i segnaposto; se tutti i dati sono vuoti non stampa nemmeno il testo fisso."""
    values = []

    def value(m):
        name = m.group(1).strip()
        if name == COUNTER and (el.type == "counter" or name not in col):
            n = counter_value(el, index, page_no, pages)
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


def negative(el: Element, row: list[str], col: dict[str, int]) -> bool:
    """Il valore principale di un campo numerico è negativo (per il colore dei negativi)."""
    if el.type != "number" or not el.style.neg_color or el.source not in col:
        return False
    return re.sub(r"[\s€$']", "", row[col[el.source]]).startswith("-")


SMALL = 0.75  # maiuscoletto: le minuscole diventano maiuscole al 75%


def _cased(text: str, case: str) -> str:
    return text.upper() if case == "upper" else text.lower() if case == "lower" else text


def _runs(text: str, size: float, case: str) -> list[tuple[str, float]]:
    """Tratti di testo con la propria dimensione (il maiuscoletto alterna due dimensioni)."""
    if case != "smallcaps":
        return [(_cased(text, case), size)] if text else []
    runs: list[tuple[str, float]] = []
    for ch in text:
        part = (ch.upper(), size * SMALL) if ch.islower() else (ch, size)
        if runs and runs[-1][1] == part[1]:
            runs[-1] = (runs[-1][0] + part[0], part[1])
        else:
            runs.append(part)
    return runs


class TextLayout(NamedTuple):
    font: str
    size: float
    lines: list[tuple[str, bool]]  # (riga, ultima del paragrafo)
    fits: bool


def _measure(text: str, font: str, size: float, style: Style) -> float:
    track = style.tracking
    return sum(pdfmetrics.stringWidth(t, font, s) for t, s in _runs(text, size, style.case)) + track * len(text)


def _lines(text: str, font: str, size: float, style: Style, width: float, wrap: bool):
    out = []
    for para in text.splitlines() or [""]:
        if not wrap:
            out.append((para, True))
            continue
        line = ""
        for word in para.split():
            probe = f"{line} {word}".strip()
            if line and _measure(probe, font, size, style) > width:
                out.append((line, False))
                line = word
            else:
                line = probe
        out.append((line, True))
    return out


def layout_text(el: Element, text: str, w: float, h: float, font: str) -> TextLayout:
    """Righe e dimensione finale. Con «riduci» si scende fino alla dimensione minima; fits=False se non basta."""
    st = el.style
    font = _font(font)
    wrap = el.wrap or el.overflow == "wrap"
    size, floor = st.size, min(st.min_size, st.size)
    for _ in range(14):
        lines = _lines(text, font, size, st, w, wrap)
        widest = max(_measure(t, font, size, st) for t, _ in lines)
        tall = size * (1 + st.leading * (len(lines) - 1))
        if widest <= w + 0.01 and tall <= h + 0.2 * size:
            return TextLayout(font, size, lines, True)
        if el.overflow == "error" or size <= floor:
            break
        size = max(floor, size * min(1, w / max(widest, 0.01), h / max(tall, 0.01)) * 0.98)
    return TextLayout(font, size, lines, False)


def _draw_text(c, el: Element, text: str, w: float, h: float, ink=None):
    if not text:
        return
    st = el.style
    font = _font(face_for(st.font, st.bold, st.italic)[0])
    face = pdfmetrics.getFont(font).face
    shown = _cased(text, "upper" if st.case == "smallcaps" else st.case)
    missing = {ch for ch in shown if not ch.isspace() and ord(ch) not in face.charToGlyph}
    if missing:
        raise RenderError(f"Il font {font} non contiene: {''.join(sorted(missing))}")
    lay = layout_text(el, text, w, h, font)
    if not lay.fits and el.overflow == "error":
        raise RenderError(f"Testo fuori dal riquadro: {text[:40]!r}")
    size, lead = lay.size, lay.size * st.leading
    block = size * (1 + st.leading * (len(lay.lines) - 1))
    gap = {"top": 0, "middle": (h - block) / 2, "bottom": h - block}[st.valign]
    y = h - gap - size * 0.95
    ink = ink or _ink(st)
    c.setFillColor(ink)
    c.setStrokeColor(ink)
    track = st.tracking
    for line, last in lay.lines:
        width = _measure(line, font, size, st)
        spaces = line.count(" ")
        word = (w - width) / spaces if st.align == "justify" and not last and spaces else 0
        x = {"right": w - width, "center": (w - width) / 2}.get(st.align, 0)
        start = x
        for run, rs in _runs(line, size, st.case):
            c.setFont(font, rs)
            c.drawString(x, y, run, charSpace=track, wordSpace=word or None)
            x += pdfmetrics.stringWidth(run, font, rs) + track * len(run) + word * run.count(" ")
        if line and (st.underline or st.strike):
            c.setLineWidth(size * 0.06)
            for on, dy in ((st.underline, -size * 0.12), (st.strike, size * 0.28)):
                if on:
                    c.line(start, y + dy, x - track, y + dy)
        y -= lead


def _check_digit(body: str) -> str:
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body)))
    return str((10 - total % 10) % 10)


def _barcode_kw(el: Element, value: str, color) -> tuple[str, dict]:
    """Valida il valore per la simbologia e prepara gli argomenti per ReportLab."""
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
    kw = {"value": value, "barFillColor": color}
    if sym == "qr":
        kw.update(barLevel="M", barBorder=4)
        return sym, kw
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
    if el.module:
        kw["barWidth"] = el.module * MM  # modulo fisso: l'altezza si adatta, la larghezza no
    return sym, kw


def barcode_drawing(el: Element, value: str, w: float, h: float, color=None):
    """(disegno, scala, modulo effettivo in mm). Le zone di rispetto sono comprese nel riquadro."""
    sym, kw = _barcode_kw(el, value, color or CMYKColor(0, 0, 0, 1))
    try:
        if sym == "qr":
            if el.module:
                kw["barWidth"] = kw["barHeight"] = 1  # dimensione reale calcolata sotto
            d = createBarcodeDrawing("QR", **kw)
            count = d.contents[0].qr.getModuleCount() + 2 * 4
            if el.module:
                side = el.module * MM * count
                d = createBarcodeDrawing("QR", **{**kw, "barWidth": side, "barHeight": side})
            module = d.width / count
        else:
            # si adatta l'altezza delle barre, così testo e moduli non si deformano
            d = createBarcodeDrawing(BARCODES[sym], barHeight=100, **kw)
            bar = max(15, h * d.width / w - (d.height - 100))
            d = createBarcodeDrawing(BARCODES[sym], barHeight=bar, **kw)
            module = d.contents[0].barWidth
    except Exception as e:
        raise RenderError(f"{sym}: valore non codificabile {value!r}") from e
    k = min(w / d.width, h / d.height)
    if el.module:
        if k < 0.999:
            raise RenderError(f"{sym}: con modulo {el.module:g} mm il codice non entra nel riquadro")
        k = 1
    return d, k, module * k / MM


def _draw_barcode(c, el: Element, value: str, w: float, h: float, ink=None):
    if not value:
        return
    d, k, _ = barcode_drawing(el, value, w, h, ink or _ink(el.style))
    c.saveState()
    c.translate((w - d.width * k) / 2, (h - d.height * k) / 2)
    c.scale(k, k)
    renderPDF.draw(d, c, 0, 0)
    c.restoreState()


IMAGE_FORMATS = {"JPEG", "PNG", "TIFF"}
DPI_ERROR, DPI_WARN = 150, 300


class Images:
    """Immagini da ZIP, abbinate per nome file; nessun percorso del ZIP viene usato su disco."""

    def __init__(self, zip_path: Path | None, tmp: Path):
        self.zip = zipfile.ZipFile(zip_path) if zip_path else None
        self.index = {}
        if self.zip:
            self.index = {Path(i.filename).name.lower(): i for i in self.zip.infolist() if not i.is_dir()}
        self.tmp, self.cache = tmp, {}

    def get(self, name: str) -> tuple[str, int, int] | None:
        """(percorso, larghezza px, altezza px); None se l'immagine non c'è (l'oggetto resta vuoto)."""
        key = Path(name.strip().replace("\\", "/")).name.lower()
        if key not in self.cache:
            info = self.index.get(key)
            if not info:
                return None
            if info.file_size > 50_000_000:
                raise RenderError(f"Immagine troppo grande: {name!r}")
            path = self.tmp / f"img{len(self.cache)}{Path(key).suffix}"
            path.write_bytes(self.zip.read(info))
            try:
                with Image.open(path) as im:
                    fmt, size = im.format, im.size
                    im.verify()
            except Exception as e:
                raise RenderError(f"Immagine illeggibile: {name!r}") from e
            if fmt not in IMAGE_FORMATS:
                raise RenderError(f"Formato immagine non ammesso ({fmt}): {name!r}. Usa JPG, PNG o TIFF")
            self.cache[key] = (str(path), *size)
        return self.cache[key]


def image_dpi(px: tuple[int, int], drawn: tuple[float, float]) -> float:
    """Risoluzione effettiva: pixel diviso la dimensione stampata (pt)."""
    return min(px[0] / max(drawn[0], 0.01), px[1] / max(drawn[1], 0.01)) * 72


def image_place(el: Element, px: tuple[int, int], w: float, h: float) -> tuple[float, float, float, float]:
    """Posizione e dimensione dell'immagine nel riquadro: contieni, riempi (deforma) o ritaglia."""
    if el.fit == "fill":
        return 0, 0, w, h
    k = (max if el.fit == "cover" else min)(w / px[0], h / px[1])
    iw, ih = px[0] * k, px[1] * k
    x = {"left": 0, "right": w - iw}.get(el.style.align, (w - iw) / 2)
    y = {"top": h - ih, "bottom": 0}.get(el.style.valign, (h - ih) / 2)
    return x, y, iw, ih


def _draw_image(c, el: Element, img, w: float, h: float, name: str):
    path, *px = img
    x, y, iw, ih = image_place(el, px, w, h)
    dpi = image_dpi(px, (iw, ih))
    if dpi < DPI_ERROR:
        raise RenderError(f"Immagine a {dpi:.0f} dpi (minimo {DPI_ERROR}): {name!r}")
    c.saveState()
    p = c.beginPath()
    p.rect(0, 0, w, h)
    c.clipPath(p, stroke=0, fill=0)
    c.drawImage(path, x, y, iw, ih, mask="auto")
    c.restoreState()
    if el.border:
        c.setStrokeColor(_ink(el.style))
        c.setLineWidth(el.border)
        c.rect(el.border / 2, el.border / 2, w - el.border, h - el.border, stroke=1, fill=0)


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


BOXES = ("MediaBox", "CropBox", "TrimBox", "BleedBox", "ArtBox")


def _rotation(page) -> int:
    """/Rotate della pagina, anche ereditato dall'albero delle pagine."""
    node = page.obj
    for _ in range(64):
        if "/Rotate" in node:
            r = int(node.Rotate)
            if r % 90:
                raise RenderError("Rotazione della pagina non valida (serve un multiplo di 90°)")
            return r % 360
        if "/Parent" not in node:
            break
        node = node.Parent
    return 0


def visual_matrix(crop, rotate: int):
    """Da coordinate visive (origine in basso a sinistra della pagina come appare) a coordinate PDF."""
    x1, y1, x2, y2 = crop
    return {0: (1, 0, 0, 1, x1, y1), 90: (0, 1, -1, 0, x2, y1),
            180: (-1, 0, 0, -1, x2, y2), 270: (0, -1, 1, 0, x1, y2)}[rotate]


def visual_size(crop, rotate: int) -> tuple[float, float]:
    w, h = crop[2] - crop[0], crop[3] - crop[1]
    return (w, h) if rotate in (0, 180) else (h, w)


def to_visual(box, crop, rotate: int) -> list[float]:
    """Riquadro PDF → [x, y, w, h] in mm sulla pagina come appare, dall'angolo alto sinistro."""
    a, b, c, d, e, f = visual_matrix(crop, rotate)
    det = a * d - b * c
    _, vh = visual_size(crop, rotate)
    pts = []
    for x in (box[0], box[2]):
        for y in (box[1], box[3]):
            dx, dy = x - e, y - f
            u, v = (d * dx - c * dy) / det, (-b * dx + a * dy) / det
            pts.append((u, vh - v))
    us, vs = [q[0] for q in pts], [q[1] for q in pts]
    return [min(us) / MM, min(vs) / MM, (max(us) - min(us)) / MM, (max(vs) - min(vs)) / MM]


def check_pdf(path: Path) -> list[dict]:
    """Valida un PDF. Per pagina: formato e rifilo come appaiono (mm, dall'angolo alto sinistro),
    rotazione e tutte le box originali (pt), conservate come metadati del lavoro."""
    try:
        with Pdf.open(path) as pdf:
            out = []
            for p in pdf.pages:
                rotate = _rotation(p)
                boxes = {k: [round(float(v), 4) for v in getattr(p, k.lower())] for k in BOXES}
                crop = boxes["CropBox"]
                w, h = visual_size(crop, rotate)
                out.append({"w": w / MM, "h": h / MM, "rotate": rotate, "boxes": boxes,
                            "trim": to_visual(boxes["TrimBox"], crop, rotate),
                            "bleed": to_visual(boxes["BleedBox"], crop, rotate)})
    except RenderError:
        raise
    except Exception as e:
        raise RenderError("PDF illeggibile o protetto") from e
    if not out:
        raise RenderError("PDF senza pagine")
    return out


def box_changes(before: list[dict], after: list[dict]) -> list[str]:
    """Differenze tra le box salvate all'import e quelle del file riscritto (preflight)."""
    if len(before) != len(after):
        return [f"Numero di pagine cambiato: {len(before)} → {len(after)}"]
    out = []
    for n, (a, b) in enumerate(zip(before, after), 1):
        if a.get("rotate", 0) != b.get("rotate", 0):
            out.append(f"Pagina {n}: rotazione cambiata ({a.get('rotate', 0)}° → {b.get('rotate', 0)}°)")
        ta, tb = a.get("trim"), b.get("trim")
        if ta and tb and any(abs(x - y) > 0.05 for x, y in zip(ta[2:], tb[2:])):
            out.append(f"Pagina {n}: rifilo cambiato ({ta[2]:.1f}×{ta[3]:.1f} → {tb[2]:.1f}×{tb[3]:.1f} mm)")
    return out


ROTATE = {0: (1, 0, 0, 1, 0, 0)}


def _content_matrix(rotate: int, w: float, h: float):
    """Rotazione del contenuto (oraria) dentro il riquadro w×h; restituisce (matrice, w e h del contenuto)."""
    if rotate == 90:
        return (0, -1, 1, 0, 0, h), h, w
    if rotate == 180:
        return (-1, 0, 0, -1, w, h), w, h
    if rotate == 270:
        return (0, 1, -1, 0, w, 0), h, w
    return (1, 0, 0, 1, 0, 0), w, h


def missing_columns(spec: Spec, columns: list[str]) -> list[str]:
    col = set(columns)
    out = []
    for el in spec.elements:
        names = [el.source] if el.type == "image" else [n.strip() for n in TOKEN.findall(template_of(el))]
        out += [n for n in names if n not in col and (n != COUNTER or el.type == "image") and n not in out]
    return out


def draw_element(c, el: Element, row, col, index, page_no, pages, images: "Images"):
    """Disegna un elemento già posizionato (origine nell'angolo basso sinistro del riquadro)."""
    w, h = el.box.w * MM, el.box.h * MM
    if el.style.background:
        c.setFillColor(_ink(el.style, el.style.bg_cmyk))
        c.rect(0, 0, w, h, stroke=0, fill=1)
    c.transform(*(m := _content_matrix(el.rotate, w, h))[0])
    _, cw, ch = m
    if el.type == "image":
        value = row[col[el.source]].strip()
        img = images.get(value) if value else None
        if img:
            _draw_image(c, el, img, cw, ch, value)
    elif el.type == "barcode":
        _draw_barcode(c, el, compose(el, row, col, index, page_no, pages).strip(), cw, ch)
    else:
        ink = _ink(el.style, el.style.neg_cmyk) if negative(el, row, col) else None
        _draw_text(c, el, compose(el, row, col, index, page_no, pages), cw, ch, ink)


def render(template: Path, spec: Spec, columns: list[str], rows: list[list[str]], out_path: Path,
           images_zip: Path | None = None, first_index: int = 0, progress=lambda done: None):
    col = {c: i for i, c in enumerate(columns)}
    missing = missing_columns(spec, columns)
    if missing:
        raise RenderError(f"Colonna inesistente: {missing[0]!r}")
    with tempfile.TemporaryDirectory() as td, Pdf.open(template) as base, Pdf.new() as out:
        images = Images(images_zip, Path(td))
        n_pages = len(base.pages)
        if any(el.page > n_pages for el in spec.elements):
            raise RenderError("Elemento su una pagina inesistente")
        backgrounds, geometry = [], []
        for p in base.pages:
            boxes = {k: [float(v) for v in getattr(p, k.lower())] for k in BOXES}
            form = p.as_form_xobject()
            form.BBox = Array(boxes["MediaBox"])  # di default taglierebbe le abbondanze
            backgrounds.append(out.copy_foreign(base.make_indirect(form)))
            geometry.append((boxes, _rotation(p)))
        errors: list[str] = []
        keep = []  # i PDF sorgente devono restare aperti fino al salvataggio
        for start in range(0, len(rows), CHUNK):
            chunk = rows[start : start + CHUNK]
            buf = io.BytesIO()
            c = canvas.Canvas(buf, pageCompression=1, initialFontName=_font("DejaVuSans"))
            for offset, row in enumerate(chunk):
                index = first_index + start + offset
                for page_no, (boxes, rotate) in enumerate(geometry, 1):
                    c.setPageSize((boxes["MediaBox"][2], boxes["MediaBox"][3]))
                    _, vh = visual_size(boxes["CropBox"], rotate)
                    for el in (e for e in spec.elements if e.page == page_no):
                        c.saveState()
                        # coordinate visive: la pagina come appare, anche se il PDF la ruota
                        c.transform(*visual_matrix(boxes["CropBox"], rotate))
                        c.translate(el.box.x * MM, vh - el.box.y * MM - el.box.h * MM)
                        try:
                            draw_element(c, el, row, col, index, page_no, n_pages, images)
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
                boxes, rotate = geometry[i % n_pages]
                ov = out.copy_foreign(overlay.make_indirect(ov_page.as_form_xobject()))
                page = out.add_blank_page()
                for k, v in boxes.items():
                    page.obj[Name("/" + k)] = Array(v)
                if rotate:
                    page.obj.Rotate = rotate  # la rotazione originale resta nel PDF finale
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


class Findings:
    """Messaggi del preflight raggruppati: ogni messaggio una volta, con i record in cui compare."""

    def __init__(self):
        self.items: dict[str, list[int]] = {}

    def add(self, msg: str, record: int | None = None):
        recs = self.items.setdefault(msg, [])
        if record is not None and len(recs) < 1000:
            recs.append(record)

    def out(self) -> list[str]:
        res = []
        for msg, recs in self.items.items():
            if recs:
                shown = ", ".join(map(str, recs[:5])) + (" …" if len(recs) > 5 else "")
                msg += f" (record {shown}; {len(recs)} {'caso' if len(recs) == 1 else 'casi'})"
            res.append(msg)
        return res


def preflight(pages: list[dict], spec: Spec, columns: list[str], rows: list[list[str]],
              images_zip: Path | None = None) -> dict:
    """Controlli prima dell'export, senza generare il PDF. pages: metadati di check_pdf.
    errors bloccano l'export; warnings si possono accettare; info riassume il lavoro."""
    err, warn = Findings(), Findings()
    col = {c: i for i, c in enumerate(columns)}
    for name in missing_columns(spec, columns):
        err.add(f"Colonna inesistente nella sorgente dati: {name!r}")
    if not rows:
        err.add("Nessun record nei dati")
    usable = []
    for n, el in enumerate(spec.elements, 1):
        label = f"Oggetto {n} ({el.source or el.type}, pag. {el.page})"
        if el.page > len(pages):
            err.add(f"{label}: pagina inesistente")
            continue
        pg, b = pages[el.page - 1], el.box
        if b.x < -0.01 or b.y < -0.01 or b.x + b.w > pg["w"] + 0.01 or b.y + b.h > pg["h"] + 0.01:
            err.add(f"{label}: fuori dalla pagina")
        else:
            tx, ty, tw, th = pg["trim"]
            if b.x < tx - 0.01 or b.y < ty - 0.01 or b.x + b.w > tx + tw + 0.01 or b.y + b.h > ty + th + 0.01:
                err.add(f"{label}: invade l'abbondanza, oltre il rifilo")
        if el.style.color_mode == "rgb" and el.type != "image":
            warn.add(f"{label}: colore RGB, in stampa va usato CMYK")
        if el.type == "counter" and el.counter.end is not None and rows and el.counter.scope == "record":
            last = counter_value(el, len(rows) - 1)
            if (last - el.counter.end) * el.counter.step > 0:
                warn.add(f"{label}: l'ultimo numero ({last}) supera il valore finale {el.counter.end}")
        if el.type in ("text", "number", "counter"):
            if el.style.font not in fonts():
                err.add(f"{label}: font non disponibile {el.style.font!r}")
                continue
            face, exact = face_for(el.style.font, el.style.bold, el.style.italic)
            if not exact:
                warn.add(f"{label}: stile non disponibile per {el.style.font}, uso {face}")
            if _index(_dirs_signature())[2].get(face, FaceInfo("", False, False, "")).source == "accepted":
                warn.add(f"{label}: il font {face} ha una licenza che vieta l'incorporamento (accettata dall'utente)")
            try:
                _font(face)
            except RenderError as e:
                err.add(f"{label}: {e}")
                continue
        usable.append((label, el))
    if any(m.startswith("Colonna inesistente") for m in err.items):
        usable = []
    module_checked: set[int] = set()
    with tempfile.TemporaryDirectory() as td:
        images = Images(images_zip, Path(td))
        try:
            for index, row in enumerate(rows):
                rec = index + 1
                for label, el in usable:
                    w, h = el.box.w * MM, el.box.h * MM
                    if el.rotate in (90, 270):
                        w, h = h, w
                    try:
                        if el.type == "image":
                            value = row[col[el.source]].strip()
                            if not value:
                                continue
                            if not images_zip:
                                warn.add(f"{label}: immagini non caricate, oggetto vuoto", rec)
                                continue
                            img = images.get(value)
                            if img is None:
                                warn.add(f"{label}: immagine mancante, oggetto vuoto: {value!r}", rec)
                                continue
                            _, _, iw, ih = image_place(el, img[1:], w, h)
                            dpi = image_dpi(img[1:], (iw, ih))
                            if dpi < DPI_ERROR:
                                err.add(f"{label}: immagine sotto {DPI_ERROR} dpi ({dpi:.0f} dpi): {value!r}", rec)
                            elif dpi < DPI_WARN:
                                warn.add(f"{label}: immagine sotto {DPI_WARN} dpi ({dpi:.0f} dpi): {value!r}", rec)
                            continue
                        text = compose(el, row, col, index, el.page, len(pages))
                        if el.type == "barcode":
                            if not text.strip():
                                continue
                            if index >= 20:  # il disegno costa: oltre i primi record si valida solo il valore
                                _barcode_kw(el, text.strip(), None)
                                continue
                            d, k, module = barcode_drawing(el, text.strip(), w, h)
                            if id(el) not in module_checked and el.min_module and module < el.min_module - 1e-6:
                                module_checked.add(id(el))
                                warn.add(f"{label}: modulo di {module:.2f} mm, sotto il minimo di {el.min_module:g} mm", rec)
                            continue
                        if not text:
                            continue
                        font = face_for(el.style.font, el.style.bold, el.style.italic)[0]
                        glyphs = pdfmetrics.getFont(font).face.charToGlyph
                        shown = _cased(text, "upper" if el.style.case == "smallcaps" else el.style.case)
                        miss = sorted({ch for ch in shown if not ch.isspace() and ord(ch) not in glyphs})
                        if miss:
                            err.add(f"{label}: il font {font} non contiene {''.join(miss)}", rec)
                            continue
                        lay = layout_text(el, text, w, h, font)
                        if not lay.fits:
                            if el.overflow == "error":
                                err.add(f"{label}: testo fuori dal riquadro", rec)
                            else:
                                warn.add(f"{label}: testo non adattabile anche a {lay.size:.1f} pt", rec)
                    except RenderError as e:
                        err.add(f"{label}: {e}", rec)
                if len(err.items) > 50:
                    break
        finally:
            if images.zip:
                images.zip.close()
    return {"errors": err.out(), "warnings": warn.out(),
            "info": {"records": len(rows), "pages_per_record": len(pages),
                     "pages": len(rows) * len(pages), "objects": len(spec.elements)}}
