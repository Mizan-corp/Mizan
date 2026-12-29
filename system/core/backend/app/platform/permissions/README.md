# permissions

The permission and role engine (/authz): `router.py`. The engine is `engine.py`, the permission catalogue `catalog.py`, default role permissions `roles.py`; `require_perm` is still in `app/dependencies.py`; one permission system comes in ADR-006 phase 3.

**Who may give, change or take away access is `rights.py`, for every way in.** Nobody gives what they don't hold,
only an admin makes or changes an admin, nobody but the owner changes the owner's login, and a workspace keeps
an admin. A route that writes a user's roles, permissions, manager mark, password, branches or whether they can
sign in calls it; `test_user_rights.py` fails for one that doesn't.

**Which branches a user reads and changes is `branches.py`, for every address.** A list goes through `readable()`,
one record through `must_read` or `must_change`: in a branch that isn't theirs it answers like a record that
doesn't exist. Whoever holds `finance` reads every branch and changes only their own: `must_work_in` refuses with
the branch's name and what to do. `test_branch_limits.py` asks every address as a user of another branch.
