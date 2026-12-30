-- The branch a safe, a bank account or a wallet belongs to (services/accounts.py). None: the whole company, as every one is until somebody says.
SET LOCAL lock_timeout = '3s';
ALTER TABLE safes ADD COLUMN IF NOT EXISTS warehouse_id uuid REFERENCES warehouses(id);
ALTER TABLE payment_wallets ADD COLUMN IF NOT EXISTS warehouse_id uuid REFERENCES warehouses(id);
CREATE INDEX IF NOT EXISTS ix_safes_warehouse_id ON safes (warehouse_id);
CREATE INDEX IF NOT EXISTS ix_payment_wallets_warehouse_id ON payment_wallets (warehouse_id);
