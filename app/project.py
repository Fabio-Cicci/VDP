"""File di lavoro .vdp: un ZIP con project.json e tutti i file usati, per riaprire e modificare un lavoro.

Nel JSON i riferimenti ai file sono {"$asset": id}. Al salvataggio diventano {"$file": "files/…"};
all'apertura i file vengono reimportati (stessi controlli del caricamento) e i riferimenti tornano
{"$asset": nuovo_id, ...} con nome e metadati, pronti per l'interfaccia.
"""
import json
import shutil
import zipfile
from pathlib import Path, PurePosixPath

from . import db, storage

FORMAT, VERSION = "vdp", 1
MANIFEST = "project.json"
MAX_FILES = 200
MAX_BYTES = 4 << 30  # 4 GB non compressi: oltre, file sospetto o non nostro
STORED = {".pdf", ".zip", ".xlsx"}  # già compressi: niente doppia compressione


class ProjectError(ValueError):
    pass


def open_file(tenant: str, src: Path) -> dict:
    """Apre un .vdp: reimporta i file (stessi controlli del caricamento) e restituisce il progetto."""
    from .main import inspect

    def ingest(kind, path, name):
        try:
            meta = inspect(kind, path, name)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return storage.register("WORKER", tenant, kind, path, name, meta), meta

    return unpack(tenant, src, ingest)


def _walk(node, fn):
    """Applica fn a ogni riferimento a file ({"$asset"} o {"$file"}), ricostruendo la struttura."""
    if isinstance(node, dict):
        if "$asset" in node or "$file" in node:
            return fn(node)
        return {k: _walk(v, fn) for k, v in node.items()}
    if isinstance(node, list):
        return [_walk(v, fn) for v in node]
    return node


def pack(tenant: str, manifest: dict, dest: Path) -> None:
    """Scrive il file di lavoro in dest (prima in un file temporaneo: un errore non rovina il precedente)."""
    files: dict[str, dict] = {}

    def to_file(ref):
        aid = str(ref["$asset"])
        if aid not in files:
            with db.tx("WORKER", tenant) as q:
                r = q("SELECT kind, name, path FROM assets WHERE id=%s AND tenant_id=%s AND path<>''", (aid, tenant))
            if not r:
                raise ProjectError("Un file del lavoro non è più disponibile: ricaricalo e salva di nuovo")
            name = Path(r[0]["name"]).name or "file"
            files[aid] = {"$file": f"files/{len(files) + 1}-{name}", "name": r[0]["name"], "kind": r[0]["kind"],
                          "path": r[0]["path"]}
        f = files[aid]
        return {"$file": f["$file"], "name": f["name"], "kind": f["kind"]}

    body = _walk(manifest, to_file) | {"format": FORMAT, "version": VERSION}
    tmp = dest.with_name(f".{dest.name}.part")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(MANIFEST, json.dumps(body, ensure_ascii=False, indent=1))
            for f in files.values():
                kind = zipfile.ZIP_STORED if Path(f["name"]).suffix.lower() in STORED else zipfile.ZIP_DEFLATED
                z.write(f["path"], f["$file"], compress_type=kind)
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)


def unpack(tenant: str, src: Path, ingest) -> dict:
    """Legge il file di lavoro e reimporta i file. ingest(kind, path, name) -> (id, meta) li controlla e registra."""
    try:
        z = zipfile.ZipFile(src)
    except (OSError, zipfile.BadZipFile) as e:
        raise ProjectError("Non è un file di lavoro di VDP") from e
    with z:
        infos = {i.filename: i for i in z.infolist()}
        if len(infos) > MAX_FILES + 1 or sum(i.file_size for i in infos.values()) > MAX_BYTES:
            raise ProjectError("File di lavoro troppo grande")
        try:
            body = json.loads(z.read(MANIFEST))
        except (KeyError, ValueError) as e:
            raise ProjectError("Non è un file di lavoro di VDP") from e
        if not isinstance(body, dict) or body.get("format") != FORMAT:
            raise ProjectError("Non è un file di lavoro di VDP")
        if int(body.get("version", 0)) > VERSION:
            raise ProjectError("Lavoro salvato con una versione più recente di VDP: aggiorna l'app")
        imported: dict[str, dict] = {}

        def to_asset(ref):
            arc = str(ref.get("$file", ""))
            if arc not in imported:
                parts = PurePosixPath(arc).parts
                if len(parts) != 2 or parts[0] != "files" or arc not in infos:  # niente percorsi fuori da files/
                    raise ProjectError("File di lavoro danneggiato")
                name = Path(str(ref.get("name") or parts[1])).name
                # i PDF generati tornano come PDF normali: si impongono, si rigenerano
                kind = {"output": "pdf"}.get(ref.get("kind"), ref.get("kind"))
                if kind not in ("pdf", "data", "images"):
                    raise ProjectError("File di lavoro danneggiato")
                suffix = Path(name).suffix.lower() if kind == "data" else {"pdf": ".pdf", "images": ".zip"}[kind]
                path = storage.new_path(tenant, suffix)
                with z.open(arc) as fin, path.open("wb") as fout:
                    shutil.copyfileobj(fin, fout, 1 << 20)
                aid, meta = ingest(kind, path, name)
                imported[arc] = {"$asset": aid, "id": aid, "name": name, "kind": kind, "meta": meta}
            return imported[arc]

        return _walk(body, to_asset)
