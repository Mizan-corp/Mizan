-- A draft expense Mizan writes itself: what the correction of a customer's payment (its reversal) owes a cashier who left, and
-- his name (pos/never_taken.py). One of a correction waits or is paid at a time.
SET LOCAL lock_timeout = '3s';
ALTER TABLE expenses ADD COLUMN IF NOT EXISTS correction_id uuid REFERENCES customer_payments(id) ON DELETE SET NULL;
ALTER TABLE expenses ADD COLUMN IF NOT EXISTS owed_to text;
CREATE UNIQUE INDEX IF NOT EXISTS uq_expenses_correction ON expenses (tenant_id, correction_id) WHERE status IN ('draft', 'approved');
