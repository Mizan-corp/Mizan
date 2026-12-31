-- The unit a line of the controlled register counts in, when it isn't the medicine's own (a strip out of a box).
SET LOCAL lock_timeout = '3s';
ALTER TABLE pharmacy_controlled_logs ADD COLUMN IF NOT EXISTS unit varchar(32);
