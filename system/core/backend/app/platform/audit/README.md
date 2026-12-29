# audit

The audit trail: who did what, when, in which branch, with the old and the new value.

- `service.py`: `log(db, entity type, action, user id, user name, record id, changes, note, branch_id=…)` in the
  action's own transaction, before its commit. `changed(before, after, private=…)` gives the changes as
  `{field: {"from", "to"}}`.
- `actions.py`: each owner declares its actions, named in Arabic and English, in its `audited.py`.
- **Never in a row:** a password, a token, or a customer's phone, address or notes (`private`: only that it changed).
- A wrong sign-in is one row per person and quarter of an hour, with how many times. A name nobody has isn't
  written down: people type their password there by mistake.

HR keeps its own log (`hr_audit_log`), behind the HR permission.
