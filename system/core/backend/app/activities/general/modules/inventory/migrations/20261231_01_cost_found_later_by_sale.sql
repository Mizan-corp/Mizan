-- What a sale's goods took as their first cost, found after it (accounting/posting/sales.py): few rows have one, and they are looked up by sale.
SET LOCAL lock_timeout = '3s';
CREATE INDEX IF NOT EXISTS idx_stock_movements_cost_found ON stock_movements (sale_id) WHERE cost_found_at IS NOT NULL;
