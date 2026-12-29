-- The authority's codes of what a shop sells: of a product, of a category (for its products with none of their own)
-- or of delivery, and of each unit (codes.py).
CREATE TABLE IF NOT EXISTS eta_item_codes (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    category_id uuid REFERENCES categories(id) ON DELETE CASCADE,
    product_id uuid REFERENCES products(id) ON DELETE CASCADE,
    code_type varchar(8) NOT NULL,
    code varchar(100) NOT NULL,
    approved boolean NOT NULL DEFAULT false,
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_eta_item_codes_owner CHECK (num_nonnulls(category_id, product_id) <= 1),
    CONSTRAINT ck_eta_item_codes_type CHECK (code_type IN ('GS1', 'EGS')),
    CONSTRAINT uq_eta_item_codes_category UNIQUE (category_id),
    CONSTRAINT uq_eta_item_codes_product UNIQUE (product_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_eta_item_codes_delivery ON eta_item_codes (tenant_id)
    WHERE category_id IS NULL AND product_id IS NULL;
CREATE INDEX IF NOT EXISTS ix_eta_item_codes_tenant_id ON eta_item_codes (tenant_id);
CREATE TABLE IF NOT EXISTS eta_units (
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    unit varchar(32) NOT NULL,
    code varchar(8) NOT NULL,
    PRIMARY KEY (tenant_id, unit)
);
DO $$
DECLARE
    t text;
    mine text := 'tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid OR current_setting(''app.bypass'', true) = ''on''';
BEGIN
    FOREACH t IN ARRAY ARRAY['eta_item_codes', 'eta_units'] LOOP
        EXECUTE format('ALTER TABLE %I ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid', t);
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (%s) WITH CHECK (%s)', t, mine, mine);
    END LOOP;
END $$;
