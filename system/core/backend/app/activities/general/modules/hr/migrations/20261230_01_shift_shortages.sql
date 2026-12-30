-- What was decided about each shift's shortage: how much of it comes off its cashier's pay, who said so, and in which
-- month. The shortage itself stays the shift's (pos): one with no row here waits for a decision.
SET LOCAL lock_timeout = '3s';
CREATE TABLE IF NOT EXISTS hr_shift_shortages (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    shift_id uuid NOT NULL REFERENCES shifts(id) ON DELETE CASCADE,
    employee_id uuid NOT NULL REFERENCES hr_employees(id) ON DELETE CASCADE,
    period_id uuid REFERENCES hr_payroll_periods(id) ON DELETE CASCADE,
    advance_id uuid REFERENCES hr_advances(id) ON DELETE SET NULL,
    shortage numeric(12, 2) NOT NULL,
    deducted numeric(12, 2) NOT NULL,
    uncovered numeric(12, 2) NOT NULL DEFAULT 0,
    asks_again boolean NOT NULL DEFAULT false,
    shift_on date NOT NULL,
    shift_at varchar(5),
    branch varchar(128),
    decided_by uuid REFERENCES users(id) ON DELETE SET NULL,
    decided_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE hr_shift_shortages ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
CREATE INDEX IF NOT EXISTS ix_hr_shift_shortages_tenant_id ON hr_shift_shortages (tenant_id);
CREATE INDEX IF NOT EXISTS ix_hr_shift_shortages_shift_id ON hr_shift_shortages (shift_id);
CREATE INDEX IF NOT EXISTS ix_hr_shift_shortages_advance_id ON hr_shift_shortages (advance_id) WHERE advance_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_hr_shift_shortages_period ON hr_shift_shortages (tenant_id, shift_id, period_id) WHERE period_id IS NOT NULL;
ALTER TABLE hr_shift_shortages ENABLE ROW LEVEL SECURITY;
ALTER TABLE hr_shift_shortages FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON hr_shift_shortages;
CREATE POLICY tenant_isolation ON hr_shift_shortages
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
-- From which day the shifts of an employee's account count: set with the account. Linking someone never brings years of old shortages.
ALTER TABLE hr_employees ADD COLUMN IF NOT EXISTS drawer_from date;
