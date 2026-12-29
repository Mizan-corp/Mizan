-- A branch may have an address and a phone of its own: its invoices and receipts are headed with them
-- instead of the shop's.
SET LOCAL lock_timeout = '3s';
ALTER TABLE warehouses ADD COLUMN IF NOT EXISTS address varchar(300) NOT NULL DEFAULT '';
ALTER TABLE warehouses ADD COLUMN IF NOT EXISTS phone varchar(40) NOT NULL DEFAULT '';
