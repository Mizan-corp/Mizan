-- The device's password is wiped when its ticket closes (private.py). This wipes it from the tickets that closed before that.
SET LOCAL lock_timeout = '3s';
UPDATE repair_tickets SET extra = extra - 'device_password'
WHERE extra ? 'device_password' AND (cancelled_at IS NOT NULL OR stage IN ('delivered', 'returned_unrepaired', 'cancelled'));
