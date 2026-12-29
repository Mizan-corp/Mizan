-- An advance is linked to the month that collected it, and an entry keeps what it was calculated from.
SET LOCAL lock_timeout = '3s';
ALTER TABLE hr_advances ADD COLUMN IF NOT EXISTS collected_in_period_id uuid REFERENCES hr_payroll_periods(id);
ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS calculated_from jsonb;
-- An advance from an earlier month can be left out of the month being prepared, or was settled outside the payroll.
ALTER TABLE hr_advances ADD COLUMN IF NOT EXISTS settled_in_period_id uuid REFERENCES hr_payroll_periods(id);
ALTER TABLE hr_advances ADD COLUMN IF NOT EXISTS settled_reason text;
ALTER TABLE hr_payroll_periods ADD COLUMN IF NOT EXISTS left_out jsonb;

-- Months approved or paid before the link: each took its own month's advances, oldest first, up to what its entry
-- deducted. The rest were given after it was calculated; the next month collects them.
UPDATE hr_advances a SET collected_in_period_id = taken.period_id
FROM (
    SELECT adv.id, p.id AS period_id, e.advances,
           SUM(adv.amount) OVER (PARTITION BY p.id, adv.employee_id ORDER BY adv.created_at, adv.id) AS so_far
    FROM hr_payroll_periods p
    JOIN hr_payroll_entries e ON e.period_id = p.id
    JOIN hr_advances adv ON adv.tenant_id = p.tenant_id AND adv.employee_id = e.employee_id
     AND to_char(adv.date, 'YYYY-MM') = p.month AND adv.status <> 'cancelled'
     AND COALESCE(adv.record_type, '') NOT IN ('مكافأة', 'bonus', 'خصم', 'deduction')
    WHERE p.status IN ('approved', 'paid')
) taken
WHERE a.id = taken.id AND a.collected_in_period_id IS NULL AND taken.so_far <= taken.advances;
