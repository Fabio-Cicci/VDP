#!/bin/sh
# Utenti di accesso, uno per ruolo. DB_PASSWORD: usare solo caratteri esadecimali.
set -e
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v pw="$DB_PASSWORD" <<'SQL'
CREATE ROLE vdp_api    LOGIN PASSWORD :'pw' IN ROLE app_api;
CREATE ROLE vdp_auth   LOGIN PASSWORD :'pw' IN ROLE app_auth BYPASSRLS;
CREATE ROLE vdp_worker LOGIN PASSWORD :'pw' IN ROLE app_worker BYPASSRLS;
SQL
