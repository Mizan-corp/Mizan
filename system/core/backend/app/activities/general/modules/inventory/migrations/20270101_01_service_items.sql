-- The item a service of the shop is sold as (services/service_items.py): which service it follows, and whether its
-- price is where the service starts from. Every product of today follows none.
SET LOCAL lock_timeout = '3s';
ALTER TABLE products ADD COLUMN IF NOT EXISTS offering_id uuid;
ALTER TABLE products ADD COLUMN IF NOT EXISTS price_from boolean NOT NULL DEFAULT false;
CREATE UNIQUE INDEX IF NOT EXISTS uq_products_offering ON products (tenant_id, offering_id) WHERE offering_id IS NOT NULL;
