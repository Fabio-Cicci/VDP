"""Un solo worker, un lavoro alla volta: adatto a 1 CPU / 2 GB."""
import logging
import re
import time
from pathlib import Path

from . import data, db, engine, storage
from .impose import Impose, impose
from .impose import notes as impose_notes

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


LAYOUTS = {"none": "Standard", "cut_stack": "Cut and stack", "nup": "N-up", "saddle": "Punto metallico"}


def part_name(pattern: str, job_name: str, n: int, first: int, last: int) -> str:
    """Nome del file di una parte: {lavoro}, {numero}, {da}, {a}; caratteri non validi sostituiti."""
    name = (pattern or "{lavoro}_{numero}").replace("{lavoro}", job_name).replace("{numero}", f"{n:03d}") \
        .replace("{da}", str(first)).replace("{a}", str(last))
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", name).strip(" .") or f"vdp_{n:03d}"
    return name[:150] + ".pdf"


def report(job_name, status, records, per_record, layout, parts, notes, accepted) -> str:
    lines = ["VDP - Report di esportazione", "",
             f"Data: {time.strftime('%d/%m/%Y %H:%M')}", f"Lavoro: {job_name}", f"Stato: {status}",
             f"Record: {records}", f"Pagine generate: {records * per_record} ({per_record} per record)",
             f"Output: {layout}", f"File creati: {len(parts)}"]
    lines += [f"  - {x['name']}: record {x['first']}-{x['last']}, {x['pages']} pagine" for x in parts]
    shown = list(dict.fromkeys([*accepted, *notes]))
    lines += ["", "Avvisi accettati:" if shown else "Avvisi: nessuno", *(f"  - {w}" for w in shown)]
    return "\n".join(lines) + "\n"


def run(job):
    tenant = str(job["tenant_id"])
    made: list[Path] = []
    try:
        src = asset(job, job["input_id"])
        p = job["params"]
        table = asset(job, job["data_id"])
        cols, rows = data.read_table(Path(table["path"]).read_bytes(), table["name"])
        zipped = asset(job, p["images_id"]) if p.get("images_id") else None
        per_record = job["pages"] // len(rows)
        spec = engine.Spec.model_validate(p["spec"])
        layout = Impose.model_validate({**(p.get("output") or {}), "record_pages": per_record}) \
            if (p.get("output") or {}).get("mode", "none") != "none" else None
        split = max(1, int(p.get("split") or len(rows)))
        job_name = re.sub(r"[^\w\- ]", "_", Path(src["name"]).stem)[:80] or "lavoro"
        parts, notes = [], []
        for n, a in enumerate(range(0, len(rows), split), 1):
            sub = rows[a : a + split]
            out = storage.new_path(tenant, ".pdf")
            made.append(out)
            done = a * per_record
            engine.render(Path(src["path"]), spec, cols, sub, out, Path(zipped["path"]) if zipped else None,
                          first_index=a, progress=lambda k, d=done: set_job(job, "done=%s", (d + k * per_record,)))
            if layout:
                imposed = storage.new_path(tenant, ".pdf")
                made.append(imposed)
                impose(out, imposed, layout)
                notes += impose_notes(len(sub) * per_record, layout)
                out.unlink(missing_ok=True)
                out = imposed
            pages = engine.check_pdf(out)  # valida l'output prima di consegnarlo
            parts.append({"path": out, "name": part_name(p.get("name", ""), job_name, n, a + 1, a + len(sub)),
                          "first": a + 1, "last": a + len(sub), "pages": len(pages), "meta": pages[:1]})
        notes = list(dict.fromkeys(notes))
        accepted = [str(w) for w in (p.get("accepted") or [])][:200]
        status = "completato con avvisi" if notes or accepted else "completato"
        text = report(job_name, status, len(rows), per_record, LAYOUTS.get(layout.mode if layout else "none"),
                      parts, notes, accepted)
        info = lambda x: {k: v for k, v in x.items() if k not in ("path", "meta")}
        rest = [{"id": storage.register("WORKER", tenant, "output", x["path"], x["name"],
                                        {"pages": x["meta"], "count": x["pages"], "first": x["first"], "last": x["last"],
                                         "imposed": bool(layout)}), **info(x)} for x in parts[1:]]
        first = parts[0]
        oid = storage.register("WORKER", tenant, "output", first["path"], first["name"], {
            "pages": first["meta"], "count": first["pages"], "first_part": info(first), "parts": rest,
            "first": first["first"], "last": first["last"], "imposed": bool(layout),
            "report": text, "report_name": f"{job_name}_report.txt"})
        set_job(job, "status='done', done=pages, output_id=%s", (oid,))
    except Exception as e:
        for f in made:
            f.unlink(missing_ok=True)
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
