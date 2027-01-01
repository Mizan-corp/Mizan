# Mizan module standard

Every module, built or planned, has the same structure. The structure is defined once, as files,
in `system/core/backend/app/framework/module_template/`, and applied by
`system/core/backend/app/framework/scaffold.py`. This document explains it. Background and direction:
[ADR-006](decisions/ADR-006-module-platform.md).

## Where a module lives

| Kind | Backend | Frontend |
|---|---|---|
| `business` | `system/core/backend/app/activities/<activity>/modules/<module_id>/` | `system/erp/frontend/src/activities/<activity>/modules/<module_id>/` |
| `platform` | `system/core/backend/app/platform/<module_id>/` | `system/erp/frontend/src/platform/<module_id>/` |
| `integration` | `system/core/backend/app/integrations/<module_id>/` | `system/erp/frontend/src/integrations/<module_id>/` |

- `<activity>` is the module's **home activity**, one full word (`pharmacy`, `restaurant`,
  `healthcare`), defined in `app/activities/<activity>/activity.json`, with its demo data in
  `seed.py`, the English names of the demo categories and products in `names_en.py`, and its job titles in `positions.json` (`[{"code", "name", "name_en",
  "suggested_roles"}]`, roles from `platform/permissions/roles.py`). `general` holds what every
  activity inherits, including the positions every business has; an activity doesn't repeat them.
  An activity whose shops work in more than one way lists them in `activity.json` as `sizes` (`app/framework/sizes.py`,
  ADR-024 D8): `[{"id", "name", "name_en", "on": [modules and features]}]`. Sign-up asks which, with the first one picked, and the
  shop starts with those on. A size's id is for good, and no code asks which one a shop picked: it asks what is on.
- `<module_id>` is the **folder name**: unique across all modules (built and planned), lowercase
  words joined by `_`, full words (`drug_interactions`, not `drg_int`), valid on Windows.
- Renamed ids stay in `app/catalog/legacy_ids.json` forever.

## Status

| Status | Meaning |
|---|---|
| `active` | Built. Mounted by the loader, listed in the module centre, can be switched on. |
| `planned` | Described (usually by the SRS) and laid out with the full structure, but not built. Never mounted, never offered. Its `README.md` says what it will do and quotes the SRS requirements (`srs` in the manifest). |

`python manage.py module new <activity> <id> "<name>"` on a planned module makes it `active`.

## Backend files

| File | What goes in it | Rules |
|---|---|---|
| `manifest.json` | The module's contract (fields below). | Checked at startup and in tests. |
| `README.md` | What the module does, for whom; for planned modules, the SRS requirements. | Keep it current. |
| `models.py` | Database tables (SQLAlchemy); a `models/` folder of files works too. Found by itself: there is no list to add it to. | Every table belongs to a workspace (TenantScoped: `tenant_id` filtered and stamped, row-level security); table names start with the module id; money is `Numeric`, never float (`system/erp/backend/tests/test_money_columns.py` fails on a new money-named `Float` column); important records are archived, never deleted. |
| `schemas.py` | Request and response schemas (Pydantic). | Routes accept and return schemas, never models. |
| `service.py` | Business logic. | One business operation per function, in one transaction; raises `HTTPException` with an Arabic message; the only place other modules call into. Never touches another module's tables. |
| `router.py` | API routes, `prefix="/<module_id>"` with `-` for `_`, then the model: `/inventory/products/{id}/archive` (ADR-022 D1); guarded by `require_module`; each with a response model. | Thin: parse, check permission (`require_perm`), call the service. Older modules keep their historical URLs. |
| `hooks.py` | Names the module's extension points (`before_confirm`, `after_confirm`, …). | The module calls `await emit("<module>.<moment>", db, ...)` (`app/framework/hooks.py`); only the workspace's variant of the module runs. |
| `messages.py` (optional) | `MESSAGES = Messages(record=…, messages=…, ready=…)`: what the shop tells customers about this module's records, in Arabic and English (`app/framework/messages.py`). | The module calls `queue.offer(db, record, row)` after a record changes; the queue, the consent and who sends are `app/platform/messaging`'s. Offered only where the module is active. |
| `printed.py` (optional) | `async def lines(db, record_id, lang) -> list[str]`: what the papers of a sale made for one of this module's records say besides what was sold, a repair's warranty for one (`app/framework/printed.py`). | Sales asks the module its sale came from, whichever it is, and prints the lines on the invoice and on the receipt. |
| `listeners.py` (optional) | `LISTENERS = {"sale.confirmed": fn, …}`: business events from other modules this module reacts to (`app/framework/events.py`). | A module announces facts with `await notify("<event>", db, ...)` without knowing who listens; only modules active in the workspace run, in the caller's transaction (e.g. the accounting module's postings). A listener the change is wrong without (a completed order's invoice) is marked `@needed(why, why_en)`: while its module is off, the change is refused and says what to turn on. One that corrects what its module already recorded is marked `@always` and runs while the module is off too. Long work a module does something before and after is announced with `async with around("<event>", db)`, and its listener is an async context manager (`import.saving`). |
| `answers.py` (optional) | `ANSWERS = {"shifts.short": fn, …}`: questions of other modules that this one answers (`app/framework/questions.py`). | Another module asks with `await ask(db, "<question>", …)` without knowing who answers. **None means nobody knows** (the module is off): the asker never reads it as no. One module answers a question, with no more than was asked. `test_questions.py` fails on a question nobody answers. |
| `open_work.py` (optional) | `async def open_work(db) -> list[dict]`: what isn't finished in the module, each `{"text", "text_en"}`, with `names` before it (whose, and in which branch), `at` for an `{at}` in it, and `to`, `open`, `open_en` for the page that finishes it. A feature that can leave work unfinished answers in `open_work_of(db, feature, branch)`. | The module, or one it needs, can't be turned off while there is any (`app/framework/shape.py`). |
| `switching.py` (optional) | `async def says(db, part, on)`: what turning the module (`part` is `""`) or one of its features on or off will do, in Arabic and English, or None. `def area_line(on)`: how it works now, by which of its features are on. `RECORDS`: its tables by the name a shop calls their records. `async def before_deleting(db)`: deletes what another module holds of its records, through that module's service, before its own tables are deleted. `FILES`: the kinds of its private files (`files.store_private`), deleted with its records, and `NOT_IN_THE_COPY`: what is said of them before that, since the copy has no files. | Said on «شكل الشغل» before it is saved (`app/framework/shape.py`); `RECORDS` is counted before what a closed module left is deleted, and written in the audit trail with who deleted it, and a module whose data may be deleted has it. |
| `first_steps.py` (optional) | `FIRST_STEPS = FirstSteps(steps, instead_of=(…))`: what a new shop does first with this module, on the home screen (`app/platform/tenancy/first_steps.py`). | Each is ticked by what the shop has really done, never by a sample. Its words and its screen are in the module's `index.ts` (`firstSteps`), so the home screen names no module. |
| `seed.py` | Demo data for a new workspace (`is_demo`, removable). | Called by `app/framework/demo.py` in a fixed order with one shared random generator; activities add a `CATALOG` and/or `seed(db, ctx)` in `app/activities/<id>/seed.py`. |
| `samples.py` (optional) | `SAMPLES = Samples(tables=(Table("<table>", column="<its id in other tables>"), …))`: the tables `seed.py` writes, and what removing the sample data means for the module beyond deleting rows (`app/framework/samples.py`). | A table with no `is_demo` column is listed by the seeder with `samples.mark(...)`. `test_samples_removal.py` fails when a seeder writes a row nobody marked. |
| `site/records.py` (optional) | `RECORDS = (RecordSource(id="<module>.<records>", kind="product", many=("منتجات", "Products"), search=…, read=…),)`: the records of this module that the shop's website shows (`app/framework/site_records.py`). | Another module that leads a visitor to "a service or a product" asks there and names no module. The id is kept in other records, so it is never renamed. Offered only where the module is active. |
| `site/public.py` (optional) | `PAGES = PublicPages(prefix="<address>", name=("الأدلة", "Guides"), read=…, entries=…, strip=…, photo_shown=…)`: pages this module brings to the shop's website, a list at `/<prefix>` and one at `/<prefix>/<rest>` (`app/framework/public_pages.py`). | The website draws them in the shop's theme and adds their sitemap lines, a row for the menu and a strip for the home page, and names no module. The prefix is in shared links, so it is never renamed. `read` and `entries` read the module's own tables only. A page the shop made at the same address wins. |
| `exports.py` (optional) | `FILES = (File("customers", …, sql=…, by=…), …)`: the module's files on the «بياناتك» page (`app/platform/exports/files.py`). | Each is one query over the workspace's rows (`:tid`) and their order. It is read a part at a time, so it has no row limit. A module that is off gives none. |
| `settings.json`, `settings.py` (optional) | The module's settings, and the code that keeps the ones that aren't in its own store. | See "Settings pages" below. |
| `audited.py` (when the module records what is done) | The names of its actions in the audit trail, in both languages, the details «مين عمل إيه» may show, which of them are «محتاج مراجعة», and which are a day's routine, left out of «المهم». | `platform/audit/actions.py`. An action without a name shows as «حركة تانية», and an undeclared detail not at all. |
| `options/<variation>/<option>/option.json` (optional) | An option of one of the module's variations, with its code beside it; `options/<module>.<variation>/<option>/` adds one to another module's. | Found by itself (`app/framework/features.py`), and there while this module is on. |
| `migrations/README.md`, `migrations/<yyyymmdd>_<nn>_<what>.sql` | The module's own migrations (`app/framework/migrations.py`). | They change this module's tables only, and never change once merged: `docs/DATABASE_DESIGN.md`. Rows that move to another module: `docs/writing-a-migration.md`. |
| `templates/README.md` | Print templates, `templates/<category>/<name>.html`. | Rendered by the print engine (`platform/printing/engine.py`); a variant can replace one. |
| `tests/test_*.py`, `tests/README.md` | The module's backend tests. | CI runs them, with the fixtures of `system/erp/backend/tests/conftest.py`. Never shipped. Older tests are still in `system/erp/backend/tests/`; end to end ones are in `e2e/`. |
| `variants/<variant>/variant.json` | How the module works for one activity. In the module only `<variant>` = `standard`, its own defaults for every activity. | Business modules only. An activity's variant is **not** in the module: it lives in that activity, `app/activities/<activity>/variants/<module_id>/variant.json` (ADR-010; the scaffold puts it there), with the same fields: screens, fields, uses, terms, settings, permissions, templates, widgets. In `screens`, `{"instead": <screen id>}` leaves the module's screen out for a role that has that one (a restaurant's orders stand in for the till); its address still opens. `"status": "planned"` until built (the module then runs `standard`). `fields`: `{"product": [{"key", "label", "label_en", "type": text\|long_text\|number\|money\|date\|bool\|choice\|multi_choice\|reference\|structured, "required", "options", "searchable", "sensitive", "public", "readonly", "ref", "schema"}]}` on the records in `app/framework/fields.py` `RECORDS` (stored in their `extra` JSON; numbers and money as exact decimal strings; `boolean` and `select` still read as `bool` and `choice`). `sensitive` values show as `••••` in lists and exports without the `privacy` permission and are never `public`; a `searchable` field needs an expression index `ix_<table>_extra_<key>` in a migration (`tests/test_record_fields.py`). Workspaces change and add fields in Settings › Fields (`/settings/fields`, permission `settings`). `uses`: modules the variant relies on (they can't be removed while it runs). `stages`: `{"website_order": [{"id", "name", "name_en", "kind": open\|active\|waiting\|done\|cancelled, "public": rail step 1-9 or null, "notify", "required", "shown"}]}`, the steps a record moves through (`app/framework/stages.py`, ERP-GAPS G3): a record's set is declared in its module's `standard` variant and an activity's variant replaces it whole; ids never change; repair tickets have one list in every activity (`ONE_LIST`): there an activity's variant chooses the words, the order and which stages it shows (`"shown": false`, or left out), and an id outside the list is refused; workspaces rename, hide (not `required`) and show or keep stages from customers in Settings › Stages (`/settings/stages`); customers always see a closed stage (`done`, `cancelled`), and one declared `public: null` reads as the step before it. Moves: forward to a later visible stage, back one with a note, cancel while not done or cancelled; each is a `record_stage_events` row. `form_without`: `{"product": ["opening_qty"]}`, built-in form fields that make no sense for the activity (a pharmacy's stock comes in with a batch and an expiry). |
| `variants/<variant>/hooks.py` (`standard` here; an activity's in `activities/<activity>/variants/<module_id>/hooks.py`) | Rules the variant adds: one function per extension point, `async def before_confirm(db, activity_id=None, **ctx)`. | Raise `HTTPException` to refuse; e.g. `activities/pharmacy/variants/pos/hooks.py`. |

### Larger modules

A module with several areas splits them, and keeps the same entry points:

- `routes/<area>.py`, each with its own `APIRouter`; `router.py` combines them
  (e.g. `general/finance`: ledger, finance, safes, wallets, expenses, periods).
- `services/<area>.py` instead of a single `service.py`.
- `models/<area>.py` and `schemas/<area>.py` instead of `models.py` / `schemas.py`
  (`models/__init__.py` may re-export the classes). `module check` accepts either form.

The general modules (the core ERP, always available) keep their historical URLs (`/sales`,
`/stock`, `/hr`…) and are not guarded by `require_module`.

## Frontend files

| File | What goes in it |
|---|---|
| `index.ts` | The module's `ModuleDefinition` (`src/framework/types.ts`): id, activity, kind, status, screens, and `widgets` (widget id → lazy component, for every widget the manifest declares), and optionally `waiting` (screen id → lazy component: one plain line of what waits there, on the home's card of a role that starts at that screen), `start` (screen id → what is started from it all day: a button at the top of the home, for whoever has the screen and its `perm`; with `sells: true` it takes the till's place there, on F2 and wherever a page says to start selling, and `without` is what it is while a feature is off), `firstSteps` (the words and the screen of each step in the module's `first_steps.py`) and `phoneRows` (widget ids that are rows of one card on a phone when the layout has them side by side). Collected by `src/framework/registry.ts` (active modules only). Menus are not here: they come from the manifest's `screens` through `/settings/screens`. |
| `samples.ts` (optional) | What the module's samples are called when they are counted, and its line in the removal dialog (`ModuleSamples` in `src/framework/types.ts`), given to `index.ts` as `samples`. |
| `api.ts` | The module's API calls (paths under `/<module_id>`). |
| `screens/README.md` | Full pages, one file each, `<Name>Page.tsx`. |
| `components/README.md` | Parts used only by this module's screens; shared parts go in `@/components`. |
| `variants/README.md` | Business modules only. Screens an activity adds to this module live in the activity: `src/activities/<activity>/variants/<module_id>/` (e.g. the pharmacy counter at `src/activities/pharmacy/variants/pos/`, imported as `@activities/pharmacy/variants/pos`). |

Settings a module draws itself are named in its `index.ts` too, under `settings` ("Settings pages" below).

Older modules keep some screens at the module root (`PosPage.tsx`) until they are reworked.

## Manifest fields

| Field | Required | Meaning |
|---|---|---|
| `id` | yes | Same as the folder name. |
| `name`, `name_en` | yes | Arabic and English names. |
| `activity` | yes | Home activity (decides the folder and the family). |
| `kind` | yes | `business`, `platform`, `integration`. |
| `status` | yes | `active` or `planned`. |
| `offered` | | `false` for a module that does nothing alone (`scheduling`): it comes with the module that depends on it, and the modules page never shows it, on or off. |
| `version` | yes | Semantic version. |
| `icon`, `description`, `description_en` | | Shown on «شكل الشغل» (Settings › How you work), except for `platform` modules, which it never lists. Say what a shop does with the module, in its own words; every finished module has both languages. |
| `dependencies` | | Module ids that must be on too (checked at startup). |
| `permissions` | | What the module's routes check: `[{"id": "pharmacy.dispense", "name": "…", "name_en": "…"}]`. Roles grant these ids; `require_perm("<id>")` checks them. The names say what the person does ("Cancels an invoice"), as someone's page shows them; `"area"` is where it stands there: `selling`, `stock`, `customers`, `website`, `money` or `management` (`platform/permissions/access.py`), or under the module's own name without one. `"roles": ["manager", "cashier"]` (optional) names the standard roles that hold it from the start (`platform/permissions/roles.py`); admin holds every one. `"about"`, `"about_en"` (optional) say in a sentence what the name doesn't, under it on that page. `"new_until": "2027-04-01"` (optional): it says «جديدة» beside its name until that day. `"feature": "attendance"` (optional): the permission is part of that feature of the module, and opens no screen while it is off. An id is declared by one module only. Every route of a new module checks one from day one: the route sweep fails otherwise (`SECURITY_STANDARDS.md` §7; only today's activity prototypes are excused, and that list only shrinks). |
| `brings_roles` | | The standard roles that mean nothing without this module: `["doctor", "nurse"]`. A shop is offered them while one that brings them is on; a role no module brings is offered everywhere. An entry can also be a role the module makes itself: `{"code", "name", "name_en", "about", "about_en", "permissions": […], "home": "<screen id>"}` (repairs: the desk and the technician). `about` is the sentence the staff page shows, `home` the screen the role starts at. |
| `screens` | | Pages the module offers: `[{"id": "<module>.<name>", "path": "/products", "label", "icon": "<lucide name>", "permission": "inventory\|purchases", "group": {"id": "stock", "label": "المخزون والتوريد"}}]`. Activities arrange them into menus (`activity.json` "menu"); a role only sees those its permissions allow (ADR-006 phase 5). `group` is optional and says where the screen belongs when no menu places it: `/settings/screens` appends a screen of an installed module that the resolved menu (the workspace's saved role layout, the activity's, or general's) does not place, into that group, or into one shared `extra` group when the screen declares none. So a menu arranges and renames screens; it never hides an installed module. `"offer": true` keeps the screen in the menu while its module is off, for whoever may switch it on (`settings`), where the activity can have the module; its route then gives an `off` page with the switch (`ModuleRoute.off`; Website uses it). `"kept": [<table>, …]` is for a screen that is being replaced: it is listed only where one of those tables holds something, so nobody new meets it and nobody loses what they kept there. |
| `widgets` | | Dashboard widgets: `[{"id": "<module>.<name>", "label", "permission", "size": "s\|m\|l"}]`; each id is registered to a component in the module's `index.ts`. |
| `forms` | | A record's form and its built-in fields, which the screen builder arranges with the workspace's custom fields: `{"product": {"label", "fields": [{"key", "label", "locked"?, "hidden"?}]}}` (`locked`: can't be hidden; `hidden`: off until the builder shows it). |
| `features`, `variations`, `retired` | | What the module can also do, on or off, and what it does in one of several ways (ADR-024). The fields and how the code asks are at the top of `app/framework/features.py`. What is part of a feature says so (`"feature": "attendance"` on a screen, a widget, a permission or a settings section), and is there while it is on; a button or a tab asks `useFeature("hr.attendance")` (`src/lib/nav.ts`). An id is for good: one that is removed goes to `retired`. |
| `variants` | business | Includes `standard` (in the module's `variants/standard/`) and each activity that adapts the module (in `app/activities/<activity>/variants/<module_id>/`). |
| `srs` | | SRS requirement ids the module implements. |
| `settings_schema` | | The old form of a module's settings, shown on no screen. Mizan's modules declare them in `settings.json` ("Settings pages" below), and the ones left here may only shrink (`test_settings_declarations.py`). `POST /modules/<id>/settings` still saves either form: only the keys sent, each checked against its type (422 otherwise; null resets a key to its default). |

## Settings pages

Everything about a setting is in its owner's folder (ADR-022 D9, D10). The owner is a module, or a part of the platform
(`platform/printing`). The frame (`framework/settings.py`, and `src/framework/settings/` in the app) draws what it is given and
names no module, page or setting, so a new one needs no change there. **One home per setting:** another page may show it as a
link (`also_on`), never as a second control. A panel may hold such links only.

`settings.json` in the backend folder:

```json
{
  "pages": [{"id": "till", "group": "selling", "order": 10, "icon": "ShoppingCart",
             "title": "الكاشير", "title_en": "Till", "intro": "…", "intro_en": "…"}],
  "sections": [{"page": "till", "id": "rules", "order": 10, "permission": "settings",
                "title": "قواعد البيع", "title_en": "Selling rules",
                "settings": [{"key": "require_active_shift", "type": "boolean", "default": true, "order": 10,
                              "label": "…", "label_en": "…", "help": "…", "help_en": "…",
                              "words": "شيفت درج فتح shift drawer open",
                              "read_by": ["core/backend/app/activities/general/modules/sales/services/checks.py"]}]}]
}
```

| Where | Keys |
|---|---|
| page | `id`, `group`, `order`, `icon` (a name in `lib/nav.ts`), `title`, `intro`; for a page its owner draws whole: `view`, `permission`, `words`; for one that is a screen elsewhere for now: `to` (its address) in place of `view`; `each` (below) |
| section | `page`, `id`, `order`, `permission` (`a\|b` for either; null for anyone signed in), `title` (a panel that is clear without one has none), `note` (a line of text; what follows a line break is drawn smaller), `settings`, `view` (drawn by the owner, below the settings), `words` when it has a view or a note, `advanced` (folded), `optional`, `beside`, `each`, `needs` (below) |
| setting | `key`, `type`, `default`, `order`, `label`, `help`, `words`, `read_by`; `permission` when it needs one more than its section's; `options` (`value`, `label`, `help`), `min`, `max`, `whole` (a number with no fraction), `unit`, `placeholder`, `suggest`, `ltr`, `also_on` (`["till/rules"]`), `to`, `now`, `beside`, `needs`, `missing`, `told`, `view`, `only` |
| types | `boolean`, `choice`, `many` (several of its `options`, kept as `"fri,sat"` in their order; `max` is how many at most), `text`, `long_text`, `number`, `hours` (from when to when, kept as `"10:00-18:00"`, or `""`), `image` (PNG, JPG or WebP up to 5 MB, below), `fact` (shown, not changed; its value may be `{"ar", "en"}`; one that never changes is its `default`), `notice` (something Mizan tells people; `told` says who), `link` (opens the screen at `to`; the owner's `values()` may say what is there now) |
| group | `id`, `order`, `title`, `folded`: declared by `platform/settings` only |

- **Every text has its `_en`.** `words` are what people call it, in both languages, for search. A page or section may be
  `"only": "on_premise"`, or `"only": "cloud"`. An owner that has nothing to set with these modules on says so in its `settings.py`: `here(active) -> bool`. A page with no `group` is a person's own (`me`): it stands at the foot of the list, and is
  the whole of Settings for whoever has no say in the shop's.
- **`told`** is a permission (`a|b` for either): the page names the people `notify_people` tells for it. `read_by` holds the file that
  tells them, and a test looks for the same permission there.
- **Several owners share a page or a panel by its id**, and none imports another: the one that gives the panel its `order`
  gives its title too. A page can belong only to an owner that is always on, or to one of the module's `dependencies`; else say
  `"optional": true`, and the section is there only while that page is.
- **`read_by`** names the files that obey the setting. A test opens them: a setting nothing reads isn't offered.
- **Values** of a module are kept for it, and read with `registry.get_settings(db, "<module>")`. Kept elsewhere (a table, a
  shared key), or by a part of the platform: `settings.py` beside it, with `async values(db) -> {key: value}` and
  `async save(db, changes, user)`, which doesn't commit and raises `framework.settings.Refused({key: (ar, en)})` for a value it
  won't take. An activity starts one with another default in its `variant.json`.
- **The first page** says in one line how each page is set. A setting whose state belongs there says it in its `now`: a switch as
  `["لازم وردية", "من غير وردية"]` (on, off), anything else as a text with `{value}` in it. What isn't declared as a setting (how many
  people, which branches) comes from the owner's `settings.py`: `async now(db) -> {page id: (ar, en)}`. What a shop has to finish
  before it works well comes from `async checks(db) -> [framework.settings.Check]`: looked up in its data, never ticked by hand.
  A shop may truly have none of it: a `Check` with `none` offers that answer («مفيش عنوان للمحل»), and the owner's
  `async none(db, has_none)` remembers it. A `Check` may name the settings still to write in `missing=("phone", "address")`: "Finish it"
  opens the page at the first, and each says what its own `missing` text says until it's written.
- **A switch about a field** (`"beside": "settings.phone"`, any owner's field in the same section) stands in a column next to it, and is off
  while the field is empty. The section's `beside` names the column (`title`), the switch on a phone (`label`) and its states (`on`, `off`).
- **A setting that means nothing without another** on its page says so: `"needs": "settings.vat_registered"` for a switch that is on,
  `"needs": "website.pickup_place=other"` for a choice that was made. A switch rests until then; anything else isn't drawn.
  A section says it for all it holds, and isn't there until then.
- **A choice of more than four** is a list to open; fewer are all in sight.
- **A section only for a shop of several branches** says `"needs": "branches"`, as a screen does (`framework/screens.py`): with one open branch
  it isn't drawn and can't be saved. What reads the setting asks `several(db)` too, so closing the second branch leaves nothing switched on.
- **A setting asked about each of several things** another page lists (a limit for each role): that page names what it lists and where,
  `"each": {"role": "roles"}` (`/settings/staff/roles`), and the asking section says `"each": "role"`. Its settings (numbers, for now) have a
  value for each, named `<owner>.<key>@<which>`: the owner's `values()` gives one for each thing it is asked about, and `save()` gets the
  changed ones by the same names. The page's view puts them where they belong with `about("role", code, name)`, and neither owner knows
  the other. One about a permission names it, `"grant": "sales:discount"`, and says in `not_granted` why it rests where that isn't given.
- **A picture** (`image`) comes to the owner's `save()` as a `data:` URL with the rest of the page: `framework.settings.picture(value)` gives its
  bytes and type, and the owner keeps it and answers with its address. `""` takes it away.
- **A preview** beside a page: the page says so in `preview` (`title`, `open`: the button on a phone, `note` and `source`: the page the rest
  comes from), and each section that makes something has its own `preview` (`title`, `note`: what isn't real in it). Its owner draws it, in
  `settings.py`: `async preview(db, section, values, lang, user) -> framework.settings.Preview(html, width, height)`, in millimetres, from
  the values on the page, saved or not. It saves nothing, and its scripts don't run. A picture of the app itself isn't paper: the section's
  `preview` names a `view` of the owner's, drawn in the app from the same values.
- **Words to tap** (`suggest`) under an empty text: what we would write for the shop is never there by itself.
- **Search** is over `words`, labels, help, options and titles, in both languages at once (`src/framework/settings/search.ts`). Ctrl+K finds
  the same things.
- **A component of its own** (`view`), for a section, or for one setting whose choices are easier to see than to read (colours): a name `"<owner>.<what>"` in the `index.ts` of the same owner,
  `settings: { "printing.roll": lazy(() => import("./settings/Roll")) }`. One that opens a single thing of a list to change it does so in
  `Editor` (`src/framework/settings/Editor.tsx`). It is given `{ values, set, problems, path, onDirty,
  onWork, about, aboutHelp }`, and `setting` when it is one setting's (`src/framework/settings/types.ts`): the page's unsaved values, and its one save bar. A view that changes
  something that isn't a setting hands it to that bar with `onWork({ count, says, save, discard })`; `says` is shown above "Save".
  A view with a page for each thing it lists calls `useWithin(title, "/settings/staff")`, so a phone's top bar says whose it is.
- **A module that is off leaves nothing:** no page, search result or address.
- **No pointless repeats:** a panel with one setting shows no heading (the frame leaves it out), and a `view` doesn't open with
  the page's title or intro again.

`GET /settings/pages` answers what one may see, with the values, how each page is set (`now`) and what is to finish (`checks`). `POST /settings/preview` draws a section from `{"section": "<page>/<section>", "lang", "values"}`, and `PUT /settings/none` keeps `{"page", "none"}`. `PUT /settings/values` saves `{"values": {"<owner>.<key>": …}}`, all or none; a
refused value is a 422 with `problems: {"<owner>.<key>": {"ar", "en"}}`. `system/core/backend/tests/test_settings_declarations.py`
holds every declaration to the rules above.

## Commands and checks

```
python manage.py module new <activity> <module_id> "<Arabic name>" --name-en "<English>" [--kind ...]
python manage.py module scaffold    # create any missing standard file (never overwrites)
python manage.py module check       # fail if a module is missing part of the structure
python manage.py module catalog     # regenerate docs/MODULE_CATALOG.md from the manifests
```

`system/erp/backend/tests/test_module_registry.py` enforces the structure: folder = id, home activity,
unique ids, frontend mirrors backend, planned modules not offered, Windows-safe names, activity
folders holding only their known parts, activities' variants adapting real modules that list
them, and that this document covers every file in the template.

`system/erp/backend/tests/test_structure.py` keeps the structure from getting worse (ADR-022 D8). It
fails on a method and path registered twice, an address that doesn't start with its module's id, a
route without a response model, platform code that imports a module, and a module that imports one
neither its `dependencies` nor a feature's `needs` name. Older violations are in `structure_baseline.json`, which may only shrink.
When you fix one (or delete a module), take it off the list, from `system/erp/backend`:
`python -m tests.structure_rules --prune`.

## Community modules (outside developers)

Developers' modules are declarative, not in this structure: a `manifest.json` (`kind:
"community"`) and `entities/*.json`, checked by `app/framework/manifest.py` and installed into
one workspace from a signed `.mzm` (ADR-007). Theme packs and whole activities use the same
package format (ADR-010). See the developer docs at `dev.allmizan.live/docs`.
