-- The id a device gave the shift opened on it. Sent again after its answer was lost, however much later, it is the same
-- shift (sales.local_id does this for a sale).
SET LOCAL lock_timeout = '3s';
ALTER TABLE shifts ADD COLUMN IF NOT EXISTS local_id uuid;
CREATE UNIQUE INDEX IF NOT EXISTS uq_shifts_device_id ON shifts (tenant_id, local_id) WHERE local_id IS NOT NULL;
