"""Accesso al database. Due backend con la stessa interfaccia tx(role, tenant) -> q(sql, params).

- postgres (default, SaaS): RLS per cliente, ruoli separati, trigger PL/pgSQL.
- sqlite (desktop, DB_BACKEND=sqlite): un solo cliente locale. Nessuna RLS: l'isolamento
  è garantito dal fatto che l'installazione appartiene a un solo cliente.
"""
import calendar
import json
import os
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND = os.environ.get("DB_BACKEND", "postgres")
SQLITE_SCHEMA = Path(__file__).resolve().parent.parent / "db" / "schema_sqlite.sql"
JSON_COLUMNS = {"meta", "spec", "params"}  # jsonb in PostgreSQL, testo JSON in SQLite

# ---- SQLite: traduzione minima del dialetto usato dall'app ------------------
CAST_RE = re.compile(r"::(jsonb|bigint|int|uuid|text)\b")
INTERVAL_RE = re.compile(r"now\(\)\s*\+\s*interval\s*'(\d+\s+\w+)'")
LOCK_RE = re.compile(r"\s+FOR UPDATE( SKIP LOCKED)?", re.I)


def to_sqlite(sql: str) -> str:
    sql = INTERVAL_RE.sub(r"ts_add(now(), '\1')", sql)
    sql = CAST_RE.sub("", sql)
    sql = LOCK_RE.sub("", sql)
    return sql.replace("%s", "?")


def _ts():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _add(ts: str, spec: str) -> str:
    n, unit = spec.split()
    delta = timedelta(**{unit if unit.endswith("s") else unit + "s": int(n)})
    return (datetime.strptime(ts, "%Y-%m-%d %H:%M:%S") + delta).strftime("%Y-%m-%d %H:%M:%S")


def _trunc_month(unit: str, ts: str) -> str:
    return ts[:8] + "01 00:00:00" if unit == "month" else ts


def epoch(value) -> int:
    """Secondi Unix da un timestamp di qualsiasi backend (UTC)."""
    if isinstance(value, datetime):
        return int(value.timestamp())
    return calendar.timegm(time.strptime(str(value)[:19], "%Y-%m-%d %H:%M:%S"))


_init_lock = threading.Lock()
_initialized: set[str] = set()


def _sqlite_connect() -> sqlite3.Connection:
    path = os.environ["DB_PATH"]
    conn = sqlite3.connect(path, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.create_function("now", 0, _ts)
    conn.create_function("ts_add", 2, _add)
    conn.create_function("date_trunc", 2, _trunc_month)
    conn.create_function("left", 2, lambda s, n: (s or "")[:n])
    with _init_lock:
        if path not in _initialized:
            conn.execute("PRAGMA journal_mode=WAL")
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='plans'").fetchone():
                conn.executescript(SQLITE_SCHEMA.read_text())
            _initialized.add(path)
    return conn


UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
HEX_ID_RE = re.compile(r"^[0-9a-f]{32}$")


def _sqlite_params(params):
    """Id: SQLite li salva senza trattini (default randomblob); l'app li passa con trattini come PostgreSQL."""
    out = []
    for p in params:
        if isinstance(p, (dict, list)):
            p = json.dumps(p)
        elif isinstance(p, str) and UUID_RE.match(p.lower()):
            p = p.lower().replace("-", "")
        out.append(p)
    return tuple(out)


def _present_id(key: str, value):
    """Uscita: id nello stesso formato di PostgreSQL (con trattini)."""
    if (key == "id" or key.endswith("_id")) and isinstance(value, str) and HEX_ID_RE.match(value):
        return f"{value[:8]}-{value[8:12]}-{value[12:16]}-{value[16:20]}-{value[20:]}"
    return value


@contextmanager
def _sqlite_tx(role: str, tenant: str | None):
    conn = _sqlite_connect()
    try:
        conn.execute("BEGIN IMMEDIATE")  # scritture serializzate: nessun conflitto fra thread
        def q(sql, params=()):
            cur = conn.execute(to_sqlite(sql), _sqlite_params(params))
            rows = []
            for r in cur.fetchall() if cur.description else []:
                d = {k: _present_id(k, v) for k, v in dict(r).items()}
                for k in JSON_COLUMNS & d.keys():
                    if isinstance(d[k], str):
                        d[k] = json.loads(d[k])
                rows.append(d)
            return rows
        yield q
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


# ---- PostgreSQL -------------------------------------------------------------
@contextmanager
def _pg_tx(role: str, tenant: str | None):
    import psycopg
    from psycopg.rows import dict_row

    with psycopg.connect(os.environ[f"{role}_DSN"], row_factory=dict_row) as conn:
        if tenant:
            # equivalente parametrico di SET LOCAL: attiva la RLS
            conn.execute("SELECT set_config('app.tenant_id', %s, true)", (str(tenant),))

        def q(sql, params=()):
            cur = conn.execute(sql, params)
            return cur.fetchall() if cur.description else []

        yield q


def tx(role: str, tenant: str | None = None):
    """Una transazione per chiamata. role: API | AUTH | WORKER (ignorato da SQLite)."""
    return (_sqlite_tx if BACKEND == "sqlite" else _pg_tx)(role, tenant)
