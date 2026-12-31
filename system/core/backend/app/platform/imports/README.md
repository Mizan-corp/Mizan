# imports

Importing records from an Excel (.xlsx) or CSV file (ADR-019). An engine without a manifest: it
has no routes of its own; each module mounts `routes.import_router(...)` for its records.

- `values.py`: reading a cell as a person meant it (Arabic digits, numbers as text, phones Excel
  stored as numbers, trailing and invisible spaces). "1,500" typed as text is 1500 or 1.5:
  `column_marks` sees whether its column says which, else `UnclearNumber`.
- `reader.py`: the file to a header row and data rows (5 MB, 5,000 rows, empty rows skipped).
- `spec.py`: an importer's columns and options, matching the file's headers to them (Arabic or
  English titles), and one cell to a value or a plain message.
- `workbook.py`: the template (Arabic and English headers, an example row, a sheet explaining the
  columns) and the file of rows that were not imported.
- `engine.py`: preview (what would happen, row by row) and run (one transaction: all or nothing,
  or the valid rows only, each in its own savepoint). A column with unclear numbers is asked about
  once (`numbers`), and nothing is imported before the answer. An importer's `same_names` are the rows it knows
  only by their name (products without a barcode); the person can say they are new (`as_new`).
- A file is imported once: `run` takes a key (`client_id` in the form, or `Idempotency-Key`; the contract is
  `app/framework/idempotency.py`'s), and imports and undos of one kind take turns in a workspace.
- `jobs.py`: an import or an undo that carries on after its press is answered, one at a time for the whole server;
  `progress.py`: how far it has got. An importer's `undo` says how many steps it has (`expect`) and counts them (`step`).
- `routes.py`: `GET <prefix>/template`, `POST <prefix>/preview`, `POST <prefix>/start` and `GET <prefix>/jobs/{id}`
  (`/jobs/current`: the one under way), `POST <prefix>/run` (the same in one request), and the history:
  `GET <prefix>/history`, `GET <prefix>/history/{id}`, `POST <prefix>/history/{id}/undo/start` (or `/undo`).
- `models.py`: `import_batches`, each finished import and what undoing it needs; `import_jobs`, those of the last 7 days as they
  were carried out.
- `parties.py`: what customer and supplier imports share (contact columns, matching by phone or
  name, the opening balance rule).

Importers: products (`activities/general/modules/inventory/services/importing.py`), customers
(`contacts/importing.py`), suppliers (`purchases/importing.py`).
