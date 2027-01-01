-- A repair's price given from one of the shop's services: which one, and its own price then, for the invoice's line.
SET LOCAL lock_timeout = '3s';
ALTER TABLE repair_prices ADD COLUMN IF NOT EXISTS offering_id uuid;
ALTER TABLE repair_prices ADD COLUMN IF NOT EXISTS offering_price numeric(12, 2);
