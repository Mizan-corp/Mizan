-- An average of 0 means "no cost yet". Stock that all came for nothing has one next to it (services/stock.py, FREE), too small for four
-- decimal places. Dropping the limit rewrites nothing: only the column's description changes.
SET LOCAL lock_timeout = '3s';
ALTER TABLE products ALTER COLUMN avg_cost TYPE numeric;
