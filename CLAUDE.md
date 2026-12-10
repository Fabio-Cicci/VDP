# VDP

App desktop (macOS 13+, Windows) per stampa a dati variabili (famiglia di prodotti con Impose, codice separato). La versione web (SaaS, Docker, PostgreSQL) è stata rimossa e non va più aggiornata.

- Stack: Starlette, SQLite locale, ReportLab, pikepdf, JavaScript senza build.
- Struttura: `app/` (API, worker, motore; `impose.py`/`pages.py` solo come motore interno per abbondanze e normalizzazione), `static/` (interfaccia), `db/` (schema), `tests/`.
- Test: `sh tests/run.sh` (SQLite, poppler-utils, Playwright).
- Backend desktop: `app/desktop.py` + `db/schema_sqlite.sql` (SQLite, un solo cliente, quote via trigger SQLite).
- `tests/shim/psycopg` sostituisce il driver reale solo nei test offline.
- Da fare: DataMatrix, PDF417, Aztec (libzint);
  pagamenti; validazione PDF/VT con un preflight.
- Limiti noti: vedi `README.md`.

Rispondere in italiano, in modo conciso, mostrando prima il codice.
