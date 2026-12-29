-- Whether the note on a salary changed by hand is printed on the payslip. No for those already written: whoever wrote
-- them wasn't told the employee would read them.
SET LOCAL lock_timeout = '3s';
ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS notes_on_slip boolean NOT NULL DEFAULT false;
