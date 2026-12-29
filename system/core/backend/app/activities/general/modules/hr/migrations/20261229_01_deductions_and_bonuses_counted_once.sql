-- A deduction or a bonus recorded after its month was approved (a till shortage at the end of a shift) counted in no
-- month; the next one takes it now, as it does an advance. What approved months already counted is linked to them: by
-- what each salary says it was calculated from, or, in months from before that was kept, whatever was recorded by the
-- approval. The rest was recorded after it, and is listed before the next month is approved.
UPDATE hr_advances a SET collected_in_period_id = p.id
FROM hr_payroll_periods p JOIN hr_payroll_entries e ON e.period_id = p.id
WHERE a.tenant_id = p.tenant_id AND a.employee_id = e.employee_id AND to_char(a.date, 'YYYY-MM') = p.month
  AND p.status IN ('approved', 'paid') AND a.collected_in_period_id IS NULL AND a.status <> 'cancelled'
  AND a.record_type IN ('مكافأة', 'bonus', 'خصم', 'deduction')
  AND CASE WHEN e.calculated_from IS NULL THEN a.created_at <= COALESCE(p.approved_at, p.paid_at, p.updated_at)
           ELSE EXISTS (SELECT 1 FROM jsonb_array_elements(e.calculated_from -> 'records') r WHERE r ->> 'id' = CAST(a.id AS text)) END;
