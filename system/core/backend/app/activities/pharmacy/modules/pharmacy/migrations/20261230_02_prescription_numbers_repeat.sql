-- A prescription's number is the doctor's own, from his pad: two doctors have a "1", and neither sale is refused.
SET LOCAL lock_timeout = '3s';
ALTER TABLE pharmacy_prescriptions DROP CONSTRAINT IF EXISTS uq_pharmacy_prescriptions_rx_number;
