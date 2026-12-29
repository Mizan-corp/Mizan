-- A repair handed over without the invoice of its agreed price: why, who said so and when (parts.check_billed).
SET LOCAL lock_timeout = '3s';
ALTER TABLE repair_tickets ADD COLUMN IF NOT EXISTS unbilled_reason varchar(300);
ALTER TABLE repair_tickets ADD COLUMN IF NOT EXISTS unbilled_by_name varchar(128);
ALTER TABLE repair_tickets ADD COLUMN IF NOT EXISTS unbilled_at timestamptz;
