-- What the manager decided on a product whose counts arrived after the approval: added to the stock, or left.
-- One row a decision, never changed. `entries`: how many late counts of it he had in front of him, so what
-- arrives after that is asked about again.
SET LOCAL lock_timeout = '3s';
CREATE TABLE IF NOT EXISTS stocktake_late_decisions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    stocktake_id uuid NOT NULL REFERENCES stocktakes(id) ON DELETE CASCADE,
    product_id uuid NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    decision varchar(8) NOT NULL CONSTRAINT stocktake_late_decisions_decision_check CHECK (decision IN ('added', 'left')),
    entries integer NOT NULL,
    counted numeric(12, 3) NOT NULL,
    by_person jsonb NOT NULL DEFAULT '{}'::jsonb,
    difference numeric(12, 3) NOT NULL DEFAULT 0,
    decided_by uuid REFERENCES users(id) ON DELETE SET NULL,
    decided_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE stocktake_late_decisions ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
CREATE INDEX IF NOT EXISTS ix_stocktake_late_decisions_tenant_id ON stocktake_late_decisions (tenant_id);
CREATE INDEX IF NOT EXISTS ix_stocktake_late_decisions_product ON stocktake_late_decisions (stocktake_id, product_id);
ALTER TABLE stocktake_late_decisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE stocktake_late_decisions FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON stocktake_late_decisions;
CREATE POLICY tenant_isolation ON stocktake_late_decisions
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
