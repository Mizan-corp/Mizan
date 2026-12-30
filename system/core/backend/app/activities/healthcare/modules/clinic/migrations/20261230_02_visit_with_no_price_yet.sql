-- Someone who walks in, or books the next visit, has no agreed price until someone says it. Zero means free, so it can't stand for that.
SET LOCAL lock_timeout = '3s';
ALTER TABLE clinic_appointments ALTER COLUMN consultation_fee DROP NOT NULL;
