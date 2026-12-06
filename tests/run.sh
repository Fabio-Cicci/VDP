#!/bin/sh
# Suite completa. DB_BACKEND=sqlite la esegue sul backend desktop (nessun PostgreSQL).
set -e
SRC=$(cd "$(dirname "$0")/.." && pwd)
T=$(mktemp -d)
BACKEND=${DB_BACKEND:-postgres}
cp -r "$SRC/app" "$SRC/static" "$SRC/db" "$SRC/tests" "$SRC/fonts-ofl" "$T/"
cd "$T"
export FONT_UPLOAD_DIR="$T/fontsup"
python3 -m pytest -q -p no:cacheprovider tests/test_core.py --rootdir=. -c /dev/null

export PYTHONPATH="$T:$T/tests/shim" DATA_DIR="$T/files" OUT="$T/out" SECURE_COOKIE=0
export LICENSE_PRIVATE_KEY=$(python3 -c "import base64;from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey as K;from cryptography.hazmat.primitives import serialization as s;print(base64.b64encode(K.generate().private_bytes(s.Encoding.Raw,s.PrivateFormat.Raw,s.NoEncryption())).decode())")
export SECRET_KEY=chiave-di-test-lunga-almeno-32-caratteri BASE_URL=http://127.0.0.1:8765 MAIL_TRANSPORT=file MAIL_OUTBOX="$T/out/mail" GMAIL_USER=vdp-test@localhost
mkdir -p "$OUT"

if [ "$BACKEND" = sqlite ]; then
  export DB_BACKEND=sqlite DB_PATH="$T/vdp.sqlite3"
  trap 'kill $API $WORKER 2>/dev/null || true' EXIT
else
  B=/usr/lib/postgresql/16/bin
  if [ "$(id -u)" = 0 ]; then mkdir pg; chown postgres pg; chmod 755 "$T"; R="runuser -u postgres --"; else mkdir pg; R=""; fi
  $R $B/initdb -D "$T/pg/db" -U postgres -E UTF8 --locale=C >/dev/null 2>&1
  $R $B/pg_ctl -D "$T/pg/db" -o "-p 55432 -k $T/pg -c listen_addresses=''" -l "$T/pg/log" -w start >/dev/null
  trap 'kill $API $WORKER 2>/dev/null || true; $R $B/pg_ctl -D "$T/pg/db" stop >/dev/null 2>&1 || true' EXIT
  PSQL="psql -h $T/pg -p 55432 -U postgres -q -v ON_ERROR_STOP=1"
  $PSQL -d postgres -c "CREATE DATABASE vdp"
  $PSQL -d vdp -f db/schema.sql
  POSTGRES_USER=postgres POSTGRES_DB=vdp DB_PASSWORD=abc123 PGHOST="$T/pg" PGPORT=55432 sh db/logins.sh
  for r in api auth worker; do
    U=$(echo $r | tr a-z A-Z)
    export ${U}_DSN="host=$T/pg port=55432 dbname=vdp user=vdp_$r password=abc123"
  done
fi

python3 -m uvicorn app.main:app --port 8765 --log-level warning >"$T/api.log" 2>&1 & API=$!
python3 -m app.worker >"$T/worker.log" 2>&1 & WORKER=$!
sleep 2
if [ "$BACKEND" = sqlite ]; then VDP_HOME="$T/home" python3 tests/desktop_smoke.py || exit 1; fi
python3 tests/license_check.py || { tail -30 "$T/api.log"; exit 1; }
python3 tests/e2e.py || { tail -30 "$T/api.log" "$T/worker.log"; exit 1; }
grep VmHWM /proc/$WORKER/status
kill $WORKER; wait $WORKER 2>/dev/null || true
python3 tests/purge.py
echo "Risultati in $OUT"
