from datetime import datetime, timedelta, timezone

from app import db, worker

with db.tx("WORKER") as q:
    total = q("SELECT count(*) AS n FROM assets WHERE path<>''")[0]["n"]
past = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
with db.tx("WORKER") as q:
    q("UPDATE assets SET expires_at=%s", (past,))
worker.purge()
with db.tx("WORKER") as q:  # i file di lavori in coda devono sopravvivere
    busy = q("SELECT count(*) AS n FROM assets a WHERE path<>'' AND NOT EXISTS (SELECT 1 FROM jobs j "
             "WHERE j.status IN ('queued','running') AND a.id IN (j.input_id, j.data_id)) "
             "AND NOT EXISTS (SELECT 1 FROM templates t WHERE t.pdf_id=a.id AND left(t.name,4)<>'job ')")[0]["n"]
    assert busy == 0, busy
    q("UPDATE jobs SET status='done' WHERE status IN ('queued','running')")
worker.purge()
with db.tx("WORKER") as q:
    left = q("SELECT count(*) AS n FROM assets WHERE path<>''")[0]["n"]
assert total > left == 1, (total, left)  # resta il PDF del modello salvato
print(f"Pulizia OK: {total - left} file scaduti rimossi, conservato il PDF del modello")
