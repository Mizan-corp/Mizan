-- Somebody who holds the shop's cash (services/safes.py `hold`): a safe of type 'person', one for each, named after them.
SET LOCAL lock_timeout = '3s';
ALTER TABLE safes ADD COLUMN IF NOT EXISTS holder_id uuid REFERENCES users(id) ON DELETE SET NULL;
ALTER TABLE safes DROP CONSTRAINT IF EXISTS safes_safe_type_check;
ALTER TABLE safes ADD CONSTRAINT safes_safe_type_check CHECK (safe_type IN ('permanent', 'temporary', 'bank', 'person'));
CREATE UNIQUE INDEX IF NOT EXISTS uq_safes_holder ON safes (tenant_id, holder_id) WHERE holder_id IS NOT NULL;
