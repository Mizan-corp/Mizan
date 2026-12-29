-- What a workspace registered with the tax authority for its e-receipts.
CREATE TABLE IF NOT EXISTS eta_profile (
    tenant_id uuid PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
    environment varchar(16) NOT NULL DEFAULT 'preprod',
    trade_name varchar(200),
    activity_code varchar(10),
    start_date date,
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_eta_profile_environment CHECK (environment IN ('preprod', 'production'))
);
CREATE TABLE IF NOT EXISTS eta_branches (
    warehouse_id uuid PRIMARY KEY REFERENCES warehouses(id) ON DELETE CASCADE,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    code varchar(50) NOT NULL,
    governate varchar(100) NOT NULL,
    region_city varchar(100) NOT NULL,
    street varchar(200) NOT NULL,
    building_number varchar(100) NOT NULL,
    CONSTRAINT uq_eta_branches_code UNIQUE (tenant_id, code)
);
CREATE TABLE IF NOT EXISTS eta_tills (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    warehouse_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE CASCADE,
    name varchar(64) NOT NULL,
    serial varchar(100) NOT NULL,
    active_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_eta_tills_serial UNIQUE (tenant_id, serial)
);
CREATE INDEX IF NOT EXISTS ix_eta_branches_tenant_id ON eta_branches (tenant_id);
CREATE INDEX IF NOT EXISTS ix_eta_tills_tenant_id ON eta_tills (tenant_id);
DO $$
DECLARE
    t text;
    mine text := 'tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid OR current_setting(''app.bypass'', true) = ''on''';
BEGIN
    FOREACH t IN ARRAY ARRAY['eta_profile', 'eta_branches', 'eta_tills'] LOOP
        EXECUTE format('ALTER TABLE %I ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid', t);
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (%s) WITH CHECK (%s)', t, mine, mine);
    END LOOP;
END $$;
