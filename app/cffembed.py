"""Font OpenType CFF: incorporamento dei contorni originali.

ReportLab incorpora solo TrueType. Per un font CFF si usa quindi un «proxy» TrueType senza contorni (stesse metriche e
stessa cmap): serve solo a impaginare e a numerare i caratteri. Quando il PDF di ReportLab è pronto, `upgrade_fonts`
sostituisce ogni sottoinsieme TrueType con un sottoinsieme del CFF originale (FontFile3 /Type1C).
"""
import io
import re
from pathlib import Path
from typing import Mapping

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.ttLib import newTable
from fontTools.ttLib.scaleUpem import scale_upem
from pikepdf import Array, Dictionary, Name, Pdf

PROXY_TABLES = {"head", "hhea", "maxp", "OS/2", "hmtx", "cmap", "loca", "glyf", "name", "post"}


def to_truetype(font: TTFont, outlines: bool) -> None:
    """Trasforma in place un font CFF in TrueType. outlines=False: glifi vuoti (proxy per l'impaginazione);
    True: contorni quadratici dai cubici del CFF, errore massimo 1/1000 em (ripiego per i CFF non incorporabili)."""
    from fontTools.pens.cu2quPen import Cu2QuPen
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    order, gs = font.getGlyphOrder(), font.getGlyphSet()
    upem = font["head"].unitsPerEm
    glyphs = {}
    for name in order:
        pen = TTGlyphPen(gs)
        if outlines:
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


def prepare(src: Path, index: int, dst_otf: Path, dst_proxy: Path) -> bool:
    """Prepara un CFF a nomi di glifo (non CID) a 1000 unità per em, come vuole il PDF: scrive l'OpenType pronto da
    sottoinsiemare e il proxy TrueType vuoto. False se il font non è incorporabile così (CID-keyed, errori)."""
    font = TTFont(src, fontNumber=index)
    try:
        if "ROS" in font["CFF "].cff.topDictIndex[0].rawDict:  # CID-keyed: codici e glifi non per nome
            return False
        if font["head"].unitsPerEm != 1000:
            scale_upem(font, 1000)
        font.save(dst_otf.with_name(f".{dst_otf.name}.part"))
        to_truetype(font, outlines=False)
        for tag in set(font.keys()) - PROXY_TABLES - {"GlyphOrder"}:  # il proxy serve solo a metriche e cmap
            del font[tag]
        font.save(dst_proxy.with_name(f".{dst_proxy.name}.part"))
    except Exception:
        for p in (dst_otf, dst_proxy):
            p.with_name(f".{p.name}.part").unlink(missing_ok=True)
        return False
    finally:
        font.close()
    dst_otf.with_name(f".{dst_otf.name}.part").replace(dst_otf)
    dst_proxy.with_name(f".{dst_proxy.name}.part").replace(dst_proxy)
    return True


# ---- sostituzione nel PDF -----------------------------------------------------
_BFCHAR = re.compile(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>")
_BFRANGE = re.compile(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>")
_PREFIX = re.compile(r"^[A-Z]{6}\+(.+)$")
_loaded: dict[Path, bytes] = {}


def _codes(to_unicode) -> dict[int, int]:
    """Codice del sottoinsieme -> carattere Unicode, dalla ToUnicode che ReportLab scrive per ogni font."""
    text = to_unicode.read_bytes().decode("latin-1")
    out: dict[int, int] = {}
    for block in re.findall(r"beginbfchar(.*?)endbfchar", text, re.S):
        for code, uni in _BFCHAR.findall(block):
            out[int(code, 16)] = ord(bytes.fromhex(uni).decode("utf-16-be")[0])
    for block in re.findall(r"beginbfrange(.*?)endbfrange", text, re.S):
        for lo, hi, uni in _BFRANGE.findall(block):
            start = ord(bytes.fromhex(uni).decode("utf-16-be")[0])
            out.update({c: start + c - int(lo, 16) for c in range(int(lo, 16), int(hi, 16) + 1)})
    return {c: u for c, u in out.items() if u}


def _subset_cff(path: Path, glyphs: list[str], name: str) -> bytes:
    raw = _loaded.get(path)
    if raw is None:
        raw = _loaded[path] = path.read_bytes()
    font = TTFont(io.BytesIO(raw))
    opts = subset.Options()
    opts.layout_features, opts.name_IDs, opts.notdef_outline, opts.glyph_names = [], [], True, True
    sub = subset.Subsetter(opts)
    sub.populate(glyphs=glyphs)
    sub.subset(font)
    font["CFF "].cff.fontNames = [name]
    return font.getTableData("CFF ")


def upgrade_fonts(pdf: Pdf, native: Mapping[str, Path]) -> None:
    """Sostituisce, nelle pagine di `pdf`, i sottoinsiemi TrueType dei font CFF in `native` (nome -> OpenType preparato)
    con un sottoinsieme CFF dello stesso font. Un font che non si riesce a sostituire resta com'è (proxy vuoto escluso:
    `native` contiene solo font il cui proxy è vuoto, quindi un errore qui è un errore di rendering)."""
    if not native:
        return
    seen: set[tuple[int, int]] = set()
    for page in pdf.pages:
        fonts = page.obj.get("/Resources", {}).get("/Font", {})
        for font in fonts.values():
            m = _PREFIX.match(str(font.get("/BaseFont", "/"))[1:])
            if not m or m.group(1) not in native or font.get("/Subtype") != "/TrueType":
                continue
            if font.is_indirect:
                if font.objgen in seen:
                    continue
                seen.add(font.objgen)
            _upgrade(pdf, font, native[m.group(1)], str(font.BaseFont)[1:])


def _upgrade(pdf: Pdf, font, otf: Path, base: str) -> None:
    codes = _codes(font.ToUnicode)
    cmap = TTFont(io.BytesIO(_loaded.get(otf) or otf.read_bytes())).getBestCmap()
    names = {c: cmap[u] for c, u in codes.items() if u in cmap}
    data = _subset_cff(otf, sorted(set(names.values())), base)
    desc = font.FontDescriptor
    file = pdf.make_stream(data)
    file.Subtype = Name.Type1C
    desc.FontFile3 = file
    del desc["/FontFile2"]
    desc.Flags = 32  # non simbolico: i codici sono definiti da /Encoding
    font.Subtype = Name.Type1
    diff = Array()
    for code in sorted(names):
        diff.append(code)
        diff.append(Name("/" + names[code]))
    font.Encoding = Dictionary(Type=Name.Encoding, Differences=diff)
