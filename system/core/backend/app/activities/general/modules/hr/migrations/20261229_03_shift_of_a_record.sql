-- What a closing put on the cashier's pay names its shift, so a correction of that shift gives back what he was charged and
-- no more (pos/never_taken.py). An earlier one is its shift's by the text the closing wrote and the moment it was closed, or
-- by the late invoice it names. The log says how many were linked, by workspace.
SET LOCAL lock_timeout = '3s';
ALTER TABLE hr_advances ADD COLUMN IF NOT EXISTS shift_id uuid REFERENCES shifts(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS ix_hr_advances_shift_id ON hr_advances (shift_id) WHERE shift_id IS NOT NULL;
DO $$
DECLARE r record;
BEGIN
  FOR r IN
    WITH linked AS (
      UPDATE hr_advances a SET shift_id = s.id
        FROM shifts s JOIN hr_employees e ON e.tenant_id = s.tenant_id AND (e.user_id = s.cashier_id OR e.emp_code = CAST(s.cashier_id AS text))
       WHERE a.tenant_id = s.tenant_id AND a.employee_id = e.id AND a.shift_id IS NULL AND a.note LIKE 'فرق عجز/زيادة الدرج — وردية %'
         AND (a.created_at BETWEEN s.closed_at - interval '1 minute' AND s.closed_at + interval '1 minute'
              OR EXISTS (SELECT 1 FROM sales x WHERE x.tenant_id = s.tenant_id AND x.shift_id = s.id
                            AND a.note LIKE '%لوصول الفاتورة ' || x.invoice_number || ' بعد الإغلاق'))
      RETURNING a.tenant_id)
    SELECT t.slug, count(*) AS n FROM linked JOIN tenants t ON t.id = linked.tenant_id GROUP BY t.slug ORDER BY t.slug
  LOOP
    RAISE NOTICE '%: % pay records linked to their shift', r.slug, r.n;
  END LOOP;
END $$;
