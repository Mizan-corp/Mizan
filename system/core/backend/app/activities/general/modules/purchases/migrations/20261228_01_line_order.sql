-- The place of a line on its purchase order. Empty on the orders from before: nobody recorded it.
SET LOCAL lock_timeout = '3s';
ALTER TABLE purchase_order_items ADD COLUMN IF NOT EXISTS line_no smallint;
