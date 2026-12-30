SET LOCAL lock_timeout = '3s';
-- How many times an order's bill was printed. Who and when is in the audit trail.
ALTER TABLE restaurant_orders ADD COLUMN IF NOT EXISTS bill_printed integer NOT NULL DEFAULT 0;
