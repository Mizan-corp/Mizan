-- What rounding leaves between the stock's worth (quantity × the average, to four places) and the amounts recorded for it (to the piastre),
-- kept on each movement and moved to the cost of goods sold every night (services/cost_rounding.py). Empty on what was recorded before.
SET LOCAL lock_timeout = '3s';
ALTER TABLE stock_movements ADD COLUMN IF NOT EXISTS cost_rounding numeric(18, 7);
ALTER TABLE product_cost_changes ADD COLUMN IF NOT EXISTS cost_rounding numeric(18, 7);
CREATE TABLE IF NOT EXISTS cost_roundings (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    night_id uuid NOT NULL,
    warehouse_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE CASCADE,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    amount numeric(14, 2) NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE cost_roundings ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
CREATE INDEX IF NOT EXISTS ix_cost_roundings_tenant_id ON cost_roundings (tenant_id);
ALTER TABLE cost_roundings ENABLE ROW LEVEL SECURITY;
ALTER TABLE cost_roundings FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON cost_roundings;
CREATE POLICY tenant_isolation ON cost_roundings
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
