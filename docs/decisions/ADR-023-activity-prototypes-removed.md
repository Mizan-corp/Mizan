# ADR-023: the activity prototypes are removed

**Status:** accepted (the owner, 27 Dec 2026) · **Migrations:** v175 (workspaces), v176 (tables) ·
**Also:** the 25 hospital prototypes, in the last section

## Context
33 modules were activity prototypes: models, screens and 372 routes that checked no permission, for
businesses Mizan had not started to build. Signup didn't offer them (PLAN E1-08), but the code shipped,
loaded and had to be kept passing: a third of the ERP's routes and 130 of its 339 tables.

The owner decided which ones will be built. Restaurants stay (`restaurant`, `kitchen_display`), to be
finished. The rest go; the Git history keeps them.

## Decision
**Removed:** 31 modules, and the 27 activities that had nothing left without one, with their screens,
job titles, demo data, variants, planned modules and documents. Also the half of `helpdesk` that worked
only on `field_service` and `real_estate` records: the work list, completing work, property requests and
the execution worksheet. Services and website enquiries stay.

**Existing workspaces keep opening:**

| Workspace | Becomes |
|---|---|
| On one of 26 removed activities | `general`: the whole core ERP, its menu and its words |
| On field maintenance | `electronics`, with `repairs` in place of `field_service` |
| On a kept activity, with a removed module added | The same, without the module |

- v175 changes them, takes the 30 permissions that no longer exist out of every role (a role holding one
  can't be edited or assigned), and records each workspace's activity and modules before and after in
  `audit_log`. A changed activity is also in `activity_changes`, where its owner sees it.
- `catalog/legacy_ids.json` maps every removed activity to the one it became and lists the removed
  modules. A list that still names one is read without it: an on-site licence issued earlier, a restored
  backup, a developer's activity.
- `general` rather than `retail`: it is true of any business, and it has the same modules they had.

**The tables went later, in a release of their own** (v176, `app/db/drop_prototype_tables.py`): until then
going back was a redeploy. It drops all 131 or none. In the cloud a single row refuses and stops the
release; on site it keeps the tables, says why in the update log and lets the update finish, because a
migration that fails there puts the old version back on every update.

## Consequences
- The ERP API goes from 1,011 routes to 639, and its models from 339 tables to 208.
- Before v176 going back is a redeploy, except for the workspaces v175 moved: `audit_log` has what each
  one was. After it, the tables come back from a backup.
- A module may be built again under an old name: take its id out of `removed_modules` first.

## The hospital prototypes went the same way
25 modules beside the clinic (`admissions`, `emr`, `laboratory`, `radiology`, `surgery`…) were laid out as a
hospital. Their screens showed figures nobody had measured and went first. What was left had been off since
14 November (#127): models, routes that checked no permission, a seeder nothing called. A clinic's patients, visits,
prescriptions, lab orders and beds are the `clinic` module's, which used none of it.

- The modules are removed, with `UserFacilityAssignment`, which placed a user in a hospital facility and
  which nothing read. Their ids, old and new, are in `removed_modules`: they were on from 7 to
  14 November 2026, so a workspace's list may still name one and a table may hold a row.
- **Their 30 tables stay for now** (29 `hlt_*` and `user_facility_assignments`), so going back is a redeploy.
  They go in a later release, as v176 did it: all or none, and a single row refuses.
- `appointments` is one of the removed ids, so the appointments module to come is named `scheduling`.
