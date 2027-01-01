# Help Desk

The services a business offers, with their prices (`service_catalog` setting), and the requests
visitors send for them from its site. Permissions: `helpdesk:view` and `helpdesk:manage`. What it does
today, and what left with the activity prototypes: `docs/helpdesk-current-status.md`.

A service is written here once and sold everywhere (`service.py`):
- Every save tells whoever listens, with "service.saved", in the same transaction. Inventory keeps the item it is sold
  as (its README, **A service's item**). A service priced after a look, free, archived or in another currency isn't on sale.
- `services.priced` answers a repair's price window; inventory answers `services.items`. No module imports another.
- `GET /helpdesk/offerings/unsold` lists the services with a price that have no item yet: those from before this, and any
  that looks like a service already written in Products. `POST /helpdesk/offerings/sell` puts them on sale as a person
  answered: the same one (`same_as`), or another. Nothing is joined by itself. Both need `inventory` too, and the sample
  services aren't in it.

`migrate_actuals.py` and `migrations/002_execution_actuals.sql` stay although nothing reads their table:
migration v111 runs them on every new database.
