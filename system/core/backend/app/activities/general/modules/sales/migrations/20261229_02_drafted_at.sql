-- A quotation or a draft was sold when it was confirmed, and kept the day it was written as its date: its money was in
-- that day's reports, and on the confirming day in the ledger, the drawer and the stock. Its date is now the day it was
-- confirmed, and the day it was written is its own column (services/sales.py, _sold_now). The audit log has the moment
-- each earlier one was confirmed. One that would leave a closed month or enter one stays as it is: what a closed month
-- says was sold doesn't change. The log says how many moved, by workspace.
SET LOCAL lock_timeout = '3s';
ALTER TABLE sales ADD COLUMN IF NOT EXISTS drafted_at timestamptz;
DO $$
DECLARE r record;
BEGIN
  FOR r IN
    WITH moved AS (
      UPDATE sales s SET drafted_at = s.created_at, created_at = a.at
        FROM (SELECT tenant_id, entity_id, min(created_at) AS at FROM audit_log
               WHERE (entity_type, action_type) IN (('quotation', 'confirm'), ('sale', 'confirm_draft'))
               GROUP BY tenant_id, entity_id) a
       WHERE s.tenant_id = a.tenant_id AND s.id = a.entity_id AND s.drafted_at IS NULL AND s.created_at < a.at
         AND (to_char(s.created_at AT TIME ZONE 'Africa/Cairo', 'YYYY-MM') = to_char(a.at AT TIME ZONE 'Africa/Cairo', 'YYYY-MM')
              OR NOT EXISTS (SELECT 1 FROM accounting_periods p
                              WHERE p.tenant_id = s.tenant_id AND p.status = 'closed'
                                AND p.month IN (to_char(s.created_at AT TIME ZONE 'Africa/Cairo', 'YYYY-MM'), to_char(a.at AT TIME ZONE 'Africa/Cairo', 'YYYY-MM'))))
      RETURNING s.tenant_id)
    SELECT t.slug, count(*) AS n FROM moved JOIN tenants t ON t.id = moved.tenant_id GROUP BY t.slug ORDER BY t.slug
  LOOP
    RAISE NOTICE '%: % sales moved to the day they were confirmed', r.slug, r.n;
  END LOOP;
END $$;
