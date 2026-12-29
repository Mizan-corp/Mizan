-- What a closing put on the cashier's pay names its shift, so a correction of that shift gives back what he was charged and
-- no more (pos/never_taken.py). A wrong link would pay the wrong money back, so an earlier one is linked only when exactly
-- one shift fits it, and it alone fits that shift: the same cashier, closed within a minute of it, on the day its text names,
-- and the amount that closing put on his pay. One made for a late invoice names it, and so its shift. The rest are left as
-- they are, and the correction says they are put right by hand. The log says how many of each, by workspace.
SET LOCAL lock_timeout = '3s';
ALTER TABLE hr_advances ADD COLUMN IF NOT EXISTS shift_id uuid REFERENCES shifts(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS ix_hr_advances_shift_id ON hr_advances (shift_id) WHERE shift_id IS NOT NULL;
DO $$
DECLARE r record;
BEGIN
  FOR r IN
    WITH drawer AS (
      SELECT a.id, a.tenant_id, a.created_at, a.note, e.user_id, e.emp_code, substring(a.note FROM ' لوصول الفاتورة (.+) بعد الإغلاق$') AS invoice,
             CASE WHEN a.record_type IN ('خصم', 'deduction') THEN -a.amount ELSE a.amount END AS signed
        FROM hr_advances a JOIN hr_employees e ON e.id = a.employee_id AND e.tenant_id = a.tenant_id
       WHERE a.shift_id IS NULL AND a.note LIKE 'فرق عجز/زيادة الدرج — وردية %'),
    late AS (
      SELECT d.id, d.signed, s.id AS shift_id
        FROM drawer d JOIN sales x ON x.tenant_id = d.tenant_id AND x.invoice_number = d.invoice
        JOIN shifts s ON s.id = x.shift_id AND s.tenant_id = d.tenant_id AND (s.cashier_id = d.user_id OR CAST(s.cashier_id AS text) = d.emp_code)),
    fits AS (
      SELECT d.id, s.id AS shift_id, d.note LIKE '% ' || to_char(s.started_at AT TIME ZONE 'UTC', 'YYYY-MM-DD') AS names_its_day,
             count(*) OVER (PARTITION BY d.id) AS shifts, count(*) OVER (PARTITION BY s.id) AS records
        FROM drawer d JOIN shifts s ON s.tenant_id = d.tenant_id AND (s.cashier_id = d.user_id OR CAST(s.cashier_id AS text) = d.emp_code)
             AND d.created_at BETWEEN s.closed_at - interval '1 minute' AND s.closed_at + interval '1 minute'
       WHERE d.invoice IS NULL AND s.counted_at IS NULL  -- counting it later charges nobody
         AND d.signed = s.difference - s.pay_to_settle - COALESCE((SELECT sum(l.signed) FROM late l WHERE l.shift_id = s.id), 0)),
    linked AS (
      UPDATE hr_advances a SET shift_id = f.shift_id
        FROM (SELECT id, shift_id FROM late UNION ALL SELECT id, shift_id FROM fits WHERE shifts = 1 AND records = 1 AND names_its_day) f
       WHERE a.id = f.id
      RETURNING a.id)
    SELECT t.slug, count(l.id) AS n, count(*) - count(l.id) AS rest
      FROM drawer d JOIN tenants t ON t.id = d.tenant_id LEFT JOIN linked l ON l.id = d.id GROUP BY t.slug ORDER BY t.slug
  LOOP
    RAISE NOTICE '%: % pay records linked to their shift, % left: no one shift fits them', r.slug, r.n, r.rest;
  END LOOP;
END $$;
