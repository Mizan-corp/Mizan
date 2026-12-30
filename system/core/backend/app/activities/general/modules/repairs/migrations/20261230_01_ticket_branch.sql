-- The branch a repair ticket's device is in (branch.py). A ticket from before takes it from its live invoice, from its parts
-- when they all left one branch, or from a shop that has only ever had one; else it has none, and every branch sees it.
SET LOCAL lock_timeout = '3s';
ALTER TABLE repair_tickets ADD COLUMN IF NOT EXISTS warehouse_id uuid REFERENCES warehouses(id);
CREATE INDEX IF NOT EXISTS ix_repair_tickets_tenant_branch ON repair_tickets (tenant_id, warehouse_id);
UPDATE repair_tickets t SET warehouse_id = COALESCE(
    (SELECT (array_agg(s.warehouse_id))[1] FROM sales s WHERE s.tenant_id = t.tenant_id AND s.from_module = 'repairs'
        AND s.from_record = t.id AND s.from_live HAVING count(DISTINCT s.warehouse_id) = 1),
    (SELECT (array_agg(p.warehouse_id))[1] FROM repair_parts p WHERE p.tenant_id = t.tenant_id AND p.ticket_id = t.id
        AND p.removed_at IS NULL HAVING count(DISTINCT p.warehouse_id) = 1),
    (SELECT (array_agg(w.id))[1] FROM warehouses w WHERE w.tenant_id = t.tenant_id HAVING count(*) = 1))
 WHERE t.warehouse_id IS NULL;
