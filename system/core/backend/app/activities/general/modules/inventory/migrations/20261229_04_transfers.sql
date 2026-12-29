-- Transfers between branches: sent, on the way, received (inventory/transfers). Dispatches made before this stay
-- in the archive as they were: they moved at once.
SET LOCAL lock_timeout = '3s';
CREATE TABLE IF NOT EXISTS stock_transfers (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    number varchar(32) NOT NULL,
    from_warehouse_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
    to_warehouse_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
    status varchar(16) NOT NULL DEFAULT 'sent',
    ended boolean NOT NULL DEFAULT false,
    version integer NOT NULL DEFAULT 1,
    sent_by uuid REFERENCES users(id) ON DELETE SET NULL,
    sent_at timestamptz NOT NULL DEFAULT now(),
    carrier varchar(120),
    request_number varchar(32),
    note varchar(1000),
    CONSTRAINT stock_transfers_status_check CHECK (status IN ('sent', 'partly', 'short', 'received', 'less', 'cancelled')),
    CONSTRAINT stock_transfers_two_places_check CHECK (from_warehouse_id <> to_warehouse_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_stock_transfers_number ON stock_transfers (tenant_id, number);
CREATE INDEX IF NOT EXISTS ix_stock_transfers_from ON stock_transfers (from_warehouse_id, sent_at);
CREATE INDEX IF NOT EXISTS ix_stock_transfers_to ON stock_transfers (to_warehouse_id, sent_at);
CREATE TABLE IF NOT EXISTS stock_transfer_lines (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    transfer_id uuid NOT NULL REFERENCES stock_transfers(id) ON DELETE CASCADE,
    position smallint NOT NULL,
    product_id uuid NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
    lot jsonb,
    sent numeric(12, 3) NOT NULL,
    arrived numeric(12, 3) NOT NULL DEFAULT 0,
    back numeric(12, 3) NOT NULL DEFAULT 0,
    lost numeric(12, 3) NOT NULL DEFAULT 0,
    extra numeric(12, 3) NOT NULL DEFAULT 0,
    CONSTRAINT stock_transfer_lines_quantities_check CHECK (
        sent > 0 AND arrived >= 0 AND back >= 0 AND lost >= 0 AND extra >= 0 AND arrived + back + lost <= sent)
);
CREATE INDEX IF NOT EXISTS ix_stock_transfer_lines_transfer ON stock_transfer_lines (transfer_id);
CREATE INDEX IF NOT EXISTS ix_stock_transfer_lines_product_id ON stock_transfer_lines (product_id);
CREATE INDEX IF NOT EXISTS ix_stock_transfer_lines_on_the_way ON stock_transfer_lines (tenant_id, product_id) WHERE sent > arrived + back + lost;
CREATE TABLE IF NOT EXISTS stock_transfer_events (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    transfer_id uuid NOT NULL REFERENCES stock_transfers(id) ON DELETE CASCADE,
    kind varchar(16) NOT NULL,
    user_id uuid REFERENCES users(id) ON DELETE SET NULL,
    at timestamptz NOT NULL DEFAULT now(),
    quantities jsonb NOT NULL DEFAULT '{}'::jsonb,
    responsible varchar(120),
    note varchar(500)
);
CREATE INDEX IF NOT EXISTS ix_stock_transfer_events_transfer ON stock_transfer_events (transfer_id, at);
ALTER TABLE stock_transfers ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
CREATE INDEX IF NOT EXISTS ix_stock_transfers_tenant_id ON stock_transfers (tenant_id);
ALTER TABLE stock_transfers ENABLE ROW LEVEL SECURITY;
ALTER TABLE stock_transfers FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON stock_transfers;
CREATE POLICY tenant_isolation ON stock_transfers
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
ALTER TABLE stock_transfer_lines ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
CREATE INDEX IF NOT EXISTS ix_stock_transfer_lines_tenant_id ON stock_transfer_lines (tenant_id);
ALTER TABLE stock_transfer_lines ENABLE ROW LEVEL SECURITY;
ALTER TABLE stock_transfer_lines FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON stock_transfer_lines;
CREATE POLICY tenant_isolation ON stock_transfer_lines
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
ALTER TABLE stock_transfer_events ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
CREATE INDEX IF NOT EXISTS ix_stock_transfer_events_tenant_id ON stock_transfer_events (tenant_id);
ALTER TABLE stock_transfer_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE stock_transfer_events FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON stock_transfer_events;
CREATE POLICY tenant_isolation ON stock_transfer_events
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
