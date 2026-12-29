-- till_seen_at: when the till of an open shift last asked the server for its products, for whoever closes the
-- shift from another device. pay_to_settle: what a sale that arrived after the closing took from pay already
-- approved or paid (pos/recount.py).
SET LOCAL lock_timeout = '3s';
ALTER TABLE shifts ADD COLUMN IF NOT EXISTS till_seen_at timestamptz;
ALTER TABLE shifts ADD COLUMN IF NOT EXISTS pay_to_settle numeric(12, 2) NOT NULL DEFAULT 0;
