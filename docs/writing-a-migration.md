# Writing a migration

A migration is a file in the folder of whoever owns the table. Nothing is added to `app/db/migrations.py` any more:
that list is history, and CI refuses a new entry. The full rules are in [DATABASE_DESIGN.md](DATABASE_DESIGN.md), section 4.

## Where it goes and what it is called
`<owner's folder>/migrations/<yyyymmdd>_<nn>_<what>.sql`, for example
`activities/general/modules/sales/migrations/20270108_01_received_at.sql` (all under `system/core/backend/app/`).

- **The owner** is the folder that holds the table's model: a module, a connector (`integrations/<id>`) or a platform part
  (`platform/<part>`). Tables of `app/framework` and `app/models` belong to `platform/core`. A new table belongs to the folder
  its model is in.
- **The date** is the day you write it, never a later one. `<nn>` is `01`, then `02` for the owner's next one that day.
- **The name is permanent.** `<owner>/<file name>` is what each database records. Renaming the file, or the module's folder,
  makes it run again.

## What is in it
Plain SQL, sent whole in one transaction. Start with `SET LOCAL lock_timeout = '3s';` when it changes a table that is in use.
It must work with the code that is still running, and on a new database, where the models' tables already exist:
`IF NOT EXISTS`, `IF EXISTS`.

One that changes rows says how many, by workspace: `RAISE NOTICE '%: % sales moved', slug, n;` is a line in the
deploy's log. Only the workspace's address and the number go there, never a name or an amount.

One that needs Python is a `.sql` file with a single line, naming an `async def fn(db)` in the owner's folder:
`python:app.activities.general.modules.sales.fill_received_at:run`

## Two owners
One file per owner: a file that creates, alters or drops another owner's table is refused. A change to `sales` and `shifts` is
one file in `sales` and one in `pos`. Reading another owner's table is fine.

**Rows that move to another module** are the one exception. The module that gives them copies them, in a file of its own:
- The receiver is in its manifest's `dependencies`, so the receiver's tables are made first.
- Only `INSERT … SELECT` into the other's tables, with `tenant_id` set, the old row's id kept and `ON CONFLICT (id) DO NOTHING`. It never
  calls the other module's code, which will change when the file can't.
- The old tables are dropped a release later, after copying again and only when every row has its copy: a migration runs while the old
  code still serves, and may be followed by a rollback.

## Which runs first
By date, then number, whatever the module. On the same date and number, a module's dependencies (its `manifest.json`) go first.
So when `sales` needs a column that `inventory` adds the same day, `01` in both is enough: `sales` depends on `inventory`.
Without a declared dependency (`pos` has none on `sales`), give the later one a higher number.

## Converting one written the old way
1. Merge master and take its `app/db/migrations.py` whole.
2. Move each SQL block into a file as above, dated today. Drop the `vNNN` number, and split it when it has two owners.
3. Leave the models as they are. A module or connector needs no line in `app/models/registry.py`.
4. Rebuild your local database from empty: it has the old id recorded, and would run the change again.
5. Replace the `vNNN` in the pull request's title and in comments.

## Testing it
```bash
# the rules: names, dates, owners (needs no database)
cd system/core/backend && python -m pytest -q tests/test_module_migrations.py

# it runs on an empty database and on the last release's, and builds the same schema as the models
python scripts/check_migrations.py --server postgresql://postgres:postgres@localhost:5433 --base origin/master
```
CI runs both. The second makes and replaces the databases `migrate_check_*` on that server and touches no other.

## Once it is merged
It never changes and is never deleted: write a new one. If your branch waited and its owner has a newer file on master, give
yours today's date. Going back to an older release: [deploy-homie.md](deploy-homie.md#roll-back).
