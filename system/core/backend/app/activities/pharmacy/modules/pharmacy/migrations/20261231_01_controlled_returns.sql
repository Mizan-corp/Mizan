-- What came back of a controlled medicine, beside the register's lines and never in them: a page that doesn't know of returns
-- must not read one as another dispensing. `log_id`: the line it was dispensed on. `sale_id`: the return, or the cancelled sale.
SET LOCAL lock_timeout = '3s';
CREATE TABLE IF NOT EXISTS pharmacy_controlled_returns (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    log_id varchar(36) NOT NULL REFERENCES pharmacy_controlled_logs(id) ON DELETE CASCADE,
    sale_id uuid REFERENCES sales(id) ON DELETE SET NULL,
    kind varchar(16) NOT NULL CONSTRAINT ck_pharmacy_controlled_returns_kind CHECK (kind IN ('return', 'cancel')),
    batch_number varchar(64) NOT NULL,
    quantity integer NOT NULL,
    done_by uuid REFERENCES users(id) ON DELETE SET NULL,
    done_at timestamptz NOT NULL DEFAULT now(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
);
ALTER TABLE pharmacy_controlled_returns ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
CREATE INDEX IF NOT EXISTS ix_pharmacy_controlled_returns_tenant_id ON pharmacy_controlled_returns (tenant_id);
CREATE INDEX IF NOT EXISTS ix_pharmacy_controlled_returns_log_id ON pharmacy_controlled_returns (log_id);
CREATE INDEX IF NOT EXISTS ix_pharmacy_controlled_returns_sale_id ON pharmacy_controlled_returns (sale_id);
ALTER TABLE pharmacy_controlled_returns ENABLE ROW LEVEL SECURITY;
ALTER TABLE pharmacy_controlled_returns FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON pharmacy_controlled_returns;
CREATE POLICY tenant_isolation ON pharmacy_controlled_returns
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
