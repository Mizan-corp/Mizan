-- What a repair ticket's price is for: the repair, or the inspection alone when nothing is repaired (prices.py). Every price
-- given before is a repair's. `inspection_amount`: how much of a repair's price is an inspection the customer had agreed to:
-- 0 when the shop took it off, NULL when there was none. A constant default, so no row is rewritten.
SET LOCAL lock_timeout = '3s';
ALTER TABLE repair_prices ADD COLUMN IF NOT EXISTS purpose varchar(12) NOT NULL DEFAULT 'repair';
ALTER TABLE repair_prices ADD COLUMN IF NOT EXISTS inspection_amount numeric(12, 2);
ALTER TABLE repair_prices DROP CONSTRAINT IF EXISTS ck_repair_prices_purpose;
ALTER TABLE repair_prices ADD CONSTRAINT ck_repair_prices_purpose CHECK (purpose IN ('repair', 'inspection'));
ALTER TABLE repair_prices DROP CONSTRAINT IF EXISTS ck_repair_prices_inspection;
ALTER TABLE repair_prices ADD CONSTRAINT ck_repair_prices_inspection
    CHECK (inspection_amount IS NULL OR (purpose = 'repair' AND inspection_amount >= 0 AND inspection_amount < amount));
