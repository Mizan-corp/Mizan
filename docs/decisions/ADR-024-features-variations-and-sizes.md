# ADR-024: Features, variations and sizes

## Status
Proposed 2026-12-28. The owner agreed to the design the same day (`scale/DESIGN.md` in the design repository), on two conditions: it is
flexible, and the shop can turn any part on or off by hand. This is that design, checked against the code. Where they differ, this file
is the one to build from; the last section lists each difference.

Nothing here is built. It builds on ADR-006 (activities, activation), ADR-014 (events) and ADR-022 (a module carries everything of its own).

## Context
One Mizan has to fit a kiosk and a group of twenty branches. Today the smallest thing a shop can turn on or off is a module.
Measured on master `ae68b907c`:

| What | Today |
|---|---|
| Parts of a module | Can't be turned off. HR's six tabs are written in `HrPage.tsx`, all behind the one permission `payroll` |
| Payroll without attendance | An employee on 6,000 with no attendance recorded is paid **0.00**: a day with no record is an absence (`payroll_engine.py`) |
| A module that is off | Answers 403 where a route checks. An activity's module also answers when any other module of that activity is on (`require_activity`). ADR-022 D3 replaces both, and isn't built |
| Removing a module | Outside `general`, its data is **deleted after 30 days** (`composition.purge_due`) |
| `tenants.scale` | The number of branches: `small`, `medium`, `large`, with `medium` as the default. Both portals show it, sample data uses it, and it is in every on-site licence key |
| `tenants.features` | The extra modules picked at sign-up. They are added to `active_modules` there; afterwards only one sample-data file reads the column |
| Ready-made picks | `BUSINESS_PRESETS` in `activation.py`: a core file that names modules |
| Branch | A request carries no branch of its own. A user may have several; a record has one |
| Device | The server knows none. Each browser keeps its own density and layout |
| Plans | Limit users, branches and storage. None limits a module |
| A shop's own computer | Each update runs setup again, which **puts the shop's modules back to those in its licence key**. A module the shop added goes off, one it removed comes back (tested) |
| Jobs | One central list; each runs over every workspace at once |

## Decision

### D1. The words

| Word | What it is | Example |
|---|---|---|
| **Activity** | What kind of business. Holds modules | Clinics |
| **Module** | A whole area of work, on or off | HR |
| **Feature** | Something a module can also do, on or off | Attendance |
| **Variation** | A way of doing the same thing, one picked from a list | Till: invoice or shelf |
| **Size** | A ready-made pick of all the above | One clinic, group of clinics |

- A feature adds, so two can be on together. A variation replaces, so one is picked at a time for one place (D4).
- A part with its own people, its own tables and a use without the rest is a module, not a feature. Recruitment is one.
- What a module can't work without isn't a feature, and neither is what the law or the accounts need.
- `variants/` keeps its name and its job: an activity's words, fields and setting defaults (ADR-006). The activity picks a variant; the
  shop picks a variation.

### D2. Declared in the module's folder

```json
"features": [
  {"id": "attendance", "name": "الحضور والشيفتات", "name_en": "Attendance and shifts",
   "opens": "…", "opens_en": "…", "per": "company", "default": "on", "open_work": true}],
"variations": [
  {"id": "visit", "name": "شكل الكشف", "name_en": "Visit form", "for": "person", "default": "general"}],
"screens": [
  {"id": "hr.attendance", "feature": "attendance", "…": "…"}]
```

- **What belongs to a feature points to it**: `"feature"` on a screen, widget, permission, settings section or first step. The feature
  doesn't list them. One list can't disagree with another, and a new kind of contribution (ADR-022 D10) needs no new list.
- **`per`** is `company` (when left out) or `branch`.
- **`needs`** names modules or features. A company feature can't need a branch one: there would be no answer to "on where?".
- **An option of a variation is a folder:** `options/<variation>/<option>/option.json` with its name and picture, and its code beside it. The
  manifest names only the variation and its default, so a new specialty edits no file. Another module may add one from its own folder,
  `options/<module>.<variation>/<option>/`; it is there while that module is on.
- **An id is for good**, like a migration's. Shops' choices, sizes and outside developers' packages name it. A feature that is removed
  goes to a retired list, and its id isn't used again.

### D3. Stored: one table, and only for features and variations
`workspace_choices`, owned by the platform:

| Column | |
|---|---|
| `tenant_id`, `name`, `place_id` | The key. `name` is `hr.attendance`. `place_id` is the workspace's own id for the company, else a branch's or a user's |
| `value` | `on`, `off`, or the option picked |
| `source` | `size` or `hand` |
| `changed_by`, `changed_at` | The last change. Every change also goes to `audit_log` |

**Why rows, and not one JSON column.** Two managers changing two switches at once would overwrite each other in one column. A till's late
sale is judged against the moment a feature was turned off (D7), so each needs its own time. And branches and people need their own answer
anyway. Reading costs one indexed query a request, kept for the rest of it.

- **Modules stay in `tenants.active_modules`.** Routes, events, screens, licences and both portals read it, and a second place would
  sooner or later disagree with it.
- **The size chosen** is a new column, `tenants.size`: empty for every shop of today. `tenants.scale` isn't converted: it means something else, and
  its default would make every shop "medium". It goes later, when nothing reads it. So does `tenants.features`.

**No row means the feature's `default`.** This is what lets an update change nothing:

| | `default` | A shop of today |
|---|---|---|
| A part cut out of a module that already did it | `on` | Keeps it |
| Something new | `off` | Doesn't get it, and sees one line saying it's there |

So no update and no migration writes a row in any shop, in the cloud or on its own computer. A size writes a row for every feature of its modules, on
or off, so a shop that picked one doesn't depend on defaults. CI refuses a change of `default` on master: it would turn something on or off in every
shop that has no row.

**What is on** = its module is on, and everything it `needs` is on, and the branch's row says so, else the company's row, else the default. This is
worked out when read. Removing HR therefore stops doctors' shares without writing anything, and adding HR again brings them back as they were.

### D4. The four places

| Picked for | Whose answer | Kept |
|---|---|---|
| Company | | A row |
| Branch | The branch **of the record**: this sale's, this visit's. The caller passes it | A row, else the company's |
| Person | The user **the record is about**: the visit's doctor, not the assistant who opened it. A doctor with no user account gets the company's answer | A row, else the company's |
| Device | This browser | On the device, else the company's row |

- **A device's pick changes only the screen.** The server knows no devices and can't check one, so it accepts the same requests from a till in
  either view.
- **A record keeps the option it was made with.** A visit written on the general form opens on that form after the doctor moves to the
  dental one. The record stores the option in a column of its own.
- Any other choice is a field of the module's own record. Whether a kitchen station prints or shows a screen is a field of the station.

### D5. What off means
**A feature that is off takes on nothing new. It still finishes or undoes what it began, and deletes nothing.**

| | When off |
|---|---|
| Routes | 404 with `code: "feature_off"`, beside ADR-022 D3's `module_not_installed` |
| Screens, widgets, settings, search, notices, menu entries | Not in the server's answer, so the app has nothing to show |
| Permissions | Not in the role editor. A role that has one keeps it for when the feature is on again |
| Jobs | Skip the workspace |
| Its data | Stays, and past reports, prints and balances still read it |
| `/ext/v1` | Doesn't change. It is a frozen contract (ADR-007) and reads what is stored |

- **On routes:** `require_feature("hr.attendance")`. It checks the module too. For a branch feature it lets the request in when the
  feature is on in any branch the user reaches. The service then checks the record's own branch, and the same `feature_off` names that branch.
- **In the app:** `useFeature("hr.attendance")`, for buttons and tabs inside a page that stays. An open page doesn't hear of a change; its next
  refused request makes it fetch the list again and say why.
- **The other gates keep their own words:** not in your plan, turned off, not used in this branch, not allowed for you.
- **The always-on part must work without the feature.** Hiding a screen isn't enough: with attendance off, payroll has to pay the whole month.

### D6. Listeners in other modules
A feature that is off closes its own routes, so what it announces simply stops coming. From that:

1. **A module never asks about another module's feature.** With advances off, no `hr_advance.paid` is announced, and accounting has nothing to check.
2. **A listener that is part of a feature of its own module says so**, and `events.notify` doesn't run it while the feature is off:
   `LISTENERS = {"visit.closed": of_feature("lab", on_visit_closed)}`.
3. **A listener that undoes is never part of a feature.** If points were given on a sale in May and turned off since, cancelling that sale in June still
   takes them back. It looks for what was done, and does nothing when there is none. A test refuses `of_feature` on `*.cancelled`, `*.reversed`,
   `*.reopened`, `*.returned` and `import.undoing`.
4. **A listener that keeps the books, stock or a balance right is never part of a feature.** Nothing that happened while it was off is caught up
   later, so the figures would stay wrong.

A module that can't do its own work without another says so in `needs`. The structure guard (ADR-022 D8) then accepts that import as it does one
from `dependencies`.

### D7. Turning off, and the till with no connection
**`open_work(db, branch)`**, in the module, returns what is unfinished: what it is, how many, and a link. Anything found refuses the switch and
is shown. A feature that can leave nothing unfinished declares `"open_work": false`; saying neither is an error.

**The server can't see what sits on a till.** So:

1. **How the till learns:** from `GET /pos/offline`, which it already fetches every 5 minutes and after each sale. The answer gains the features that
   are on and the options picked for its branch. With no connection it goes on with the last answer, on purpose.
2. **What it sold is accepted.** The customer has left with the goods. The server takes a sale that uses a feature now off when the till had not heard
   yet: its newest signed price is older than the switch's `changed_at`. This lasts 7 days, as offline prices and a lapsed plan already do.
3. **After that it is refused, never lost.** The sale stays on the device with the reason, and a manager can turn the feature on, send it, and turn it
   off again.
4. **`POST /sales`, and any route a device queues for, never carries `require_feature`.** A 404 there would turn each waiting sale into one to settle
   by hand (ADR-022 D7). The check is in the service, which can read the signed prices.

A feature that needs the server isn't offered while the till is offline.

### D8. Sizes
In `activity.json`:

```json
"sizes": [
  {"id": "single", "name": "عيادة واحدة", "name_en": "One clinic", "on": ["clinic", "hr", "clinic.waiting_list"]},
  {"id": "group", "name": "مجمع عيادات", "name_en": "Group of clinics", "extends": "single",
   "on": ["clinic.doctor_shares", "hr.attendance"], "set": {"clinic.visit": "general"}}]
```

- **A size has no power of its own.** Picking one presses the switches a person could press, for the company. A guard refuses code that reads the size,
  apart from picking it and showing it.
- **It is copied when picked.** Editing its list changes only who picks it later.
- **Picking another size** first shows what will appear, what will hide, and what was changed by hand, which stays. Only rows with
  `source = size` change. `open_work` applies.
- **It adds modules and never removes one.** Removing a clinic's module starts the 30 days to deletion, which breaks "off hides, never deletes". The
  page lists the modules the new size doesn't use, and each is removed by hand on its own page, as today.
- **Sign-up asks** only when the activity offers two sizes or more. `BUSINESS_PRESETS` goes when «شكل الشغل» replaces the page that uses it.

### D9. On a shop's own computer
- Everything above comes from the installed version and the shop's own database. Nothing needs the internet.
- **The licence key carries `workspace.size` beside `modules`, and both are read once, when the shop is first set up.** Later keys change the dates and the
  plan, never what is on. Today every update applies the key's modules again; that is a fault to fix before step 1, or an update would undo every
  choice made by hand. `scale` stays in the key: installed versions read it.
- **A size the installed version doesn't know** is skipped: the shop gets its modules with each feature's default. It never stops a setup.
- **An update** needs no step of its own (D3).
- **Plans:** none limits a feature today. When the first one does, the list comes from the installed version's `plans.json` and the plan from the key. What
  happens to a feature already in use when a plan ends is decided with that feature.

### D10. Activities from outside developers
- An activity package may have `sizes`. Today its check refuses the key. They may name only the modules the package lists and Mizan's own features and variations.
- **Unknown names are refused in review and skipped afterwards.** Approved packages are read again whenever the store changes; an error over a feature retired
  since then would take the activity away from the shops that run it.
- A package's own modules have no features yet: they have no routes, listeners or jobs of the kind this turns off. A package can't add an option either. Both
  wait until a developer asks.

### D11. What keeps it true

| Refused | By |
|---|---|
| An unknown name, a circle in `needs`, a company feature that needs a branch one, a feature nothing points to, one silent about `open_work` | A test, over every manifest and activity |
| An id removed without being retired, or a changed `default` | CI, against the base commit, as for migrations |
| Code that reads the size, or a module that asks about another module's feature | The structure guard |
| `require_feature` on a route that devices queue for | A test, with the list of those routes |

**Each feature** is tested on and off in its module; a branch feature with two branches, one off. **Each size** gets a whole day in the browser. **A mix of
switches** must start, open every menu page and close a shift: fixed mixes on every PR, random ones at night with the mix printed, so nobody's PR fails
over a mix it didn't cause.

## Order

| Step | What | After |
|---|---|---|
| 0 | An update on a shop's computer keeps the shop's own modules (D9) | |
| 1 | `framework/features.py`, the table, routes, listeners, screens, the app's hook, the guard. Tested with the scratch module of ADR-022 D12; no real module declares anything | #637, #641 |
| 2 | HR, as the proof (below) | 1 |
| 3 | «شكل الشغل», in place of the modules page. `BUSINESS_PRESETS` goes | 1, and its mockup approved |
| 4 | Clinics and restaurants declare features from their first PR | 1, and ADR-022 D3: until then a module that is off answers while another of its activity is on |
| 5 | Other modules when next reworked; the till's view first | 1 |

Until a module declares features it works exactly as today.

**HR**

| | |
|---|---|
| Always there | Employees, payroll, bonuses and deductions |
| `attendance`, default on | Attendance, shifts, the CSV import, lateness and overtime, their reports |
| `advances`, default on | Cash advances (سلفة) only. A till's shortage is a deduction in the same table, and must reach payroll with advances off |
| Unfinished | An earlier month with attendance that isn't approved yet; an advance not yet recovered |
| New work it can't avoid | With attendance off, payroll pays the whole month less deductions. A month is counted one way from its first day to its last, and keeps it: the month in which attendance is turned on or off is paid whole, and the page says so before saving |

## Left out on purpose
- **Steps of one module** ("HR: simple, attendance, full"). HR has two switches. A size can list them, and a third layer of names isn't worth it yet.
- **The lists of features per module** in the design. Each is decided in its own module's PR, once it works alone and through a whole day.
- **Turning a module off without removing it.** Useful, and a change to ADR-006 of its own.

## What differs from the design, and why

| The design | Here | Why |
|---|---|---|
| A new feature arrives off in every shop | A part cut out of a module defaults to on (D3) | Otherwise the HR cut would take attendance and advances from shops that use them |
| `tenants.scale` becomes the size | A new, empty column (D3) | It means the number of branches, and its default would make every shop "medium" |
| One row per thing that is on, modules too | Modules stay where they are (D3) | Much reads that list, and two would disagree |
| On-site installs get the same thing | Only once updates stop applying the key's modules (D9) | They undo the shop's own choices today |
| Rows for a device | Kept on the device (D4) | The server knows no devices |
| A feature lists its screens and permissions | They point to it (D2) | One list, for every kind of contribution |
| Options listed in the manifest, yet adding one edits no file | Each option is a folder (D2) | The two can't both hold |
| Menus follow alone | Only for a part that has its own screen. HR's tabs don't | They are written in the page |
| `require_feature` knows the branch | The service checks it (D5) | A request carries none |
| Listeners of a feature that is off don't run | Except those that undo, or keep the books right (D6) | What a feature did must still be undone after it is off |
| Changing the size hides what isn't in it | It never removes a module (D8) | Removing one deletes its data after 30 days |
| HR cut with nothing new added | Payroll learns to pay without attendance | It pays 0.00 today |
| A module's own sizes | Left out | Nothing needs them yet |
