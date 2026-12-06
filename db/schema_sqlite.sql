-- Desktop (SQLite). Stesse tabelle di schema.sql; niente RLS né ruoli: un solo cliente per installazione.
-- Timestamp: testo UTC 'YYYY-MM-DD HH:MM:SS' (lo stesso formato di now() in app/db.py).
CREATE TABLE plans (
  id            TEXT PRIMARY KEY,
  max_users     INTEGER NOT NULL,
  max_job_pages INTEGER NOT NULL,
  month_pages   INTEGER NOT NULL,
  max_storage   INTEGER NOT NULL,
  retention     TEXT    NOT NULL,              -- es. '30 days'
  price_cents   INTEGER NOT NULL DEFAULT 0
);
INSERT INTO plans VALUES ('invite', 3, 10000, 50000, 2147483648, '30 days', 0);  -- stessi limiti del server: decisione di prodotto da rivedere

CREATE TABLE tenants (
  id          TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
  name        TEXT NOT NULL,
  plan_id     TEXT NOT NULL DEFAULT 'invite' REFERENCES plans,
  billing_ref TEXT
);
CREATE TABLE users (
  id            TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
  email         TEXT NOT NULL,
  password_hash TEXT NOT NULL
);
CREATE UNIQUE INDEX users_email ON users (lower(email));

CREATE TABLE memberships (
  tenant_id TEXT REFERENCES tenants ON DELETE CASCADE,
  user_id   TEXT REFERENCES users ON DELETE CASCADE,
  role      TEXT NOT NULL CHECK (role IN ('owner','operator')),
  PRIMARY KEY (tenant_id, user_id)
);
CREATE TABLE invitations (
  token_hash  TEXT PRIMARY KEY,
  tenant_id   TEXT REFERENCES tenants,
  email       TEXT NOT NULL,
  expires_at  TEXT NOT NULL,
  accepted_at TEXT
);
CREATE TABLE password_resets (
  token_hash TEXT PRIMARY KEY,
  user_id    TEXT NOT NULL REFERENCES users ON DELETE CASCADE,
  expires_at TEXT NOT NULL,
  used_at    TEXT
);
CREATE TABLE assets (
  id         TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
  tenant_id  TEXT NOT NULL REFERENCES tenants,
  kind       TEXT NOT NULL CHECK (kind IN ('pdf','data','images','output')),
  name       TEXT NOT NULL DEFAULT '',
  meta       TEXT NOT NULL DEFAULT '{}',
  path       TEXT NOT NULL,
  bytes      INTEGER NOT NULL,
  expires_at TEXT,
  UNIQUE (tenant_id, id)
);
CREATE TABLE templates (
  id        TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
  tenant_id TEXT NOT NULL REFERENCES tenants,
  name      TEXT NOT NULL,
  pdf_id    TEXT NOT NULL,
  spec      TEXT NOT NULL,
  UNIQUE (tenant_id, id),
  FOREIGN KEY (tenant_id, pdf_id) REFERENCES assets (tenant_id, id)
);
CREATE TABLE jobs (
  id          TEXT PRIMARY KEY DEFAULT (lower(hex(randomblob(16)))),
  tenant_id   TEXT NOT NULL REFERENCES tenants,
  kind        TEXT NOT NULL CHECK (kind IN ('vdp','impose')),
  template_id TEXT,
  input_id    TEXT NOT NULL,
  data_id     TEXT,
  output_id   TEXT,
  params      TEXT NOT NULL DEFAULT '{}',
  pages       INTEGER NOT NULL CHECK (pages > 0),
  done        INTEGER NOT NULL DEFAULT 0,
  status      TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','done','failed')),
  error       TEXT,
  created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
  FOREIGN KEY (tenant_id, template_id) REFERENCES templates (tenant_id, id),
  FOREIGN KEY (tenant_id, input_id)    REFERENCES assets (tenant_id, id),
  FOREIGN KEY (tenant_id, data_id)     REFERENCES assets (tenant_id, id),
  FOREIGN KEY (tenant_id, output_id)   REFERENCES assets (tenant_id, id),
  CHECK (kind <> 'vdp' OR (template_id IS NOT NULL AND data_id IS NOT NULL))
);
CREATE INDEX jobs_queued ON jobs (created_at) WHERE status = 'queued';
CREATE INDEX jobs_tenant ON jobs (tenant_id, created_at);

-- Quote: stessi messaggi dei trigger PostgreSQL (il controllo è nel DB, come sul server)
CREATE TRIGGER job_quota_pages BEFORE INSERT ON jobs
WHEN NEW.pages > (SELECT p.max_job_pages FROM tenants t JOIN plans p ON p.id = t.plan_id WHERE t.id = NEW.tenant_id)
BEGIN SELECT RAISE(ABORT, 'job_page_limit'); END;
CREATE TRIGGER job_quota_month BEFORE INSERT ON jobs
WHEN (SELECT coalesce(sum(j.pages), 0) FROM jobs j WHERE j.tenant_id = NEW.tenant_id AND j.status <> 'failed'
        AND j.created_at >= date_trunc('month', now())) + NEW.pages
     > (SELECT p.month_pages FROM tenants t JOIN plans p ON p.id = t.plan_id WHERE t.id = NEW.tenant_id)
BEGIN SELECT RAISE(ABORT, 'month_page_limit'); END;
CREATE TRIGGER user_quota BEFORE INSERT ON memberships
WHEN (SELECT count(*) FROM memberships m WHERE m.tenant_id = NEW.tenant_id)
     >= (SELECT p.max_users FROM tenants t JOIN plans p ON p.id = t.plan_id WHERE t.id = NEW.tenant_id)
BEGIN SELECT RAISE(ABORT, 'user_limit'); END;
CREATE TRIGGER storage_quota BEFORE INSERT ON assets
WHEN (SELECT coalesce(sum(a.bytes), 0) FROM assets a WHERE a.tenant_id = NEW.tenant_id) + NEW.bytes
     > (SELECT p.max_storage FROM tenants t JOIN plans p ON p.id = t.plan_id WHERE t.id = NEW.tenant_id)
BEGIN SELECT RAISE(ABORT, 'storage_limit'); END;
CREATE TRIGGER storage_expiry AFTER INSERT ON assets
BEGIN
  UPDATE assets SET expires_at = ts_add(now(), (SELECT p.retention FROM tenants t JOIN plans p ON p.id = t.plan_id
                                                WHERE t.id = NEW.tenant_id))
  WHERE id = NEW.id;
END;

-- Licenze: stesse tabelle del server
CREATE TABLE licenses (
  key_hash   TEXT PRIMARY KEY,
  tenant_id  TEXT NOT NULL REFERENCES tenants,
  seats      INTEGER NOT NULL CHECK (seats > 0),
  expires_at TEXT NOT NULL,
  revoked_at TEXT
);
CREATE TABLE activations (
  key_hash     TEXT NOT NULL REFERENCES licenses ON DELETE CASCADE,
  machine_hash TEXT NOT NULL,
  activated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
  last_seen    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
  PRIMARY KEY (key_hash, machine_hash)
);
