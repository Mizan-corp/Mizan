-- Which branch an employee works in, and from which day (none: from the start). Attendance follows it by the day, so a day stays with
-- the branch they were in then. No branch: only who reaches every branch sees their days.
SET LOCAL lock_timeout = '3s';
CREATE TABLE IF NOT EXISTS hr_employee_branches (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    employee_id uuid NOT NULL REFERENCES hr_employees(id) ON DELETE CASCADE,
    warehouse_id uuid REFERENCES warehouses(id) ON DELETE SET NULL,
    from_day date,
    set_by uuid REFERENCES users(id) ON DELETE SET NULL,
    set_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE hr_employee_branches ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
CREATE INDEX IF NOT EXISTS ix_hr_employee_branches_tenant_id ON hr_employee_branches (tenant_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_hr_employee_branches_day ON hr_employee_branches (tenant_id, employee_id, from_day);
CREATE UNIQUE INDEX IF NOT EXISTS uq_hr_employee_branches_start ON hr_employee_branches (tenant_id, employee_id) WHERE from_day IS NULL;
ALTER TABLE hr_employee_branches ENABLE ROW LEVEL SECURITY;
ALTER TABLE hr_employee_branches FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON hr_employee_branches;
CREATE POLICY tenant_isolation ON hr_employee_branches
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');

-- In a shop of more than one branch, an employee whose own sign-in works in exactly one is in that one.
INSERT INTO hr_employee_branches (tenant_id, employee_id, warehouse_id)
SELECT e.tenant_id, e.id, (array_agg(w.id))[1]
  FROM hr_employees e
  JOIN users u ON u.id = e.user_id AND u.tenant_id = e.tenant_id AND NOT u.all_branches AND u.owner_account_id IS NULL
  JOIN user_warehouses uw ON uw.user_id = u.id
  JOIN warehouses w ON w.id = uw.warehouse_id AND w.tenant_id = e.tenant_id
 WHERE (SELECT count(*) FROM warehouses p WHERE p.tenant_id = e.tenant_id) > 1
   AND NOT EXISTS (SELECT 1 FROM hr_employee_branches b WHERE b.employee_id = e.id)
 GROUP BY e.tenant_id, e.id HAVING count(*) = 1;

-- «الحضور والإجازات» was part of «الموظفين ومرتباتهم»: whoever holds that keeps it.
UPDATE sys_roles SET grants = grants || '["attendance"]'::jsonb
 WHERE jsonb_typeof(grants) = 'array' AND grants @> '["payroll"]'::jsonb AND NOT grants @> '["attendance"]'::jsonb;
UPDATE users SET permissions = permissions || '["attendance"]'::jsonb
 WHERE jsonb_typeof(permissions) = 'array' AND permissions @> '["payroll"]'::jsonb AND NOT permissions @> '["attendance"]'::jsonb;
