-- A line sold in the product's smaller unit (inventory/services/small_unit.py). No mark: in the product's own unit, as every line before.
SET LOCAL lock_timeout = '3s';
ALTER TABLE sale_items ADD COLUMN IF NOT EXISTS small boolean NOT NULL DEFAULT false;
