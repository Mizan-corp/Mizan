-- The earliest a count can have been made, when its device's clock changed and nobody can say exactly (#798).
-- Empty: `counted_at` is when it was made.
SET LOCAL lock_timeout = '3s';

ALTER TABLE stocktake_entries ADD COLUMN IF NOT EXISTS counted_from timestamptz;
