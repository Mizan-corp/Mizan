# Help Desk

The services a business offers, with a starting price (`service_catalog` setting), and the requests
visitors send for them from its site. Permissions: `helpdesk:view` and `helpdesk:manage`. What it does
today, and what left with the activity prototypes: `docs/helpdesk-current-status.md`.

`migrate_actuals.py` and `migrations/002_execution_actuals.sql` stay although nothing reads their table:
migration v111 runs them on every new database.
