-- Money taken for a record that has no sale yet, and what became of it (services/held.py).
SET LOCAL lock_timeout = '3s';
CREATE TABLE IF NOT EXISTS held_payments (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    module varchar(64) NOT NULL,
    record uuid NOT NULL,
    request uuid NOT NULL,
    amount numeric(14, 2) NOT NULL,
    method varchar(16) NOT NULL,
    wallet_id uuid REFERENCES payment_wallets(id),
    warehouse_id uuid NOT NULL REFERENCES warehouses(id),
    shift_id uuid NOT NULL REFERENCES shifts(id),
    customer_id uuid REFERENCES customers(id) ON DELETE SET NULL,
    name varchar(200),
    phone varchar(32),
    label text NOT NULL,
    replaces_id uuid REFERENCES held_payments(id),
    created_by uuid REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    cancelled_at timestamptz,
    cancelled_by uuid REFERENCES users(id),
    cancel_reason text,
    CONSTRAINT ck_held_payments_amount CHECK (amount > 0),
    CONSTRAINT ck_held_payments_wallet CHECK ((method = 'wallet') = (wallet_id IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_held_payments_request ON held_payments (tenant_id, request);
CREATE INDEX IF NOT EXISTS ix_held_payments_record ON held_payments (tenant_id, module, record);
CREATE INDEX IF NOT EXISTS ix_held_payments_tenant_id ON held_payments (tenant_id);
CREATE INDEX IF NOT EXISTS ix_held_payments_shift_id ON held_payments (shift_id);
CREATE INDEX IF NOT EXISTS ix_held_payments_customer_id ON held_payments (customer_id);

CREATE TABLE IF NOT EXISTS held_uses (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    payment_id uuid NOT NULL REFERENCES held_payments(id),
    kind varchar(16) NOT NULL,
    amount numeric(14, 2) NOT NULL,
    request uuid,
    sale_id uuid REFERENCES sales(id),
    customer_payment_id uuid REFERENCES customer_payments(id),
    warehouse_id uuid REFERENCES warehouses(id),
    shift_id uuid REFERENCES shifts(id),
    reason text,
    created_by uuid REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_held_uses_kind CHECK (kind IN ('back', 'account', 'sale')),
    CONSTRAINT ck_held_uses_amount CHECK (amount > 0 OR (kind = 'sale' AND amount < 0))
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_held_uses_request ON held_uses (tenant_id, payment_id, request) WHERE request IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_held_uses_tenant_id ON held_uses (tenant_id);
CREATE INDEX IF NOT EXISTS ix_held_uses_payment_id ON held_uses (payment_id);
CREATE INDEX IF NOT EXISTS ix_held_uses_sale_id ON held_uses (sale_id);
CREATE INDEX IF NOT EXISTS ix_held_uses_shift_id ON held_uses (shift_id);

ALTER TABLE held_payments ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
ALTER TABLE held_payments ENABLE ROW LEVEL SECURITY;
ALTER TABLE held_payments FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON held_payments;
CREATE POLICY tenant_isolation ON held_payments
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
ALTER TABLE held_uses ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
ALTER TABLE held_uses ENABLE ROW LEVEL SECURITY;
ALTER TABLE held_uses FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON held_uses;
CREATE POLICY tenant_isolation ON held_uses
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
