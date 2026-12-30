-- A product that is also sold by a smaller unit (services/small_unit.py): how many of it a box holds, its name, and its price
-- when it isn't the box's shared out. With per_unit the product's stock is in the small unit.
SET LOCAL lock_timeout = '3s';
ALTER TABLE products ADD COLUMN IF NOT EXISTS small_unit varchar(32);
ALTER TABLE products ADD COLUMN IF NOT EXISTS per_unit smallint;
ALTER TABLE products ADD COLUMN IF NOT EXISTS small_price numeric(12, 2);
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'products'::regclass AND conname = 'ck_products_small_unit') THEN
        ALTER TABLE products ADD CONSTRAINT ck_products_small_unit CHECK (
            (per_unit IS NULL) = (small_unit IS NULL) AND (per_unit IS NULL OR per_unit BETWEEN 2 AND 1000)
            AND (small_price IS NULL OR per_unit IS NOT NULL AND small_price >= 0)) NOT VALID;
    END IF;
END $$;
-- What all the shop's stock of such a product cost, in money (the average can't be split to the piastre). One row a product.
CREATE TABLE IF NOT EXISTS product_values (
    product_id uuid PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    value numeric(14, 2) NOT NULL DEFAULT 0
);
ALTER TABLE product_values ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
CREATE INDEX IF NOT EXISTS ix_product_values_tenant_id ON product_values (tenant_id);
ALTER TABLE product_values ENABLE ROW LEVEL SECURITY;
ALTER TABLE product_values FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON product_values;
CREATE POLICY tenant_isolation ON product_values
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
