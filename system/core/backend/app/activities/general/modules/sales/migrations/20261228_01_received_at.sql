-- When a sale reached the server: later than created_at (when it was made) for one made at a till without a
-- connection (sales/services/sold_at.py). Sales from before keep NULL.
SET LOCAL lock_timeout = '3s';
ALTER TABLE sales ADD COLUMN IF NOT EXISTS received_at timestamptz;
