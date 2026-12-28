# Activities

One folder per business activity (ADR-010): everything that makes the activity, in one place.

```
activities/<activity>/
  activity.json      family, base and optional modules, the variant each module runs, terms,
                     positions, menus and dashboards per role, settings, home screen
  positions.json     the activity's positions
  seed.py            demo data: a CATALOG and/or async seed(db, ctx) (app/framework/demo.py)
  site_kit.json      the Simple Studio kit's copy for this activity (ADR-017 D2.1); without it, general's
  modules/<id>/      the activity's own modules, in the standard structure (docs/MODULE_STANDARD.md)
  variants/<module>/ how this activity adapts another activity's module: variant.json (fields,
                     terms, settings, screens, uses) and hooks.py (rules at the module's hooks)
  themes/<theme>/    theme packs that come with the activity (ADR-010 D3)
```

The system app mirrors it: `system/erp/frontend/src/activities/<activity>/modules/<id>/` (screens) and
`variants/<module>/` (screens a variant adds). `general` is inherited by every workspace; its
modules are the core ERP. A module's own defaults are its `standard` variant
(`modules/<id>/variants/standard/`).

Create modules with `python manage.py module new <activity> <id> "<name>"`. Activity packages
from developers use the same layout (ADR-010 D2).

A new activity passes the route sweep from day one (`docs/SECURITY_STANDARDS.md` §7): every route
of its modules checks a permission its manifest declares. The two modules on the sweep's `PROTOTYPES`
list (`restaurant`, `kitchen_display`) are the only exception, nothing joins that list, and no activity
that runs one may be offered at signup.

Removing one (ADR-023): its old id goes in `catalog/legacy_ids.json` with the activity its workspaces
move to, its modules' ids in `removed_modules` there, and a migration moves the workspaces and takes
its permissions out of roles, like v175.
