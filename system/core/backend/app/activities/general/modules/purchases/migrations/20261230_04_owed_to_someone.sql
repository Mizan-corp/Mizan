-- An amount owed to someone, made by a module (purchases/owed.py): which record it is for, once, and the
-- category and branch it is an expense of. Lines entered by hand keep all four empty.
SET LOCAL lock_timeout = '3s';
ALTER TABLE supplier_transactions ADD COLUMN IF NOT EXISTS from_module text;
ALTER TABLE supplier_transactions ADD COLUMN IF NOT EXISTS from_record uuid;
ALTER TABLE supplier_transactions ADD COLUMN IF NOT EXISTS category_id uuid REFERENCES financial_categories(id);
ALTER TABLE supplier_transactions ADD COLUMN IF NOT EXISTS warehouse_id uuid REFERENCES warehouses(id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_supplier_transactions_source ON supplier_transactions (tenant_id, from_module, from_record)
    WHERE from_module IS NOT NULL;
