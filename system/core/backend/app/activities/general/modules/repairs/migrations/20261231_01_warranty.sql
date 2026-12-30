-- The warranty a shop gives on a repair (warranty.py): its length, and the last day it covers, set when the device is handed over.
-- Tickets from before have none: nobody promised one here.
SET LOCAL lock_timeout = '3s';
ALTER TABLE repair_tickets ADD COLUMN IF NOT EXISTS warranty_days smallint;
ALTER TABLE repair_tickets ADD COLUMN IF NOT EXISTS warranty_until date;
ALTER TABLE repair_tickets DROP CONSTRAINT IF EXISTS ck_repair_tickets_warranty;
ALTER TABLE repair_tickets ADD CONSTRAINT ck_repair_tickets_warranty
    CHECK (warranty_days BETWEEN 1 AND 3650 AND (warranty_until IS NULL OR warranty_days IS NOT NULL));
