SET LOCAL lock_timeout = '3s';
-- The discount on an order's bill: what it is, who gave it and when, the most he could give then (percent), and the
-- discount on the paper printed last.
ALTER TABLE restaurant_orders
    ADD COLUMN IF NOT EXISTS discount_kind varchar(8),
    ADD COLUMN IF NOT EXISTS discount_value numeric(12, 2),
    ADD COLUMN IF NOT EXISTS discount_limit numeric(5, 2),
    ADD COLUMN IF NOT EXISTS discount_by varchar(255),
    ADD COLUMN IF NOT EXISTS discount_at timestamptz,
    ADD COLUMN IF NOT EXISTS bill_discount varchar(24);
