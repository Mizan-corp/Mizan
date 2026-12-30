-- Goods that came in after they were sold (the stock was below zero): how many of a receipt's pieces those are, and the change in their
-- cost, which goes to the cost of goods sold that day. Negative on what goes back to the supplier. Empty on older movements.
-- And when a movement recorded without a cost took the first one its product got (services/stock.py first_costs).
SET LOCAL lock_timeout = '3s';
ALTER TABLE stock_movements ADD COLUMN IF NOT EXISTS already_sold numeric(12, 3), ADD COLUMN IF NOT EXISTS sold_cost_change numeric(14, 2),
    ADD COLUMN IF NOT EXISTS cost_found_at timestamptz;
