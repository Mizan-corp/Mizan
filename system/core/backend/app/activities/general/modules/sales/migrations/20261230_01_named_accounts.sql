-- Money taken before a bill names the safe or bank account it went into, and needs no shift then; what is given back from
-- another place says which. One press may take several payments (100 cash and 62 by wallet): each has its line. No row changes.
SET LOCAL lock_timeout = '3s';

ALTER TABLE held_payments ADD COLUMN IF NOT EXISTS safe_id uuid REFERENCES safes(id);
ALTER TABLE held_payments ALTER COLUMN shift_id DROP NOT NULL;
ALTER TABLE held_payments DROP CONSTRAINT IF EXISTS ck_held_payments_one_place;
ALTER TABLE held_payments ADD CONSTRAINT ck_held_payments_one_place CHECK (method <> 'wallet' OR safe_id IS NULL);
ALTER TABLE held_payments DROP CONSTRAINT IF EXISTS ck_held_payments_somewhere;
ALTER TABLE held_payments ADD CONSTRAINT ck_held_payments_somewhere CHECK (shift_id IS NOT NULL OR safe_id IS NOT NULL OR wallet_id IS NOT NULL);

ALTER TABLE held_payments ADD COLUMN IF NOT EXISTS line smallint NOT NULL DEFAULT 0;
-- The same name on purpose: 20261229_04 run again finds it there, and doesn't try one payment for each press.
DROP INDEX IF EXISTS uq_held_payments_request;
CREATE UNIQUE INDEX uq_held_payments_request ON held_payments (tenant_id, request, line);

ALTER TABLE held_uses ADD COLUMN IF NOT EXISTS method varchar(16);
ALTER TABLE held_uses ADD COLUMN IF NOT EXISTS wallet_id uuid REFERENCES payment_wallets(id);
ALTER TABLE held_uses ADD COLUMN IF NOT EXISTS safe_id uuid REFERENCES safes(id);
ALTER TABLE held_uses DROP CONSTRAINT IF EXISTS ck_held_uses_elsewhere;
ALTER TABLE held_uses ADD CONSTRAINT ck_held_uses_elsewhere
    CHECK (method IS NULL AND wallet_id IS NULL AND safe_id IS NULL OR kind = 'back' AND method IS NOT NULL);
