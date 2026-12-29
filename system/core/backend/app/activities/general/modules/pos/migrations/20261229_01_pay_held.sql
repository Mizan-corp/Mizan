-- Closed while the cashier's till held, or could hold, sales not sent yet: the difference isn't known, so it is left on
-- the shift (pay_to_settle) and never put on their pay by itself.
SET LOCAL lock_timeout = '3s';
ALTER TABLE shifts ADD COLUMN IF NOT EXISTS pay_held boolean NOT NULL DEFAULT false;
