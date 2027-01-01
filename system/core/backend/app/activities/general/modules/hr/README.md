# Human Resources & Payroll

سجلات الموظفين، مسيرات الرواتب الشهرية، الحضور والانصراف، والسلف والخصومات.

Module id `hr` (general, business). Depends on `core` and `finance`; posts to the ledger through
events the `accounting` module listens to (ADR-014). Routes keep their historical prefix `/hr`.

## Who can do what

| Permission | Grants | Standard roles |
|---|---|---|
| `attendance` | the days people attended or took off: read, record, bring in from the device's file, and the month's report. It follows the branches and shows no pay | admin, manager, accountant |
| `payroll` | everything that shows or changes pay: employees, shifts, settings, advances, payroll entries, calculate and submit a month, the salaries' reports. The whole company's: it needs «كل الفروع» | admin, manager, accountant |
| `payroll:approve` | approve a month, reopen an approved month | admin, manager |
| `payroll:pay` | pay an approved month | admin, manager, accountant |

A cashier (or anyone without `payroll` or `attendance`) gets 403 on every `/hr` read. `GET /hr/employees` is also
open to `accounting:view` / `accounting:journal` (picking an employee as a journal line's party),
with names only, no pay. Reports open in a browser tab with a print token of a `payroll` holder, or `attendance` for its own.

## A branch's attendance (`services/employee_branches.py`)

An employee works in one branch or in none (`hr_employee_branches`: each branch with the day it started, none for the start). It is
asked on their form in a shop of more than one; the migration gave it to whoever's own account works in exactly one. Until it is
set, only who reaches every branch sees their days, and a line over the employees' list counts them.

- **A day belongs to the branch the employee was in on it**, so an attendance row names none: the list, the file and the report ask
  `on_day`. After a move the old branch's manager still reads and corrects the days before it. The salary counts the whole month.
- **Nobody who works in some branches only writes their own days**, by hand or by a file: another manager of the branch does, or who
  has «كل الفروع».
- **Somebody of another branch doesn't exist** (404); one who was theirs on other days is a 403 that says so. A file's days of other
  branches' people are counted in `not_yours` and never named.
- `GET /hr/attendance/choices` is what the page chooses from: name, code, job and shift, never the pay.
- Without `payroll`, `/hr` is one page, «الحضور والإجازات». With attendance off it isn't in the menu.
- The shifts, the attendance rules and approving a month are the company's (`payroll`). A month that is approved is only read, for
  everybody (`closed`).

## The month (`hr_payroll_periods`)

`draft` → `review` (submit) → `approved` → `paid`; an approved month can be reopened to `draft`, a
paid one never.

- Every change to a month takes its period row `FOR UPDATE`: calculate, entry edits, submit,
  approve, pay, reopen. A calculation can't race an approval.
- **Approved or paid = closed.** Its entries (`PUT /hr/payroll/{id}` → 409), attendance (manual
  save → 409; CSV rows of that month are skipped and listed) and advances/deductions/bonuses (add or
  cancel → 409) can't change until the month is reopened. Writers lock the period `FOR SHARE`, so
  the month can't be approved under them.
- The salaries' expense is dated the month's first day. Approved after that month's books closed, it is
  an expense of today; its title names the month either way (`expense_title`), and the page says so before
  the approval. When its expense is in a closed month, an approved month isn't reopened: the difference is
  corrected in the next month's salaries.
- Approve records the salaries as one approved expense (`payment_method = 'payroll'`) and the
  period's `approved_amount`, and posts `payroll.approved`. Pay moves exactly `approved_amount` out of
  the chosen safe or wallet (refused with 409 if the entries no longer add up to it) and leaves the
  expense's amount alone; it posts `payroll.paid`. Reopen cancels the expense and posts
  `payroll.reopened` (the approval is reversed). A month whose nets are all zero but whose salaries
  were earned (an advance recovered from them) still gets its expense (of 0) and its ledger entry.

## With or without attendance

A monthly salary doesn't need attendance. Whether the shop records any is the feature `hr.attendance` (ADR-024), one answer
wherever it is given: with the shop's features, or to «المحل بيسجّل حضور الموظفين؟» on the payroll pages, which the settings and the
routes call `records_attendance`. `services/payroll.pay_basis` reads it for a month:

- on: calculated from attendance (below). A month with none stays zero, and the payroll page questions
  it; it never becomes a full salary by itself.
- off, or on from a later month: `services/full_salary.py` pays the whole salary, less advances and deductions, plus bonuses.
  Whoever joined or left inside the month (`hire_date`, `left_on`) is paid for the calendar days between
  (20 of November's 30). A month that hasn't started isn't calculated.
- a shop that hasn't said: attendance, if it ever recorded any; otherwise `POST /hr/payroll/calculate`
  and the previews are refused until it says, and the payroll page asks.

Changing it in the middle of a month (`services/attendance_feature.py`): turned on, it counts from the first of the next month
(`attendance_from` in `hr_settings`), and this one is paid whole, whatever is recorded meanwhile; turned off, every month that isn't
approved is paid whole. An approved month never changes. The first answer of a shop that never gave one postpones nothing.
`GET /hr/attendance/turning` says what the other answer would do, and the page shows it before it is saved.

**Off** (`feature_off`, 404): recording a day, the file, the shifts' changes and the attendance report. The days and the shifts are still
read: the employee's report dialog lists a month's days. `hr.advances` off refuses a new cash advance only; deductions, bonuses, a
till's shortage and collecting what was given go on. For one release the old `records_attendance` row is still written, for the
version before.

An entry paid without attendance has no `working_days`, `absent_days`, `total_hours` or `hourly_rate`, and
the days of its breakdown are `unrecorded` (`pre-hire` and `left` for those not paid). The routes give it
`without_attendance` (days paid, of how many, in words); slips and reports read it from there, so an
approved month keeps saying what it said whatever the setting becomes. The ledger takes such an entry's
`base_pay` as the pay earned: days before the job are neither an expense nor pay withheld.

## Who leaves

`left_on` is the last day a stopped employee worked: asked for when they are stopped
(`DELETE /hr/employees/{id}?last_day=`, today when not sent), corrected in their form, emptied when they are
brought back. It is never before `hire_date` nor after the current month. Without attendance, the month it
falls in pays the days up to it, and the months after pay nothing.

With attendance nothing changes: an employee stopped before the month is calculated isn't in it.
An approved or paid month never changes by itself.

A last day written, corrected or emptied after the month was calculated is one of its `changed`: it is calculated
again before it is submitted or approved (`services/recalculation.py`). What calculating doesn't mend is in
`leavers` of `GET /hr/payroll/period` (`services/leavers.py`), named on the payroll page: `day` (stopped before
the last day was kept, so nobody knows it) and `out` (a shop with attendance: not in the month).

## Entries (`hr_payroll_entries`)

Calculated, in a shop that records attendance, by `services/payroll_engine.py` from attendance, the employee's shift and the HR
settings. `base_pay` is the base salary prorated to the hours worked; the net is
`base_pay − lateness − deductions − advances + overtime + extra days + bonus (+ drawer variance)`,
never below zero. Money is `Decimal` end to end (the engine included), rounded half up to the
piastre where it is stored; hours are numbers of hours. A manager's adjustments (`PUT /hr/payroll/{id}`: bonus, deductions, drawer
variance, notes; no `status`) compose the net the same way, while the month is draft or in review.
A recalculation replaces bonus and deductions with the month's records and keeps the drawer
variance and notes.

## Advances the month can't cover (HR-9)

The advances are deducted from what the month pays (`services/payroll.settle`). When they exceed
it, the net is 0 and the rest is `advances_carried` on the entry. Approving the month makes it an
open advance of the next month (`hr_advances`, record type سلفة, dated the next month's first day,
`carried_from_period_id` = the period; no cash moves, nothing is posted), which the next month approved
collects like any other. The ledger's approval entry recovers only what was deducted
(`advances − advances_carried`), so the employee's balance in employee advances is exactly what is
carried. A carried advance is cancelled only by reopening the month it came from (its cancel route
is a 409), and that month can't be reopened once the month that collected it is approved or paid. Approving a month
whose carry would land in an approved or paid month is a 409.

## Attendance

One row per employee and day. A day saved by hand is `edited`, with `edited_by` (the user's id) and
`edit_reason`; a CSV import never overwrites an edited day. Times are wall-clock times stored with a
UTC marker (the engine drops the zone). CSV: UTF-8, up to 5 MB; an unreadable file is a 400.

## A month is approved on what is there, and paid as approved

Each entry keeps what it was calculated from (`hr_payroll_entries.calculated_from`: the salary, the records, a digest
of the attendance, the shift, the start date and the shop's rules). Submitting and approving compare it with what is there now and answer 409
with who and what if anything changed (`services/recalculation.py`); `GET /hr/payroll/period` gives the same in
`changed` and `changed_rules`, and the page offers one button: calculate again. That keeps what was typed on a salary (bonus,
deductions, drawer difference, notes). An approved month's figures are frozen and paying never compares: a month of
closed books can't be reopened, so its salaries would be stuck. The page says what changed since, for the next month.

Whoever calculating the month would take (`payroll.load_month_employees`) and has no pay in it is one of its changes, `missing`:
added after it was calculated, back at work since, or given a start date in it. Submitting and approving refuse and name them, and
calculating again takes them in. No later month pays them for this one, so it is said of an approved month and of a paid one too, and
nothing in either changes. There, someone added after the month's end with no start date isn't named, nor someone who had left before it
and came back after it. Whoever is hired after the month is in none.

A record counts once: in the first month approved that ends after its date, whatever month that is
(`hr_advances.collected_in_period_id`, emptied when the month is reopened). So one can be given in a month already
approved or paid, and it can't be cancelled once counted. A deduction or a bonus of a month nobody ran stays that
month's: only one recorded after its month was approved goes to the
next. Those from earlier months are listed before the approval
(`earlier_records` of the period), and each can be left out of this month or marked as settled outside the payroll,
with a reason (`services/earlier_records.py`). Settling moves no cash and posts nothing: in the ledger the employee
still owes a settled advance until an accountant's entry. The slip lists the records its pay was calculated from, each with its date.

## A shift's shortage (`services/shortages.py`)

It never comes off a salary by itself, and a surplus touches no pay. The payroll page lists each shortage of the month's cashiers
(`shortages` of the period) and whoever prepares the payroll deducts it, part of it or nothing: `PUT /hr/payroll/period/shortages/{shift_id}`
`{amount, shortage}` (`shortage`: as it was on their screen; 409 when it changed), which calculates that pay again. Nobody decides on
their own shift's, but the owner.

- **Whose:** the employee whose sign-in account closed it (`hr_employees.user_id`, one line on their form; `GET /hr/employees/accounts`), from the first day
  of the month being prepared when the account was linked (`drawer_from`). Linking someone never brings older ones.
- **Cash that was "with a person":** a closing can say somebody took the cash, who then says he never received it, and the owner can make it a shortage
  of the shift (finance's `safes.settle_held`, `safe.held_settled`). The line says whose name it was in and how much (`held`), and so does the log beside
  the decision; the slip and the advances tab don't. Whoever was named (`named`) decides nothing about that shift, but the owner.
- **Where it is kept:** the shortage is the shift's, asked of pos each time ("shifts.short"). `hr_shift_shortages` keeps the answers, by shift, and a
  deduction is a record of `hr_advances` that names its shift, cancelled only from the payroll page. One nobody decided has no row: it follows the
  shift, and waits for the next month when a month is approved without it. The page says so before the approval.
- **A pay that doesn't cover it** (`uncovered`): the month's salary has only what the pay covers (`payroll._covered`), so the table, the slip and the
  reports add up before the approval too, and the line says what is left for the next month. Lateness and the other deductions come first, then the
  shifts' shortages, the last shift giving way first, then the advances; the line says so when there are any. The approval makes the answer and its
  record about that much, and the next month asks about the rest. Opening the month again puts it back.
- **Nothing left to pay** because of them (`paid_nothing`): the approve step says whose, and goes on.
- **By hand** (`PUT /hr/payroll/{id}`) the deductions don't go below what is deducted for shifts, nor the bonuses below what goes back.
- **It changes later** (a sale that arrived late, a payment found never taken: `listeners.py`): in a month still open the deduction is taken off and the line asks
  again. After an approved month, what was added asks in the next one, and what was deducted beyond the shortage that is left goes back with the
  next salary, or as a draft expense to someone who left (`finance` README). Opening that month again undoes what no salary took yet.
- **Said** on the slip and in the advances tab with its day, the time when the cashier had two that day, and the branch in a shop with several.
- **On the staff page**, an account says whose payroll file it is ("person.file", `answers.py`).

## Advances, deductions, bonuses (`hr_advances`)

`record_type` is `سلفة` (cash paid now from a safe or wallet, posted `hr_advance.paid`, deducted from
the month's salary), `خصم` or `مكافأة` (change the salary only). The employee is checked in the
workspace before any money moves. `POST /hr/advances/{id}/cancel` cancels a record no month has counted:
an advance's cash goes back to its safe or wallet (`hr_advance_cancel`) and its entry is reversed
(`hr_advance.cancelled`); payroll ignores cancelled records.

## Lists

`GET /hr/attendance` and `GET /hr/advances` (filters `employee_id`, `month`) and `GET /hr/audit-log`
(`entity_type`) are paged: `{items, total, page, page_size}`, `page_size` up to 200, newest first.
`GET /hr/employees` is paged the same way (HR-13; active first, by name; `q` searches the name and
code), and `include_inactive=true` lists the stopped employees too (with `payroll`), each with its
shift's name. The screen's pickers (attendance, advances) list the first 200 active employees by
name. Month filters are ranges on the indexed date columns (`work_date`, `date`), never `TO_CHAR`.

## The attendance file (`services/attendance_file.py`)

`POST /hr/attendance/import-csv?lang=ar|en` takes `.csv`, `.txt`, `.xlsx` or a ZKTeco device's `attlog.dat` (up to 5 MB), read by the shared import reader
(`platform/imports`). `GET /hr/attendance/sample-file` is an example of it. A row is a day (date, check-in, check-out) or, from a
device's log, one punch (a time with its date); titles are matched in Arabic and English by `COLUMNS`, so a new device's
title is one more alias there.

The screen reads the file first (`check=true`, nothing saved), then sends it with the same `client_id`: a form field that names the attempt, so
a double click is imported once and both get the first one's answer (`framework/idempotency.py`).

- A day's check-in is its first punch and its check-out the last; punches within five minutes are one. Which day a punch
  belongs to follows `day_start_hour`, and a check-out before its check-in is the next morning's.
- One punch alone in a device's log is the check-out when the device says so, or when it is nearer to the end of the
  employee's shift than to its start: a device writes "in" by itself when nobody presses a key.
- `attlog.dat` has no titles and is known by its first line. It holds every punch the device kept, so what is already
  saved the same is left as it is.
- A file adds to a recorded day and never takes from it (`joined`): a punch before the check-in or after the check-out, the punch
  that was missing, a status where there was nothing. An older file after a newer one, or a second door's device, loses nothing.
  Where it says otherwise the day stays, and the answer lists it in `kept`; a person changes it by hand, and then no file does.
- `3/2/2025` is 3 February, unless some date in the file can only be read month first: then the whole file is.
- A device's `00000012` is employee `12`. A name two active employees share is refused, not guessed.
- A row with a date or time that can't be read is left out and said, never saved as a missed punch: a time in words («تسعة») is one.
  A dash, an empty cell, a status or a word for a day off (`NO_TIME`) is no time. A missing column refuses the file by its name.
- `check=true` answers the same and saves nothing (`saved: false`). The screen asks that first, and saves a file with rows left out
  only once whoever chose it has seen them.

## Performance (HR-13)

Calculating a month reads the month's attendance and HR records of every employee in two queries
(`payroll.load_attendance_by_employee`, `load_hr_records_by_employee`) and the entries' drawer
variances in one, runs the engine for all of them in one go off the event loop, and writes the
entries in one batch: the number of queries doesn't grow with the employees (tested with
`tests/test_query_counts.count_queries`). Indexes: `ix_hr_employees_list` (the list),
`ix_hr_attendance_tenant_date`, `ix_hr_advances_tenant_date`, `ix_hr_audit_log_tenant_created`.

## Audit log (HR-14)

`hr_audit_log` (`services/audit.py`), written in the change's own transaction, with who
(`performed_by`), when and what (`details`: the fields that changed, before → after):
employees created, edited, stopped (`stop`) and brought back (`start`); attendance saved by hand
(`create` / `update` of the day, with the reason) and each CSV import (counts); advances,
deductions and bonuses added, cancelled and carried; entry adjustments; and every step of a
payroll month (`payroll_period`, entity id = the month): `calculate`, `submit`, `approve`, `pay`
(with the safe or wallet), `reopen`. The log's screen (tab سجل التدقيق) names the employee of each
row. `GET /hr/payroll/{id}/breakdown` gives the entry's days and how its net was
composed.

## Shifts

`GET /hr/shifts` (every shift, with how many active employees work it), `POST`, `PUT /hr/shifts/{id}`
(the fields sent), `DELETE /hr/shifts/{id}` (an unused shift is deleted; one an employee or an
attendance day names is stopped). An employee's shift is chosen from them (`shift_id`, checked in
the workspace: 404 otherwise) or typed (`shift_schedule`, "09:00-17:00"); the chosen one wins. The
engine counts the minutes of both (`parse_shift` gives minutes after midnight). Typed times may carry
صباحًا/مساءً, ص/م or am/pm; without them they are on the 24-hour clock. Times that can't be read («صباحي»,
«12 مساءً») count as no shift, and the payroll page names the employee.

## Reports

`/hr/payroll/report/monthly`, `/hr/payroll/report/employee/{id}` (`report_type=detailed|ticket`)
and `/hr/attendance/report` render from the stored entries and their daily breakdown; an approved or
paid month only from them. A month not calculated yet is previewed with the engine. Every text is
HTML-escaped (`printing.sheet.h`). Amounts carry the workspace's currency (store settings
`currency`, an ISO code shown by its Arabic short name; the Egyptian pound when unset).

All of them are the shop's papers, in `lang` (`ar` or `en`), from the shared parts in `printing/sheet.py`. `services/papers.py` draws
the three on A4; `services/day_notes.py` says in English what the engine writes on a day in Arabic.

- **The month's payroll** lies on A4's side. Each row adds up to its net, and a column is there only when someone has it. What isn't in
  any column (an old month, a pay that couldn't cover its deductions) has one of its own.
- **An employee's salary in detail** has the payslip's lines, each with how it was worked out («207 ساعة و20 دقيقة × 28.8462»). That is
  printed only when it comes to the stored amount. Then what the month was priced by, and its days on a page of their own.
- **The month's attendance** has each employee's days together, with what they came to. The weekly day off is marked. How many days were attended
  and how many were leave, a day's hours and its note are the salary's own (`payslips._counted`, said by `slip.days_said` on all three and on
  the payslip): an errand is a day attended, a leave beyond the paid ones has words of its own («يوم فوق حد الإجازات»), a missing punch says
  what it was counted for, and the total is the hours of the detailed report. Salaries paid whole count nothing, so it shows only what was
  recorded.

The payslip (`report_type=ticket`, `services/slip.py`) is one of the shop's papers: built from `printing/sheet.py` on A4 and
`receipt.py` on the roll, by the shop's paper setting (or `paper=A4|80mm`), in `lang`. A line for each earning and deduction with its
reason, the net in figures and in words, and two signatures. It prints the figures the month stored and never works them out again.
Its lines always add up to the net: what someone changed by hand, what the pay couldn't cover, and, in a month from before all its
figures were kept, the difference between them and the net are lines too. A month not approved says so.
The note on a salary changed by hand is printed only when `notes_on_slip` is set: it was written where the screen says it is
printed. Without it the line says «تعديل من الإدارة» and the amount.

## Settings (`GET` / `PUT /hr/settings`)

The shop changes them on the settings pages, `/settings/payroll` (`settings.json`, `settings.py`), which says them in its own
words (`services/shop_rules.py`): what an hour late costs in all (the multiplier and the hour itself), and one line for the
default shift. What the page shows for `records_attendance` is the shop's own answer, or yes for one that has attendance and never said. The routes stay for
the payroll page's own question and for the employees' screen; both ways save through `services/payroll.save_rules`.

`records_attendance`: above. Typed (`services/payroll_engine.SETTINGS`), each with its default, the value that used to be fixed
(HR-12): `overtime_enabled`, `weekend_paid` (on), `weekend_day` (Python's
weekday, Friday 4), `day_start_hour` (5: a punch before it belongs to the previous day). `GET` returns them all, typed; anything else is a 422, and a bad stored
value falls back to the default.

Three are answers only the shop has: `records_attendance`, `days_in_month` (what the salary is divided by)
and `paid_leave_days`. They are `null` until it gives them, and a `null` sent takes none back. `GET
/hr/payroll/period` lists the missing ones in `asks`; the payroll page asks them, and no month is calculated
from attendance before (`payroll.unanswered`). A calculated month keeps the days it was divided by.

The deduction rules have no default: `grace_period_minutes`, `late_penalty_multiplier`,
`missing_checkout_penalty_hours` and `apply_missing_checkout_penalty` are `null` (off) until the shop
sets them, and a `null` sent for one removes it. With no late rule, lateness and early leave are shown,
the time is paid (`credited_hours` of a day) and the payslip says it wasn't deducted; with no missed-punch
rule, a day with one punch counts as the shift. With one, a missed check-in and a missed check-out cost the same: the
shift counts to its start or its end, and the rule's hours are deducted once. An entry not yet approved whose day took
them twice (`افتراض خروج مبكر` in its note) asks to be calculated again (`missed_punch_counted_once` in `changed_rules`). A leave or an errand counts
by its date when it has no time on it; an entry not yet approved that took one for an absence asks the same (`days_away_counted`). With a late rule, the late time isn't paid and the
multiplier's hours are deducted on top. `default_shift_start_hour` / `default_shift_end_hour` (for an
employee without a shift) are empty too. An employee with no shift at all (or one that can't be read) has no
hours, and none are made up: each day attended is one day's pay (`no_shift`), with no overtime, no lateness
and nothing deducted for a missed punch, as an hour has no start and no price (`hourly_rate` is null). What
the shop's rules can't count for them is in `GET /hr/payroll`'s `not_counted`, and the payroll page says it
before approval.

Each workspace has its own values (`(tenant_id, key)` is unique;
migration `v102_b_platform` removed the baseline's primary key on `key` alone, which let only one
workspace save a setting of a name). The manifest's unused `standard_work_hours` was removed (the
hours come from the shifts and the default shift).

The default month, "today" (the last day counted in the current month, an advance's date) and the
dates printed on reports come from the workspace's clock (`app/platform/tenancy/clock.py`), not the
server's.

## Tests

`system/erp/backend/tests/test_hr_ready.py`, `test_c_hr.py`, `test_payroll_only_the_shops_rules.py`, `test_payroll_recalculation.py`,
`test_shift_minutes.py`, `test_salary_without_attendance.py`, `test_hr_features.py`, `test_d_fixes.py`, `test_money_flows_finance.py`,
`test_accounting_postings_2.py`;
`e2e/api/test_hr.py`, `test_periods.py`, `test_security.py`, `test_sessions.py`.

## Screens

`/hr` (`system/erp/frontend/src/activities/general/modules/hr/HrPage.tsx`, tabs in `components/`):
employees (create, edit with hire date and shift, stop and bring back, an employee's detailed report
or payslip for a month), attendance (paged by month and employee, a day entered or corrected by
hand, the CSV import with its result, the month's report), advances / deductions / bonuses (paged,
Arabic types and statuses, carried ones marked), shifts, the payroll settings, the audit log.
`/hr/payroll` (`PayrollPage.tsx`): the month's steps with Arabic statuses (a period that can't be
read is an error, not a draft), each entry's adjustments (draft or review) and its days, the carried
advances, reopening with a confirmation. Money shows the workspace's currency. The page says when
salaries are calculated without attendance, and why. On a phone each employee is a row with the net
first; a tap opens the rest.

## Known limits

Still fixed: the Egypt time zone. The pickers of the
attendance and advances tabs list the first 200 active employees (no search yet). Shifts are not in the HR audit log. With attendance, whoever
is stopped before the month is calculated isn't in it. A carried advance of an employee who is stopped before the
next month waits in the advances list (and the ledger) until the employee is active again.
