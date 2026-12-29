-- Stocktaking (inventory/stocktake): people count a branch together on their phones and the owner approves.
-- Entries are only ever added; the device makes their id, so one sent twice is kept once.
SET LOCAL lock_timeout = '3s';
CREATE TABLE IF NOT EXISTS stocktakes (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    number integer NOT NULL,
    warehouse_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
    scope varchar(16) NOT NULL,
    category_id uuid REFERENCES categories(id) ON DELETE SET NULL,
    shelf varchar(32),
    show_recorded boolean NOT NULL DEFAULT false,
    status varchar(16) NOT NULL DEFAULT 'open',
    started_by uuid REFERENCES users(id) ON DELETE SET NULL,
    started_at timestamptz NOT NULL DEFAULT now(),
    closed_by uuid REFERENCES users(id) ON DELETE SET NULL,
    closed_at timestamptz,
    not_counted integer,
    CONSTRAINT stocktakes_status_check CHECK (status IN ('open', 'approved', 'cancelled')),
    CONSTRAINT stocktakes_scope_check CHECK (scope IN ('all', 'category', 'shelf', 'uncounted'))
);
ALTER TABLE stocktakes ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
CREATE INDEX IF NOT EXISTS ix_stocktakes_tenant_id ON stocktakes (tenant_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_stocktakes_number ON stocktakes (tenant_id, number);
CREATE UNIQUE INDEX IF NOT EXISTS uq_stocktakes_open ON stocktakes (tenant_id, warehouse_id) WHERE status = 'open';
ALTER TABLE stocktakes ENABLE ROW LEVEL SECURITY;
ALTER TABLE stocktakes FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON stocktakes;
CREATE POLICY tenant_isolation ON stocktakes
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
CREATE TABLE IF NOT EXISTS stocktake_entries (
    stocktake_id uuid NOT NULL REFERENCES stocktakes(id) ON DELETE CASCADE,
    id uuid NOT NULL,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    product_id uuid NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    op varchar(3) NOT NULL,
    qty numeric(12, 3) NOT NULL,
    round smallint NOT NULL DEFAULT 0,
    counted_at timestamptz NOT NULL,
    received_at timestamptz NOT NULL DEFAULT now(),
    late boolean NOT NULL DEFAULT false,
    PRIMARY KEY (stocktake_id, id),
    CONSTRAINT stocktake_entries_op_check CHECK (op IN ('add', 'set'))
);
ALTER TABLE stocktake_entries ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
CREATE INDEX IF NOT EXISTS ix_stocktake_entries_tenant_id ON stocktake_entries (tenant_id);
CREATE INDEX IF NOT EXISTS ix_stocktake_entries_product ON stocktake_entries (stocktake_id, product_id);
ALTER TABLE stocktake_entries ENABLE ROW LEVEL SECURITY;
ALTER TABLE stocktake_entries FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON stocktake_entries;
CREATE POLICY tenant_isolation ON stocktake_entries
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
CREATE TABLE IF NOT EXISTS stocktake_lines (
    stocktake_id uuid NOT NULL REFERENCES stocktakes(id) ON DELETE CASCADE,
    product_id uuid NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    round smallint NOT NULL DEFAULT 0,
    decision varchar(8),
    first boolean,
    counted numeric(12, 3),
    expected numeric(12, 3),
    difference numeric(12, 3),
    on_hand numeric(12, 3),
    unit_cost numeric(12, 2),
    PRIMARY KEY (stocktake_id, product_id),
    CONSTRAINT stocktake_lines_decision_check CHECK (decision IN ('keep', 'skip', 'none')),
    CONSTRAINT stocktake_lines_first_check CHECK (first IS NOT TRUE OR (expected IS NULL AND difference IS NULL))
);
ALTER TABLE stocktake_lines ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
CREATE INDEX IF NOT EXISTS ix_stocktake_lines_tenant_id ON stocktake_lines (tenant_id);
ALTER TABLE stocktake_lines ENABLE ROW LEVEL SECURITY;
ALTER TABLE stocktake_lines FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON stocktake_lines;
CREATE POLICY tenant_isolation ON stocktake_lines
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
CREATE TABLE IF NOT EXISTS stocktake_people (
    stocktake_id uuid NOT NULL REFERENCES stocktakes(id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    joined_at timestamptz NOT NULL DEFAULT now(),
    last_entry_at timestamptz,
    done_at timestamptz,
    PRIMARY KEY (stocktake_id, user_id)
);
ALTER TABLE stocktake_people ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
CREATE INDEX IF NOT EXISTS ix_stocktake_people_tenant_id ON stocktake_people (tenant_id);
ALTER TABLE stocktake_people ENABLE ROW LEVEL SECURITY;
ALTER TABLE stocktake_people FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON stocktake_people;
CREATE POLICY tenant_isolation ON stocktake_people
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
CREATE TABLE IF NOT EXISTS stocktake_products (
    stocktake_id uuid NOT NULL REFERENCES stocktakes(id) ON DELETE CASCADE,
    client_id uuid NOT NULL,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    product_id uuid NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    user_id uuid REFERENCES users(id) ON DELETE SET NULL,
    PRIMARY KEY (stocktake_id, client_id)
);
ALTER TABLE stocktake_products ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
CREATE INDEX IF NOT EXISTS ix_stocktake_products_tenant_id ON stocktake_products (tenant_id);
ALTER TABLE stocktake_products ENABLE ROW LEVEL SECURITY;
ALTER TABLE stocktake_products FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON stocktake_products;
CREATE POLICY tenant_isolation ON stocktake_products
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
-- A role the shop made or changed gets nothing it couldn't already do: one with `inventory` could correct stock
-- by hand, so it may count. Approving a count is never added.
UPDATE sys_roles SET grants = grants || '["inventory:count"]'::jsonb
 WHERE tenant_id IS NOT NULL AND grants @> '["inventory"]'::jsonb AND NOT grants @> '["inventory:count"]'::jsonb;
