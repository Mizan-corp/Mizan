-- A return paid from another place than the sale's money went into (its safe is empty or stopped) keeps which payment it is a
-- refund of, so that the next return of the same sale knows what is left of each. Empty for every other row. No row changes.
SET LOCAL lock_timeout = '3s';

ALTER TABLE sale_payments ADD COLUMN IF NOT EXISTS of_method varchar(32);
ALTER TABLE sale_payments ADD COLUMN IF NOT EXISTS of_wallet_id uuid REFERENCES payment_wallets(id) ON DELETE SET NULL;
ALTER TABLE sale_payments ADD COLUMN IF NOT EXISTS of_safe_id uuid REFERENCES safes(id) ON DELETE SET NULL;
