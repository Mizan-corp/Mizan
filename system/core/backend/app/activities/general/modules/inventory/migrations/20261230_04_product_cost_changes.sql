-- A cost that changed what a product's stock is worth: typed while it has no average yet, or its first. A row for each branch that held
-- some, with the pieces it held then. `change_id`: the one save of the one product. Written once, never changed (services/stock.py, _keep_changes).
SET LOCAL lock_timeout = '3s';
CREATE TABLE IF NOT EXISTS product_cost_changes (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    change_id uuid NOT NULL,
    product_id uuid NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    warehouse_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE CASCADE,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    qty numeric(12, 3) NOT NULL,
    cost_before numeric(14, 4) NOT NULL,
    cost_after numeric(14, 4) NOT NULL,
    value_change numeric(14, 2) NOT NULL,
    changed_by uuid REFERENCES users(id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE product_cost_changes ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
CREATE INDEX IF NOT EXISTS ix_product_cost_changes_tenant_id ON product_cost_changes (tenant_id);
CREATE INDEX IF NOT EXISTS ix_product_cost_changes_product ON product_cost_changes (product_id, created_at);
ALTER TABLE product_cost_changes ENABLE ROW LEVEL SECURITY;
ALTER TABLE product_cost_changes FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON product_cost_changes;
CREATE POLICY tenant_isolation ON product_cost_changes
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
