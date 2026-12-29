-- The last day a stopped employee worked: their last month is paid up to it. Empty for those already
-- stopped: nobody knows it, and their months stay as they were.
SET LOCAL lock_timeout = '3s';
ALTER TABLE hr_employees ADD COLUMN IF NOT EXISTS left_on date;
