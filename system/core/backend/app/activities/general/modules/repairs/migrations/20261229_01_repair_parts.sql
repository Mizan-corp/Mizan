-- The parts put on a repair ticket (parts.py). They leave the shelf then, and go on the repair's invoice.
SET LOCAL lock_timeout = '3s';
CREATE TABLE IF NOT EXISTS repair_parts (
    id uuid PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    ticket_id uuid NOT NULL REFERENCES repair_tickets(id) ON DELETE CASCADE,
    product_id uuid NOT NULL REFERENCES products(id),
    warehouse_id uuid NOT NULL REFERENCES warehouses(id),
    movement_id uuid REFERENCES stock_movements(id),
    name varchar(256) NOT NULL,
    name_en varchar(256),
    unit varchar(32),
    qty numeric(12, 3) NOT NULL,
    list_price numeric(12, 2) NOT NULL,
    price numeric(12, 2) NOT NULL,
    user_id uuid,
    user_name varchar(128),
    created_at timestamptz NOT NULL DEFAULT now(),
    removed_at timestamptz,
    removed_by_name varchar(128),
    CONSTRAINT ck_repair_parts_qty CHECK (qty > 0),
    CONSTRAINT ck_repair_parts_price CHECK (price >= 0 AND price <= list_price)
);
-- A new install made the model's table first, and lost this key when v169 replaced repair_tickets.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'repair_parts'::regclass
                   AND contype = 'f' AND confrelid = 'repair_tickets'::regclass) THEN
        ALTER TABLE repair_parts ADD CONSTRAINT repair_parts_ticket_id_fkey
            FOREIGN KEY (ticket_id) REFERENCES repair_tickets(id) ON DELETE CASCADE;
    END IF;
END $$;
ALTER TABLE repair_parts ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
CREATE INDEX IF NOT EXISTS ix_repair_parts_tenant_id ON repair_parts (tenant_id);
CREATE INDEX IF NOT EXISTS ix_repair_parts_ticket ON repair_parts (tenant_id, ticket_id);
ALTER TABLE repair_parts ENABLE ROW LEVEL SECURITY;
ALTER TABLE repair_parts FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON repair_parts;
CREATE POLICY tenant_isolation ON repair_parts
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
