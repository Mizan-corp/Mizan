SET LOCAL lock_timeout = '3s';
-- Papers waiting for a printer, and the device that prints for each place (platform/printing/stations.py).
CREATE TABLE IF NOT EXISTS print_papers (
    id uuid PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    branch_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE CASCADE,
    place varchar(80) NOT NULL,
    place_name varchar(80) NOT NULL,
    key varchar(120) NOT NULL,
    title varchar(160) NOT NULL,
    lang varchar(2) NOT NULL DEFAULT 'ar',
    body text NOT NULL,
    test boolean NOT NULL DEFAULT false,
    sent_by uuid REFERENCES users(id) ON DELETE SET NULL,
    sent_at timestamptz NOT NULL,
    asked_at timestamptz NOT NULL,
    times integer NOT NULL DEFAULT 0,
    page uuid,
    printed_at timestamptz,
    dropped_at timestamptz,
    told_at timestamptz,
    known_at timestamptz,
    CONSTRAINT uq_print_papers_key UNIQUE (tenant_id, key)
);
CREATE INDEX IF NOT EXISTS ix_print_papers_tenant_id ON print_papers (tenant_id);
CREATE INDEX IF NOT EXISTS ix_print_papers_waiting ON print_papers (tenant_id, branch_id, place, asked_at)
    WHERE printed_at IS NULL AND dropped_at IS NULL;

CREATE TABLE IF NOT EXISTS print_stations (
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    branch_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE CASCADE,
    place varchar(80) NOT NULL,
    device uuid,
    page uuid,
    seen_at timestamptz,
    works_at timestamptz,
    PRIMARY KEY (tenant_id, branch_id, place)
);
CREATE INDEX IF NOT EXISTS ix_print_stations_tenant_id ON print_stations (tenant_id);

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['print_papers', 'print_stations'] LOOP
        EXECUTE format('ALTER TABLE %I ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid', t);
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON %I '
            'USING (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid OR current_setting(''app.bypass'', true) = ''on'') '
            'WITH CHECK (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid OR current_setting(''app.bypass'', true) = ''on'')', t);
    END LOOP;
END $$;
