SET LOCAL lock_timeout = '3s';
-- A restaurant's orders: what is on each, and what every station was asked to make.
CREATE TABLE IF NOT EXISTS restaurant_orders (
    id uuid PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    branch_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
    kind varchar(8) NOT NULL,
    table_id uuid REFERENCES restaurant_hall_tables(id) ON DELETE RESTRICT,
    day date NOT NULL,
    number integer NOT NULL,
    people smallint,
    call_out varchar(60),
    waiter_id uuid REFERENCES users(id) ON DELETE SET NULL,
    opened_at timestamptz NOT NULL DEFAULT now(),
    bill_asked_at timestamptz,
    handed_over_at timestamptz,
    paid_at timestamptz,
    cancelled_at timestamptz,
    closed_at timestamptz,
    CONSTRAINT uq_restaurant_orders_number UNIQUE (tenant_id, branch_id, day, number),
    CONSTRAINT ck_restaurant_orders_kind CHECK (kind IN ('table', 'takeaway', 'delivery')),
    CONSTRAINT ck_restaurant_orders_table CHECK ((kind = 'table') = (table_id IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS ix_restaurant_orders_open ON restaurant_orders (tenant_id, branch_id) WHERE closed_at IS NULL;
CREATE INDEX IF NOT EXISTS ix_restaurant_orders_table_id ON restaurant_orders (table_id);

CREATE TABLE IF NOT EXISTS restaurant_order_lines (
    id uuid PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    order_id uuid NOT NULL REFERENCES restaurant_orders(id) ON DELETE CASCADE,
    product_id uuid NOT NULL REFERENCES products(id) ON DELETE RESTRICT,
    name varchar(256) NOT NULL,
    name_en varchar(256),
    qty numeric(12, 3) NOT NULL,
    price numeric(12, 2) NOT NULL,
    note varchar(200),
    state varchar(10) NOT NULL,
    sent_at timestamptz NOT NULL DEFAULT now(),
    sent_by uuid REFERENCES users(id) ON DELETE SET NULL,
    position integer NOT NULL DEFAULT 0,
    cancelled_at timestamptz,
    cancelled_by uuid REFERENCES users(id) ON DELETE SET NULL,
    cancel_reason varchar(200),
    CONSTRAINT ck_restaurant_order_lines_state CHECK (state IN ('sent', 'ready', 'handed', 'cancelled')),
    CONSTRAINT ck_restaurant_order_lines_qty CHECK (qty > 0),
    CONSTRAINT ck_restaurant_order_lines_cancelled CHECK ((state = 'cancelled') = (cancelled_at IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS ix_restaurant_order_lines_order_id ON restaurant_order_lines (order_id);
CREATE INDEX IF NOT EXISTS ix_restaurant_order_lines_product_id ON restaurant_order_lines (product_id);

CREATE TABLE IF NOT EXISTS restaurant_order_line_options (
    line_id uuid NOT NULL REFERENCES restaurant_order_lines(id) ON DELETE CASCADE,
    option_id uuid NOT NULL REFERENCES restaurant_options(id) ON DELETE RESTRICT,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    name varchar(64) NOT NULL,
    name_en varchar(64),
    price numeric(12, 2) NOT NULL,
    position integer NOT NULL DEFAULT 0,
    PRIMARY KEY (line_id, option_id)
);
CREATE INDEX IF NOT EXISTS ix_restaurant_order_line_options_option_id ON restaurant_order_line_options (option_id);

CREATE TABLE IF NOT EXISTS restaurant_tickets (
    id uuid PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    order_id uuid NOT NULL REFERENCES restaurant_orders(id) ON DELETE CASCADE,
    station_id uuid NOT NULL REFERENCES restaurant_stations(id) ON DELETE RESTRICT,
    added boolean NOT NULL DEFAULT false,
    sent_at timestamptz NOT NULL DEFAULT now(),
    done_at timestamptz,
    done_by uuid REFERENCES users(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS ix_restaurant_tickets_order_id ON restaurant_tickets (order_id);
CREATE INDEX IF NOT EXISTS ix_restaurant_tickets_open ON restaurant_tickets (tenant_id, station_id) WHERE done_at IS NULL;

CREATE TABLE IF NOT EXISTS restaurant_ticket_lines (
    ticket_id uuid NOT NULL REFERENCES restaurant_tickets(id) ON DELETE CASCADE,
    line_id uuid NOT NULL REFERENCES restaurant_order_lines(id) ON DELETE CASCADE,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    PRIMARY KEY (ticket_id, line_id)
);
CREATE INDEX IF NOT EXISTS ix_restaurant_ticket_lines_line_id ON restaurant_ticket_lines (line_id);

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['restaurant_orders', 'restaurant_order_lines', 'restaurant_order_line_options', 'restaurant_tickets',
                             'restaurant_ticket_lines'] LOOP
        EXECUTE format('CREATE INDEX IF NOT EXISTS %I ON %I (tenant_id)', 'ix_' || t || '_tenant_id', t);
        EXECUTE format('ALTER TABLE %I ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid', t);
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid '
                       'OR current_setting(''app.bypass'', true) = ''on'') WITH CHECK (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid '
                       'OR current_setting(''app.bypass'', true) = ''on'')', t);
    END LOOP;
END $$;

-- Whoever saw the old kitchen screen by a role of the shop's own sees the new one. (Standard roles are written from their module's manifest.)
UPDATE sys_roles SET grants = grants || '["restaurant:kitchen"]'::jsonb
 WHERE grants @> '["kitchen_display:orders"]'::jsonb AND NOT grants @> '["restaurant:kitchen"]'::jsonb;
UPDATE users SET permissions = permissions || '["restaurant:kitchen"]'::jsonb
 WHERE jsonb_typeof(permissions) = 'array' AND permissions @> '["kitchen_display:orders"]'::jsonb AND NOT permissions @> '["restaurant:kitchen"]'::jsonb;
