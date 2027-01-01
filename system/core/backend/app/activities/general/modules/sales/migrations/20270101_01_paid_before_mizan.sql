-- Money a customer paid before the shop had Mizan (method 'before'), on the day he did: it is owed to him and in no drawer, safe
-- or account here. Everything else still says where it went. No row changes.
SET LOCAL lock_timeout = '3s';

ALTER TABLE held_payments ADD COLUMN IF NOT EXISTS paid_on date;
ALTER TABLE held_payments DROP CONSTRAINT IF EXISTS ck_held_payments_somewhere;
ALTER TABLE held_payments ADD CONSTRAINT ck_held_payments_somewhere
    CHECK ((method = 'before') = (shift_id IS NULL AND safe_id IS NULL AND wallet_id IS NULL));
ALTER TABLE held_payments DROP CONSTRAINT IF EXISTS ck_held_payments_paid_on;
ALTER TABLE held_payments ADD CONSTRAINT ck_held_payments_paid_on CHECK ((method = 'before') = (paid_on IS NOT NULL));
