# exports

The workspace's data, for whoever runs it (`admin`), as Excel files: Settings, «بياناتك».

- A module with records of its own declares them in an `exports.py`: `FILES = (File(…),)` (`files.py` here). They are
  found the way the audit trail finds `audited.py`, so nothing names a module. A page's own download, which takes its
  search and filters, uses the same query.
- `GET /exports/files`: what there is, with how many rows. The files of a module that is off stay for as long as it has rows.
- `GET /exports/files/{id}`: one file, all of its rows.
- `GET /exports/everything`: all of them in one zip. One is made at a time.

Taking any of them is in the audit trail.
