-- A module makes a sale (services/record.py): which record it is the invoice of, who bought, the lines' notes and list prices,
-- and which line a return takes back.
SET LOCAL lock_timeout = '3s';
ALTER TABLE sales
    ADD COLUMN IF NOT EXISTS from_module varchar(64),
    ADD COLUMN IF NOT EXISTS from_record uuid,
    ADD COLUMN IF NOT EXISTS from_part varchar(64),
    ADD COLUMN IF NOT EXISTS from_live boolean NOT NULL DEFAULT true,
    ADD COLUMN IF NOT EXISTS buyer_name varchar(255),
    ADD COLUMN IF NOT EXISTS buyer_phone varchar(32),
    ADD COLUMN IF NOT EXISTS buyer_national_id varchar(32),
    ADD COLUMN IF NOT EXISTS over_credit_limit numeric(12, 2);
ALTER TABLE sales DROP CONSTRAINT IF EXISTS ck_sales_from;
ALTER TABLE sales ADD CONSTRAINT ck_sales_from CHECK (num_nonnulls(from_module, from_record, from_part) IN (0, 3));
CREATE UNIQUE INDEX IF NOT EXISTS uq_sales_from ON sales (tenant_id, from_module, from_record, from_part)
    WHERE from_module IS NOT NULL AND from_live;
ALTER TABLE sale_items
    ADD COLUMN IF NOT EXISTS note varchar(255),
    ADD COLUMN IF NOT EXISTS list_price numeric(12, 2),
    ADD COLUMN IF NOT EXISTS return_of_item_id uuid REFERENCES sale_items(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS ix_sale_items_return_of_item_id ON sale_items (return_of_item_id) WHERE return_of_item_id IS NOT NULL;

-- A device's id for a sale is one sale in the shop, whoever sends it. Two cashiers' sales with one id were two
-- sales: the later keeps everything but the id, which only a retry reads.
UPDATE sales s SET local_id = NULL
 WHERE local_id IS NOT NULL AND EXISTS (SELECT 1 FROM sales o WHERE o.tenant_id = s.tenant_id AND o.local_id = s.local_id
                                           AND (o.created_at, o.id) < (s.created_at, s.id));
DROP INDEX IF EXISTS uq_sales_local_id;
CREATE UNIQUE INDEX IF NOT EXISTS uq_sales_device_id ON sales (tenant_id, local_id) WHERE local_id IS NOT NULL;
