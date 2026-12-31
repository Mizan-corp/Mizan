-- Days the shop says it entered in the books itself (#794): what was recorded on them by then isn't offered for posting.
SET LOCAL lock_timeout = '3s';
CREATE TABLE IF NOT EXISTS acc_days_by_hand (
    id uuid PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    day date NOT NULL,
    said_by uuid,
    said_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE acc_days_by_hand ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
CREATE INDEX IF NOT EXISTS ix_acc_days_by_hand_tenant_id ON acc_days_by_hand (tenant_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_acc_days_by_hand ON acc_days_by_hand (tenant_id, day);
ALTER TABLE acc_days_by_hand ENABLE ROW LEVEL SECURITY;
ALTER TABLE acc_days_by_hand FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON acc_days_by_hand;
CREATE POLICY tenant_isolation ON acc_days_by_hand
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
