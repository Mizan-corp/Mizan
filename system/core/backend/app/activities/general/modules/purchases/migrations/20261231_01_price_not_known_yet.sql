-- Goods that arrive before anyone knows their price (pricing.py). A price of NULL isn't known yet; 0 is goods that came for nothing.
SET LOCAL lock_timeout = '3s';
ALTER TABLE purchase_order_items ALTER COLUMN unit_cost DROP NOT NULL;
ALTER TABLE purchase_return_items ALTER COLUMN unit_cost DROP NOT NULL;
ALTER TABLE purchase_receipt_items ALTER COLUMN unit_cost DROP NOT NULL, ADD COLUMN IF NOT EXISTS sent_back numeric(12, 3) NOT NULL DEFAULT 0;
ALTER TABLE purchase_receipts
    ADD COLUMN IF NOT EXISTS prices_only boolean NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS held numeric(14, 2) NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS first_cost numeric(14, 2) NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS sold_cost_change numeric(14, 2) NOT NULL DEFAULT 0;
ALTER TABLE purchase_returns
    ADD COLUMN IF NOT EXISTS held numeric(14, 2) NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS first_cost numeric(14, 2) NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS ix_purchase_receipt_items_not_priced ON purchase_receipt_items (receipt_id) WHERE unit_cost IS NULL;
-- What an order still waits for at 0: the box started at 0 when nobody knew the price.
UPDATE purchase_order_items i SET unit_cost = NULL FROM purchase_orders o
 WHERE o.id = i.po_id AND i.unit_cost = 0 AND o.status IN ('draft', 'partial') AND COALESCE(i.qty_received, 0) < i.qty_ordered;
