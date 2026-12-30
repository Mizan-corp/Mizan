SET LOCAL lock_timeout = '3s';
-- The size picked when the shop was set up (framework/sizes.py, ADR-024 D3 and D8). Empty for every shop of today, and only ever shown.
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS size varchar(32);
