-- A stopped cashier's sale, sent from their till by a manager (pos/stopped_till.py): who sent it.
SET LOCAL lock_timeout = '3s';
ALTER TABLE sales ADD COLUMN IF NOT EXISTS sent_by uuid REFERENCES users(id) ON DELETE SET NULL;
