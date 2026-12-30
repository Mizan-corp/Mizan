-- A device that came back (returns.py): the ticket it was handed over on before, and whether its warranty covered it on the day it
-- came back, kept so that a later correction of that warranty doesn't rewrite it.
SET LOCAL lock_timeout = '3s';
ALTER TABLE repair_tickets ADD COLUMN IF NOT EXISTS returned_from uuid REFERENCES repair_tickets(id) ON DELETE SET NULL;
ALTER TABLE repair_tickets ADD COLUMN IF NOT EXISTS returned_covered boolean;
CREATE INDEX IF NOT EXISTS ix_repair_tickets_returned_from ON repair_tickets (tenant_id, returned_from) WHERE returned_from IS NOT NULL;
