CREATE TABLE plans (
  id            text PRIMARY KEY,
  max_users     int    NOT NULL,
  max_job_pages int    NOT NULL,
  month_pages   int    NOT NULL,
  max_storage   bigint NOT NULL,               -- byte
  retention     interval NOT NULL,
  price_cents   int    NOT NULL DEFAULT 0
);
INSERT INTO plans VALUES ('invite', 3, 10000, 50000, 2147483648, '30 days', 0);

CREATE TABLE tenants (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name        text NOT NULL,
  plan_id     text NOT NULL DEFAULT 'invite' REFERENCES plans,
  billing_ref text                              -- id cliente del gateway di pagamento
);
CREATE TABLE users (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  email         text NOT NULL,
  password_hash text NOT NULL
);
CREATE UNIQUE INDEX ON users (lower(email));

CREATE TABLE memberships (
  tenant_id uuid REFERENCES tenants ON DELETE CASCADE,
  user_id   uuid REFERENCES users ON DELETE CASCADE,
  role      text NOT NULL CHECK (role IN ('owner','operator')),
  PRIMARY KEY (tenant_id, user_id)
);
CREATE TABLE invitations (
  token_hash  text PRIMARY KEY,                 -- mai il token in chiaro
  tenant_id   uuid REFERENCES tenants,          -- NULL = crea un nuovo cliente
  email       text NOT NULL,
  expires_at  timestamptz NOT NULL,
  accepted_at timestamptz
);
CREATE TABLE password_resets (
  token_hash text PRIMARY KEY,                  -- mai il token in chiaro
  user_id    uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  expires_at timestamptz NOT NULL,
  used_at    timestamptz
);
CREATE TABLE assets (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id  uuid NOT NULL REFERENCES tenants,
  kind       text NOT NULL CHECK (kind IN ('pdf','data','images','output')),
  name       text NOT NULL DEFAULT '',
  meta       jsonb NOT NULL DEFAULT '{}',
  path       text NOT NULL,
  bytes      bigint NOT NULL,
  expires_at timestamptz,
  UNIQUE (tenant_id, id)
);
-- FK composte: impossibile referenziare file di un altro cliente
CREATE TABLE templates (
  id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id uuid NOT NULL REFERENCES tenants,
  name      text NOT NULL,
  pdf_id    uuid NOT NULL,
  spec      jsonb NOT NULL,
  UNIQUE (tenant_id, id),
  FOREIGN KEY (tenant_id, pdf_id) REFERENCES assets (tenant_id, id)
);
CREATE TABLE jobs (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id   uuid NOT NULL REFERENCES tenants,
  kind        text NOT NULL CHECK (kind IN ('vdp','impose')),
  template_id uuid,
  input_id    uuid NOT NULL,
  data_id     uuid,
  output_id   uuid,
  params      jsonb NOT NULL DEFAULT '{}',  -- spec congelata; impose: nup|cut_stack|step_repeat|saddle|perfect
  pages       int  NOT NULL CHECK (pages > 0),
  done        int  NOT NULL DEFAULT 0,
  status      text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','done','failed')),
  error       text,
  created_at  timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (tenant_id, template_id) REFERENCES templates (tenant_id, id),
  FOREIGN KEY (tenant_id, input_id)    REFERENCES assets (tenant_id, id),
  FOREIGN KEY (tenant_id, data_id)     REFERENCES assets (tenant_id, id),
  FOREIGN KEY (tenant_id, output_id)   REFERENCES assets (tenant_id, id),
  CHECK (kind <> 'vdp' OR (template_id IS NOT NULL AND data_id IS NOT NULL))
);
CREATE INDEX ON jobs (created_at) WHERE status = 'queued';
CREATE INDEX ON jobs (tenant_id, created_at);

-- Limiti nel DB: il lock sul tenant evita il superamento con richieste parallele
CREATE FUNCTION check_job_quota() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE p plans; used bigint;
BEGIN
  PERFORM 1 FROM tenants WHERE id = NEW.tenant_id FOR UPDATE;
  SELECT pl.* INTO p FROM plans pl JOIN tenants t ON t.plan_id = pl.id WHERE t.id = NEW.tenant_id;
  SELECT coalesce(sum(pages), 0) INTO used FROM jobs
   WHERE tenant_id = NEW.tenant_id AND status <> 'failed'
     AND created_at >= date_trunc('month', now());
  IF NEW.pages > p.max_job_pages THEN RAISE EXCEPTION 'job_page_limit'; END IF;
  IF used + NEW.pages > p.month_pages THEN RAISE EXCEPTION 'month_page_limit'; END IF;
  NEW.status := 'queued'; NEW.created_at := now();  -- non falsificabili
  NEW.done := 0; NEW.output_id := NULL; NEW.error := NULL;
  RETURN NEW;
END $$;
CREATE TRIGGER job_quota BEFORE INSERT ON jobs FOR EACH ROW EXECUTE FUNCTION check_job_quota();

CREATE FUNCTION check_user_quota() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE lim int;
BEGIN
  PERFORM 1 FROM tenants WHERE id = NEW.tenant_id FOR UPDATE;
  SELECT p.max_users INTO lim FROM plans p JOIN tenants t ON t.plan_id = p.id WHERE t.id = NEW.tenant_id;
  IF (SELECT count(*) FROM memberships WHERE tenant_id = NEW.tenant_id) >= lim
    THEN RAISE EXCEPTION 'user_limit'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER user_quota BEFORE INSERT ON memberships FOR EACH ROW EXECUTE FUNCTION check_user_quota();

CREATE FUNCTION check_storage_quota() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE p plans; used bigint;
BEGIN
  PERFORM 1 FROM tenants WHERE id = NEW.tenant_id FOR UPDATE;
  SELECT pl.* INTO p FROM plans pl JOIN tenants t ON t.plan_id = pl.id WHERE t.id = NEW.tenant_id;
  SELECT coalesce(sum(bytes), 0) INTO used FROM assets WHERE tenant_id = NEW.tenant_id;
  IF used + NEW.bytes > p.max_storage THEN RAISE EXCEPTION 'storage_limit'; END IF;
  NEW.expires_at := now() + p.retention;
  RETURN NEW;
END $$;
CREATE TRIGGER storage_quota BEFORE INSERT ON assets FOR EACH ROW EXECUTE FUNCTION check_storage_quota();

-- Ruoli: API isolata da RLS; worker e auth lavorano fra più clienti
-- Licenze desktop: chiave mai in chiaro; un posto = un'installazione attivata
CREATE TABLE licenses (
  key_hash   text PRIMARY KEY,                  -- sha256 della chiave normalizzata
  tenant_id  uuid NOT NULL REFERENCES tenants,
  seats      int  NOT NULL CHECK (seats > 0),
  expires_at timestamptz NOT NULL,              -- scadenza commerciale
  revoked_at timestamptz
);
CREATE TABLE activations (
  key_hash     text NOT NULL REFERENCES licenses ON DELETE CASCADE,
  machine_hash text NOT NULL CHECK (machine_hash ~ '^[0-9a-f]{64}$'),
  activated_at timestamptz NOT NULL DEFAULT now(),
  last_seen    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (key_hash, machine_hash)
);
CREATE ROLE app_api;
CREATE ROLE app_worker BYPASSRLS;
CREATE ROLE app_auth BYPASSRLS;
GRANT SELECT ON plans, tenants, memberships TO app_api;
GRANT SELECT, INSERT ON assets, jobs TO app_api;       -- niente UPDATE/DELETE sui job
GRANT SELECT, INSERT, UPDATE, DELETE ON templates TO app_api;
GRANT SELECT, UPDATE ON jobs TO app_worker;
GRANT SELECT, INSERT, UPDATE ON assets TO app_worker;
GRANT SELECT ON templates TO app_worker;
GRANT SELECT ON plans, tenants TO app_worker, app_auth;
GRANT INSERT ON tenants TO app_auth;
GRANT SELECT, INSERT, UPDATE ON users, memberships, invitations, password_resets TO app_auth;
GRANT SELECT, INSERT, UPDATE ON licenses TO app_auth;
GRANT SELECT, INSERT, UPDATE, DELETE ON activations TO app_auth;

-- L'API esegue in ogni transazione: SET LOCAL app.tenant_id = '<uuid>'
CREATE FUNCTION current_tenant() RETURNS uuid LANGUAGE sql STABLE
AS $$ SELECT nullif(current_setting('app.tenant_id', true), '')::uuid $$;

DO $$ DECLARE t text; BEGIN
  FOREACH t IN ARRAY ARRAY['memberships','assets','templates','jobs'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('CREATE POLICY iso ON %I USING (tenant_id = current_tenant())', t);
  END LOOP;
END $$;
ALTER TABLE tenants ENABLE ROW LEVEL SECURITY;
CREATE POLICY iso ON tenants USING (id = current_tenant());
