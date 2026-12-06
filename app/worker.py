"""Un solo worker, un lavoro alla volta: adatto a 1 CPU / 2 GB."""
import logging
import time
from pathlib import Path

from . import data, db, engine, storage

log = logging.getLogger("worker")


def claim():
    with db.tx("WORKER") as q:
        r = q("UPDATE jobs SET status='running' WHERE id=(SELECT id FROM jobs WHERE status='queued' "
              "ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING *")
    return r[0] if r else None


def asset(job, aid):
    with db.tx("WORKER") as q:
        r = q("SELECT * FROM assets WHERE id=%s AND tenant_id=%s", (str(aid), str(job["tenant_id"])))
    if not r or not r[0]["path"]:
        raise engine.RenderError("File di origine scaduto")
    return r[0]


def set_job(job, sql, params):
    with db.tx("WORKER") as q:
        q(f"UPDATE jobs SET {sql} WHERE id=%s", (*params, str(job["id"])))


def run(job):
    tenant = str(job["tenant_id"])
    out = storage.new_path(tenant, ".pdf")
    try:
        src = asset(job, job["input_id"])
        p = job["params"]
        table = asset(job, job["data_id"])
        cols, rows = data.read_table(Path(table["path"]).read_bytes(), table["name"])
        zipped = asset(job, p["images_id"]) if p.get("images_id") else None
        per_record = job["pages"] // len(rows)
        engine.render(Path(src["path"]), engine.Spec.model_validate(p["spec"]), cols, rows, out,
                      Path(zipped["path"]) if zipped else None,
                      progress=lambda n: set_job(job, "done=%s", (n * per_record,)))
        name = f"vdp_{Path(src['name']).stem}.pdf"
        pages = engine.check_pdf(out)  # valida l'output prima di consegnarlo
        oid = storage.register("WORKER", tenant, "output", out, name, {"pages": pages[:1], "count": len(pages)})
        set_job(job, "status='done', done=pages, output_id=%s", (oid,))
    except Exception as e:
        out.unlink(missing_ok=True)
        log.exception("job %s", job["id"])
        msg = str(e) if isinstance(e, ValueError) else (
            "Spazio del piano esaurito" if "storage_limit" in str(e) else "Errore interno")
        set_job(job, "status='failed', error=%s", (msg[:4000],))


def purge():
    """Cancella i file scaduti; la riga resta per storico e vincoli."""
    with db.tx("WORKER") as q:
        old = q("SELECT a.id, a.path FROM assets a WHERE a.expires_at<now() AND a.path<>'' "
                "AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.status IN ('queued','running') "
                "AND a.id IN (j.input_id, j.data_id)) "
                "AND NOT EXISTS (SELECT 1 FROM templates t WHERE t.pdf_id=a.id AND left(t.name,4)<>'job ') "
                "LIMIT 500")
        for a in old:
            Path(a["path"]).unlink(missing_ok=True)
            q("UPDATE assets SET path='', bytes=0 WHERE id=%s", (str(a["id"]),))


def main():
    logging.basicConfig(level=logging.INFO)
    ready, last_purge = False, 0.0
    while True:
        try:
            if not ready:  # dopo un riavvio i lavori interrotti tornano in coda
                with db.tx("WORKER") as q:
                    q("UPDATE jobs SET status='queued', done=0 WHERE status='running'")
                ready = True
            if time.time() - last_purge > 3600:
                purge()
                last_purge = time.time()
            job = claim()
            if job:
                run(job)
                continue
        except Exception:
            log.exception("worker")
        time.sleep(2)


if __name__ == "__main__":
    main()
