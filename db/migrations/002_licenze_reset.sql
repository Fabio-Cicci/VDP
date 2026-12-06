-- Migrazione per installazioni PostgreSQL esistenti: reset password e licenze desktop.
-- Idempotente. Eseguire come superutente sul DB vdp: psql -d vdp -v ON_ERROR_STOP=1 -f db/migrations/002_licenze_reset.sql
BEGIN;
CREATE TABLE IF NOT EXISTS password_resets (
  token_hash text PRIMARY KEY,
  user_id    uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  expires_at timestamptz NOT NULL,
  used_at    timestamptz
);
CREATE TABLE IF NOT EXISTS licenses (
  key_hash   text PRIMARY KEY,
  tenant_id  uuid NOT NULL REFERENCES tenants,
  seats      int  NOT NULL CHECK (seats > 0),
  expires_at timestamptz NOT NULL,
  revoked_at timestamptz
);
CREATE TABLE IF NOT EXISTS activations (
  key_hash     text NOT NULL REFERENCES licenses ON DELETE CASCADE,
  machine_hash text NOT NULL CHECK (machine_hash ~ '^[0-9a-f]{64}$'),
  activated_at timestamptz NOT NULL DEFAULT now(),
  last_seen    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (key_hash, machine_hash)
);
GRANT SELECT, INSERT, UPDATE ON password_resets, licenses TO app_auth;
GRANT SELECT, INSERT, UPDATE, DELETE ON activations TO app_auth;
COMMIT;
