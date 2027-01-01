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
