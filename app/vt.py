"""PDF/VT-1 «compatibile»: base PDF/X-4 (Output Intent con profilo ICC, TrimBox, metadati XMP) più la gerarchia
di parti del documento (DPart) con una parte per record.

La struttura segue la documentazione pubblica (DPartRoot, DPart, DPM, XMP pdfvtid). Non è validata con un preflight
commerciale: l'interfaccia la presenta come «compatibile, da verificare con il tuo preflight»."""
import datetime as dt
import io
import re
import uuid
from pathlib import Path
from xml.sax.saxutils import escape

from pikepdf import Array, Dictionary, Name, Pdf, String
from PIL import ImageCms

from . import storage
from .engine import RenderError

SPACES = {"RGB ": ("/DeviceRGB", 3), "CMYK": ("/DeviceCMYK", 4), "GRAY": ("/DeviceGray", 1)}
MAX_ICC = 5 << 20
MAX_COLUMNS = 20


def key_name(col: str, used: set) -> str:
    """Nome di colonna utilizzabile come chiave PDF, unico."""
    k = re.sub(r"[^A-Za-z0-9_]", "_", col)[:40] or "col"
    while k in used:
        k += "_"
    used.add(k)
    return k


# ---- profili colore --------------------------------------------------------------------------

def builtin_srgb() -> bytes:
    """sRGB generato in locale (nessuna licenza di terzi). Dichiarato versione 4.2, quella ammessa da PDF/X-4."""
    raw = bytearray(ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes())
    raw[8:12] = bytes([4, 0x20, 0, 0])
    return bytes(raw)


def icc_info(raw: bytes) -> dict:
    """Controlla che sia un profilo ICC utilizzabile come Output Intent e ne legge nome e spazio colore."""
    if len(raw) > MAX_ICC or len(raw) < 128:
        raise RenderError("Profilo ICC non valido o troppo grande")
    try:
        prof = ImageCms.getOpenProfile(io.BytesIO(raw))
        space = prof.profile.xcolor_space
        name = (ImageCms.getProfileDescription(prof) or "").strip()
        version = float(prof.profile.version)
    except Exception as e:
        raise RenderError("Il file non è un profilo ICC leggibile") from e
    if space not in SPACES:
        raise RenderError(f"Spazio colore non supportato: {space.strip()}")
    if version >= 5:
        raise RenderError("Profilo ICC di versione non supportata (serve 2.x o 4.x)")
    if prof.profile.device_class not in ("prtr", "mntr", "scnr", "spac"):
        raise RenderError("Il profilo non è di un dispositivo (stampa, monitor, scanner o spazio colore)")
    return {"name": name or "Profilo ICC", "space": space.strip(), "n": SPACES[space][1]}


def source_intent(path: Path):
    """Output Intent del PDF di partenza: (profilo, identificatore, descrizione) oppure None."""
    try:
        with Pdf.open(path) as pdf:
            for oi in pdf.Root.get("/OutputIntents", []):
                prof = oi.get("/DestOutputProfile")
                if prof is not None:
                    raw = bytes(prof.read_bytes())
                    info = icc_info(raw)
                    return raw, str(oi.get("/OutputConditionIdentifier", info["name"])), str(oi.get("/OutputCondition", info["name"]))
    except Exception:
        return None
    return None


def _icc_dir(tenant) -> Path:
    d = storage.ROOT / str(tenant) / "icc"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _clean_id(key) -> str:
    key = str(key)
    if not re.fullmatch(r"[0-9a-f]{32}", key):
        raise RenderError("Profilo non valido")
    return key


def list_profiles(tenant) -> list[dict]:
    out = []
    for f in sorted(_icc_dir(tenant).glob("*.icc")):
        try:
            out.append({"id": f.stem, **icc_info(f.read_bytes())})
        except RenderError:
            continue
    return out


def add_profile(tenant, raw: bytes, filename: str) -> dict:
    info = icc_info(raw)
    if len(list_profiles(tenant)) >= 20:
        raise RenderError("Troppi profili (max 20): eliminane qualcuno")
    key = uuid.uuid4().hex
    (_icc_dir(tenant) / f"{key}.icc").write_bytes(raw)
    return {"id": key, **info}


def delete_profile(tenant, key) -> None:
    (_icc_dir(tenant) / f"{_clean_id(key)}.icc").unlink(missing_ok=True)


def load_profile(tenant, key) -> tuple[bytes, str, str]:
    """(profilo, identificatore, descrizione) per la scelta «srgb» o l'id di un profilo caricato."""
    if key == "srgb":
        return builtin_srgb(), "sRGB IEC61966-2.1", "sRGB IEC61966-2.1"
    f = _icc_dir(tenant) / f"{_clean_id(key)}.icc"
    if not f.exists():
        raise RenderError("Profilo non trovato")
    raw = f.read_bytes()
    name = icc_info(raw)["name"]
    return raw, name, name


# ---- avvisi sul contenuto -------------------------------------------------------------------------

def content_warnings(path: Path, intent_n: int, sample: int = 20) -> list[str]:
    """Problemi che PDF/X-4 non ammette: font non incorporati e colori RGB con un profilo CMYK."""
    from pikepdf import parse_content_stream

    from . import engine

    out = []
    try:
        for f in engine.check_fonts(path):
            if not f["embedded"]:
                out.append(f"Font non incorporato: {f['name']} (PDF/X-4 richiede font incorporati)")
    except Exception:
        pass
    try:
        with Pdf.open(path) as pdf:
            rgb = False
            for page in list(pdf.pages)[:sample]:
                for x in (page.get("/Resources", {}).get("/XObject", {}) or {}).values():
                    if x.get("/Subtype") == "/Image" and x.get("/ColorSpace") == "/DeviceRGB":
                        rgb = True
                if not rgb:
                    rgb = any(str(op) in ("rg", "RG") for _, op in parse_content_stream(page))
                if rgb:
                    break
    except Exception:
        rgb = False
    if rgb and intent_n != 3:
        out.append("Il PDF contiene colori RGB: con un profilo CMYK, PDF/X-4 richiede di convertirli")
    return out


# ---- costruzione del PDF/VT ----------------------------------------------------------------------------------

def _date(now: dt.datetime) -> str:
    return now.strftime("D:%Y%m%d%H%M%S+00'00'")


def _xmp(title: str, now: dt.datetime) -> bytes:
    iso = now.strftime("%Y-%m-%dT%H:%M:%S+00:00")
    t = escape(title)
    return f"""<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about=""
    xmlns:dc="http://purl.org/dc/elements/1.1/"
    xmlns:xmp="http://ns.adobe.com/xap/1.0/"
    xmlns:pdf="http://ns.adobe.com/pdf/1.3/"
    xmlns:pdfxid="http://www.npes.org/pdfx/ns/id/"
    xmlns:pdfvtid="http://www.npes.org/pdfvt/ns/id/">
   <dc:format>application/pdf</dc:format>
   <dc:title><rdf:Alt><rdf:li xml:lang="x-default">{t}</rdf:li></rdf:Alt></dc:title>
   <xmp:CreatorTool>VDP</xmp:CreatorTool>
   <xmp:CreateDate>{iso}</xmp:CreateDate>
   <xmp:ModifyDate>{iso}</xmp:ModifyDate>
   <xmp:MetadataDate>{iso}</xmp:MetadataDate>
   <pdf:Producer>VDP</pdf:Producer>
   <pdf:Trapped>False</pdf:Trapped>
   <pdfxid:GTS_PDFXVersion>PDF/X-4</pdfxid:GTS_PDFXVersion>
   <pdfvtid:GTS_PDFVTVersion>PDF/VT-1</pdfvtid:GTS_PDFVTVersion>
   <pdfvtid:GTS_PDFVTModDate>{iso}</pdfvtid:GTS_PDFVTModDate>
  </rdf:Description>
 </rdf:RDF>
</x:xmpmeta>
<?xpacket end="w"?>""".encode()


def _text(v) -> String:
    return String(str(v)[:200])


def build(src: Path, dst: Path, leaves: list[dict], icc: bytes, condition: str, condition_id: str, title: str):
    """leaves: [{"start": pagina 0-based, "end": pagina 0-based, "dpm": {chiave: valore}}], in ordine e senza buchi."""
    info = icc_info(icc)
    n = info["n"]
    alternate = {1: "/DeviceGray", 3: "/DeviceRGB", 4: "/DeviceCMYK"}[n]
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    with Pdf.open(src) as pdf:
        pages = list(pdf.pages)
        if any(l["start"] < 0 or l["end"] >= len(pages) or l["end"] < l["start"] for l in leaves):
            raise RenderError("Mappa dei record non valida")
        if not leaves or leaves[-1]["end"] + 1 != len(pages):
            raise RenderError("Le pagine del PDF non corrispondono ai record: genera di nuovo il PDF")
        for p in pages:  # PDF/X-4: TrimBox o ArtBox obbligatori
            if "/TrimBox" not in p.obj:
                p.obj.TrimBox = Array([float(v) for v in p.cropbox])
        profile = pdf.make_stream(icc)
        profile.N, profile.Alternate = n, Name(alternate)
        pdf.Root.OutputIntents = Array([pdf.make_indirect(Dictionary(
            Type=Name.OutputIntent, S=Name("/GTS_PDFX"), OutputConditionIdentifier=_text(condition_id),
            OutputCondition=_text(condition), RegistryName=String("http://www.color.org"), Info=_text(condition),
            DestOutputProfile=profile))])
        # gerarchia di parti: radice -> una parte per record (o per foglio)
        root_node = pdf.make_indirect(Dictionary(Type=Name.DPart))
        part_root = pdf.make_indirect(Dictionary(Type=Name.DPartRoot, DPartRootNode=root_node, RecordLevel=1))
        root_node.Parent = part_root
        nodes = []
        for leaf in leaves:
            node = pdf.make_indirect(Dictionary(
                Type=Name.DPart, Parent=root_node, Start=pages[leaf["start"]].obj, End=pages[leaf["end"]].obj,
                DPM=Dictionary(VDPStudio=Dictionary({f"/{k}": (v if isinstance(v, int) else _text(v))
                                                     for k, v in leaf["dpm"].items()}))))
            nodes.append(node)
            for i in range(leaf["start"], leaf["end"] + 1):
                pages[i].obj.DPart = node
        root_node.DParts = Array([Array(nodes)])
        pdf.Root.DPartRoot = part_root
        # Info e XMP: stessa data in ModDate, GTS_PDFVTModDate e xmp:ModifyDate
        d = _date(now)
        pdf.docinfo = pdf.make_indirect(Dictionary(
            Title=_text(title), Producer=String("VDP"), CreationDate=String(d), ModDate=String(d),
            Trapped=Name("/False"), GTS_PDFXVersion=String("PDF/X-4"), GTS_PDFVTVersion=String("PDF/VT-1"),
            GTS_PDFVTModDate=String(d)))
        meta = pdf.make_stream(_xmp(title, now))
        meta.Type, meta.Subtype = Name.Metadata, Name.XML
        pdf.Root.Metadata = meta
        pdf.save(dst, min_version="1.6", linearize=False)
