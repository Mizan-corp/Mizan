-- Stocktaking on several phones at once: which phones opened a count, what each still holds, and whether it
-- was approved without one. A typed number says what the person's other phones showed when it was typed, so
-- it replaces that phone's own count and never one it hadn't heard of.
SET LOCAL lock_timeout = '3s';
-- False for every stocktake started before this, and by the old code while this is deployed: phones may be counting it
-- that never said so, and its review says that instead of calling everyone finished.
ALTER TABLE stocktakes ADD COLUMN IF NOT EXISTS phones_known boolean NOT NULL DEFAULT false;
ALTER TABLE stocktake_entries ADD COLUMN IF NOT EXISTS device_id uuid;
ALTER TABLE stocktake_entries ADD COLUMN IF NOT EXISTS elsewhere numeric(12, 3);
-- 'gone': none left, said again of that product while a phone hadn't finished.
ALTER TABLE stocktake_lines DROP CONSTRAINT IF EXISTS stocktake_lines_decision_check;
ALTER TABLE stocktake_lines ADD CONSTRAINT stocktake_lines_decision_check CHECK (decision IN ('keep', 'skip', 'none', 'gone'));
CREATE TABLE IF NOT EXISTS stocktake_devices (
    stocktake_id uuid NOT NULL REFERENCES stocktakes(id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    device_id uuid NOT NULL,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    kind varchar(16) NOT NULL DEFAULT 'unknown',
    opened_at timestamptz NOT NULL DEFAULT now(),
    last_seen_at timestamptz NOT NULL DEFAULT now(),
    last_entry_at timestamptz,
    waiting integer NOT NULL DEFAULT 0,
    done_at timestamptz,
    left_out_at timestamptz,
    PRIMARY KEY (stocktake_id, user_id, device_id)
);
ALTER TABLE stocktake_devices ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
CREATE INDEX IF NOT EXISTS ix_stocktake_devices_tenant_id ON stocktake_devices (tenant_id);
ALTER TABLE stocktake_devices ENABLE ROW LEVEL SECURITY;
ALTER TABLE stocktake_devices FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON stocktake_devices;
CREATE POLICY tenant_isolation ON stocktake_devices
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
-- Whoever counted before phones had names: one unnamed phone each (service.UNNAMED), done if they said so.
INSERT INTO stocktake_devices (stocktake_id, user_id, device_id, tenant_id, opened_at, last_seen_at, last_entry_at, done_at)
SELECT stocktake_id, user_id, '00000000-0000-0000-0000-000000000000', tenant_id, joined_at, COALESCE(last_entry_at, joined_at), last_entry_at, done_at
  FROM stocktake_people ON CONFLICT DO NOTHING;
