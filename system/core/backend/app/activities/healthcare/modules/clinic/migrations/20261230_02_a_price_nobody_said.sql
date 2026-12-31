-- Someone who walks in, or books the next visit, has no agreed price until someone says it. The fee stays 0 then, which also means free, so a mark says which.
-- An empty fee would say it alone, but the release before can't read one: its appointments page breaks on the first.
SET LOCAL lock_timeout = '3s';
ALTER TABLE clinic_appointments ADD COLUMN IF NOT EXISTS fee_not_said boolean NOT NULL DEFAULT false;
