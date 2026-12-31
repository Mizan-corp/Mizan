# permissions

The permission and role engine (/authz): `router.py`. The engine is `engine.py`, the permission catalogue `catalog.py`, default role permissions `roles.py`; `require_perm` is still in `app/dependencies.py`; one permission system comes in ADR-006 phase 3.

A module's `brings_roles` (`docs/MODULE_STANDARD.md`) names the standard roles that mean nothing without it, or declares
roles of its own, with their names and permissions: a shop is offered them while the module is on.

**Who may give, change or take away access is `rights.py`, for every way in.** Nobody gives what they don't hold,
only an admin makes or changes an admin, nobody but the owner changes the owner's login, and a workspace keeps
an admin. A route that writes a user's roles, permissions, manager mark, password, branches or whether they can
sign in calls it; `test_user_rights.py` fails for one that doesn't.

**Which branches a user reads and changes is `branches.py`, for every address.** A list goes through `readable()`,
one record through `must_read` or `must_change`: in a branch that isn't theirs it answers like a record that
doesn't exist, and naming one is a 403 with its name and what to do (`must_work_in`). `test_branch_limits.py` asks
every address as a user of another branch.

**A right says what, never where** (ADR-025). Somebody reaches the branches they work in, whatever they hold. Two reach every
branch, those opened later too: the owner, and who has «كل الفروع» (`users.all_branches`) and holds something it widens
(`MANAGING`). So a cashier with the mark is a cashier of their own branches, and taking a manager's role away is enough.

- **What is the whole company's** (`COMPANY`: the salaries, closing the months, the settings) isn't in `effective_permissions`
  of who works in some branches: `access.load_acting` leaves it out, and the menus, pages and addresses follow. A record of no
  branch asks `runs_company`. What somebody may *give* is still all their role holds (`access.role_holds`).
- **Giving and taking the mark** is `rights.set_every_branch`: only by who has it, only to who manages something, and the last
  one who has it stays. Nobody edits a person who reaches further than they do.
- **A shop of one place** (`one_place`): whoever manages it reaches all of it, marked or not, and no page asks. The day a second
  branch opens, who managed the shop is marked, with a line in the log for each (`auth/services/branches.py`).
