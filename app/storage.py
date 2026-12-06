import json
import os
import uuid
from pathlib import Path

from . import db

ROOT = Path(os.environ.get("DATA_DIR", "/data"))


def new_path(tenant, suffix: str) -> Path:
    d = ROOT / str(tenant)
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{uuid.uuid4().hex}{suffix}"


def register(role, tenant, kind, path: Path, name: str, meta: dict) -> str:
    """Inserisce l'asset; se la quota rifiuta, il file viene rimosso."""
    try:
        with db.tx(role, tenant) as q:
            return str(q(
                "INSERT INTO assets(tenant_id,kind,name,meta,path,bytes) VALUES (%s,%s,%s,%s::jsonb,%s,%s) RETURNING id",
                (tenant, kind, name[:200], json.dumps(meta), str(path), path.stat().st_size),
            )[0]["id"])
    except Exception:
        path.unlink(missing_ok=True)
        raise
