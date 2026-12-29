-- A drawer row says which payment before the bill it took or gave back (sales/services/held.py): sales makes that table in 04.
SET LOCAL lock_timeout = '3s';
ALTER TABLE drawer_transactions ADD COLUMN IF NOT EXISTS held_payment_id uuid REFERENCES held_payments(id);
CREATE INDEX IF NOT EXISTS ix_drawer_transactions_held_payment_id ON drawer_transactions (held_payment_id);
