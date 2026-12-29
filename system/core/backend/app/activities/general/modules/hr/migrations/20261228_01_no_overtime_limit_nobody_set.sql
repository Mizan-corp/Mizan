-- "Lateness that cancels overtime" was 30 minutes on every employee nobody set it for: the column filled it
-- in. It starts empty now (lateness cancels no overtime), and the 30s go; any other number was typed by the
-- shop and stays. A shop that typed 30 itself can't be told apart. Approved months are frozen: untouched.
SET LOCAL lock_timeout = '3s';
ALTER TABLE hr_employees ALTER COLUMN max_lateness_before_overtime_cancellation DROP DEFAULT;
UPDATE hr_employees SET max_lateness_before_overtime_cancellation = NULL
 WHERE max_lateness_before_overtime_cancellation = 30;
