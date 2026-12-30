# audit

The audit trail: who did what, when, in which branch, with the old and the new value.

- `service.py`: `log(db, entity type, action, user id, user name, record id, changes, note, branch_id=…)` in the
  action's own transaction, before its commit. `changed(before, after, private=…)` gives the changes as
  `{field: {"from", "to"}}`.
- `actions.py`: each owner declares its actions in its `audited.py`: their names in Arabic and English, which
  details may be shown, which are «محتاج مراجعة», and which are a day's routine that «المهم» leaves out. A new
  module needs nothing else to be in the page.
- `activity.py`: the page «مين عمل إيه» (`/audit`, permission `audit`): the rows in words, a page at a time, its
  filters, and its Excel file. It writes nothing and has no table of its own.
  - A detail nobody declared is never shown, and an old row says its old value isn't there.
  - Each user reads their own branches; what names no branch (a price, a setting) when who did it works in one of
    them and has no more rights than theirs; the actions they hold the permission for (a clinic's need `clinic:view`,
    the opening of a patient's file `clinic:privacy`), and no line about an account they may not change: the
    owner's, or one with more rights.
- **Never in a row:** a password, a token, or a customer's phone, address or notes (`private`: only that it changed).
- A wrong sign-in is one row per person and quarter of an hour, with how many times. A name nobody has isn't
  written down: people type their password there by mistake.

HR keeps its own log (`hr_audit_log`), behind the HR permission.

The page is also a line in Settings, «بياناتك» (`settings.json`).
