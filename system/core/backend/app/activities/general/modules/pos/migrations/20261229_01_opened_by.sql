-- A shift a manager opened in a stopped cashier's name, for sales made after theirs was closed (stopped_till.py): who did.
SET LOCAL lock_timeout = '3s';
ALTER TABLE shifts ADD COLUMN IF NOT EXISTS opened_by uuid REFERENCES users(id) ON DELETE SET NULL;
