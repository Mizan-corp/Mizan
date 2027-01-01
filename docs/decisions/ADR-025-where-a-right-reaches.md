# ADR-025: Where a right reaches

## Status
Accepted 2026-12-30 by the owner («موافق بس في مديرين عوام»: branch managers, and general managers beside them). Built with it.

## Context
A right used to say two things at once: what somebody does, and that they do it everywhere. The manager mark, `supervise` and `finance`
each opened every branch by themselves. A company of twenty branches had no branch managers: the manager of one read the sales, the
people and the safes of the other nineteen, and could stop their accounts. The only way around it was to give them less than a manager does.

## Decision

### D1. A right says what, a person's branches say where
Whatever somebody holds, they reach the branches they work in (`user_warehouses`). There is one rule, `platform/permissions/branches.py`,
and reading and changing are one answer. An accountant used to read every branch and change only their own; now it's one or the other.

### D2. One mark for "everywhere"
`users.all_branches`, «كل الفروع»: every branch, those opened later too. One tick on the person's page beside their branches, not a new
role and not one per right. It widens what somebody manages, so it does nothing for who manages nothing: taking a manager's role off
somebody is enough, with no second thing to remember. The owner always has it.

### D3. What is the whole company's goes with the mark
The salaries, closing the months, the accounting settings, the shop's settings and `admin` have no branch, so there is no "their part" to
show. Who doesn't reach every branch doesn't hold them, wherever their role says so. It's decided once, where rights are loaded. The role
isn't changed: the right stays in it, shown pale, and works the day the mark is given.

Products, prices, customers, suppliers, repairs and the website stay with the right alone: every branch uses the same ones. Correcting or
removing a customer is the company's. So is closing or reopening a month with
`finance`: an address that takes another right in place of a company's asks `runs_company` too (`test_general_managers.py` lists them).

### D4. Who gives it
The owner, or somebody who has it. Nobody edits a person who reaches further than they do, or gives a branch that isn't theirs. The last
person with the mark who can manage accounts can't lose it. Giving and taking it are important lines in «مين عمل إيه».

### D5. A shop of one branch is never asked
Whoever manages it reaches everything their rights open. Opening the second branch marks them, as the migration marked everybody who
reached past their branches before this.

### D6. Money
A branch manager runs the accounts of their branches. They put money into the company's (the day's cash goes up) and take none out, and
don't see what it holds. An expense of no branch is the company's.

## Consequences
- Whoever is added from now on starts on their own branches. The person's page says what they won't do, and how to change it.
- Attendance has a right of its own, `attendance`, which is a branch's. An employee works in one branch, from a day on, and each day of
  theirs is with the branch they were in then (`hr/services/employee_branches.py`). `payroll` stays the company's. Nobody limited to some
  branches writes their own attendance.
- A new address asks `readable`, `must_read`, `must_change` or `runs_company`. `test_branch_limits_source.py` fails for one that reaches a
  branch's records without asking.
