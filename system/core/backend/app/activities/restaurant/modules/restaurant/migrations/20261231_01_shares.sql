-- A table's bill paid by several people: who paid how much, and for which dishes. The money is held for the order (held_payments).
SET LOCAL lock_timeout = '3s';

CREATE TABLE IF NOT EXISTS restaurant_shares (
    id uuid PRIMARY KEY,
    order_id uuid NOT NULL REFERENCES restaurant_orders(id) ON DELETE CASCADE,
    number smallint NOT NULL,
    amount numeric(12, 2) NOT NULL,
    taken_at timestamptz NOT NULL DEFAULT now(),
    taken_by uuid REFERENCES users(id) ON DELETE SET NULL,
    back_at timestamptz,
    back_by uuid REFERENCES users(id) ON DELETE SET NULL,
    back_reason varchar(200),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    CONSTRAINT ck_restaurant_shares_amount CHECK (amount > 0)
);
CREATE INDEX IF NOT EXISTS ix_restaurant_shares_order_id ON restaurant_shares (order_id);

CREATE TABLE IF NOT EXISTS restaurant_share_lines (
    share_id uuid NOT NULL REFERENCES restaurant_shares(id) ON DELETE CASCADE,
    line_id uuid NOT NULL REFERENCES restaurant_order_lines(id) ON DELETE CASCADE,
    qty numeric(12, 3) NOT NULL,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    PRIMARY KEY (share_id, line_id),
    CONSTRAINT ck_restaurant_share_lines_qty CHECK (qty > 0)
);
CREATE INDEX IF NOT EXISTS ix_restaurant_share_lines_line_id ON restaurant_share_lines (line_id);

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['restaurant_shares', 'restaurant_share_lines'] LOOP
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
