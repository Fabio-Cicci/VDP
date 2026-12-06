# VDP

SaaS multi-cliente per stampa a dati variabili (famiglia di prodotti con Impose, codice separato). VPS minimo: 1 CPU / 2 GB.

- Stack: Starlette, PostgreSQL con RLS, ReportLab, pikepdf, JavaScript senza build.
- Struttura: `app/` (API, worker, motore; `impose.py`/`pages.py` solo come motore interno per abbondanze e normalizzazione), `static/` (interfaccia), `db/` (schema), `tests/`.
- Test: `sh tests/run.sh` (PostgreSQL 16, poppler-utils, Playwright); `DB_BACKEND=sqlite sh tests/run.sh` per il backend desktop.
- Backend desktop: `app/desktop.py` + `db/schema_sqlite.sql` (SQLite, un solo cliente, quote via trigger SQLite).
- `tests/shim/psycopg` sostituisce il driver reale solo nei test offline.
- Da fare: collaudo di Docker e psycopg reale sul VPS; DataMatrix, PDF417, Aztec (libzint);
  pagamenti; validazione PDF/VT con un preflight.
- Limiti noti: vedi `README.md`.

Rispondere in italiano, in modo conciso, mostrando prima il codice.
