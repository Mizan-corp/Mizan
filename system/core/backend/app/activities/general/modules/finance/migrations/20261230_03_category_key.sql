-- A category a module names itself keeps its key, so it is found again after the shop renames or stops it.
SET LOCAL lock_timeout = '3s';
ALTER TABLE financial_categories ADD COLUMN IF NOT EXISTS key text;
CREATE UNIQUE INDEX IF NOT EXISTS uq_financial_categories_key ON financial_categories (tenant_id, key) WHERE key IS NOT NULL;
