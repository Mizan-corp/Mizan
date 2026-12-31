-- «المحل بيسجّل حضور الموظفين؟» is now the feature hr.attendance (ADR-024). A shop that answered it keeps its own answer in
-- the new place, "yes" as well as "no"; one that never did (no row, or an empty one) gets none and is still asked. No other migration writes a
-- shop's row: an update turns nothing on or off, and this one doesn't either. The old rows stay for one release: the
-- version before reads only them.
SET LOCAL lock_timeout = '3s';
INSERT INTO workspace_choices (tenant_id, name, place_id, value, source)
SELECT tenant_id, 'hr.attendance', tenant_id, CASE WHEN lower(btrim(value)) IN ('true', '1', 'yes') THEN 'on' ELSE 'off' END, 'hand'
  FROM hr_settings
 WHERE key = 'records_attendance' AND tenant_id IS NOT NULL AND value IS NOT NULL
ON CONFLICT DO NOTHING;
