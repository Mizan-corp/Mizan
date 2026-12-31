# ADR-024: Features, variations and sizes

## Status
Proposed 2026-12-28. The owner agreed to the design the same day (`scale/DESIGN.md` in the design repository), on two conditions: it is
flexible, and the shop can turn any part on or off by hand. This is that design, checked against the code. Where they differ, this file
is the one to build from; the last section lists each difference.

Built so far: features and who may switch them (`framework/features.py`), a size picked at sign-up (`framework/sizes.py`: D8 without `extends` and `set`), and «شكل الشغل», the page for areas and their switches (`framework/shape.py`). The rest isn't. It builds on ADR-006 (activities, activation), ADR-014 (events) and ADR-022 (a module carries everything of its own).

## Context
One Mizan has to fit a kiosk and a group of twenty branches. Today the smallest thing a shop can turn on or off is a module.
Measured on master `ae68b907c`:

| What | Today |
|---|---|
| Parts of a module | Can't be turned off. HR's six tabs are written in `HrPage.tsx`, all behind the one permission `payroll` |
| Payroll without attendance | An employee on 6,000 with no attendance recorded is paid **0.00**: a day with no record is an absence (`payroll_engine.py`) |
| A module that is off | Answers 403 where a route checks. An activity's module also answers when any other module of that activity is on (`require_activity`). ADR-022 D3 replaces both, and isn't built |
| Removing a module | It is hidden, and its data stays until the shop deletes it (until 2026-12-30, outside `general`, it was deleted after 30 days: ADR-006 D2) |
| `tenants.scale` | The number of branches: `small`, `medium`, `large`, with `medium` as the default. Both portals show it, sample data uses it, and it is in every on-site licence key |
| `tenants.features` | The extra modules picked at sign-up. They are added to `active_modules` there; afterwards only one sample-data file reads the column |
| Ready-made picks | `BUSINESS_PRESETS` in `activation.py`: a core file that names modules |
| Branch | A request carries no branch of its own. A user may have several; a record has one |
| Device | The server knows none. Each browser keeps its own density and layout |
| Plans | Limit users, branches and storage. None limits a module |
| A shop's own computer | Each update runs setup again, which **puts the shop's modules back to those in its licence key**. A module the shop added goes off, one it removed comes back (tested). Fixed since, in #717 |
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
   "opens": "…", "opens_en": "…", "per": "company", "default": "on", "open_work": true, "stays": "…", "stays_en": "…"}],
"variations": [
  {"id": "visit", "name": "شكل الكشف", "name_en": "Visit form", "for": "person", "default": "general"}],
"screens": [
  {"id": "hr.attendance", "feature": "attendance", "…": "…"}]
```

- **What belongs to a feature points to it**: `"feature"` on a screen, widget, permission, settings section or first step. The feature
  doesn't list them. One list can't disagree with another, and a new kind of contribution (ADR-022 D10) needs no new list.
- **`per`** is `company` (when left out) or `branch`.
- **`needs`** names modules or features. A company feature can't need a branch one: there would be no answer to "on where?".
  The module's code may import what a feature needs (ADR-022 D5): it runs only where the feature is on, or where what the feature left is settled.
- **`stays`** says in the shop's words what can still be read when the feature is off (D5), or is `false`. The page shows it before saving.
- **An option of a variation is a folder:** `options/<variation>/<option>/option.json` with its name and picture, and its code beside it. The
  manifest names only the variation and its default, so a new specialty edits no file. Another module may add one from its own folder,
  `options/<module>.<variation>/<option>/`; it is there while that module is on.
- **An option may have `needs`**, as a feature does: paying by the day needs attendance. Picking it brings that feature and says so first. If the feature
  is off, the option isn't used, and the variation's `default` is. When the default itself needs something, the manifest names an `otherwise` that needs
  nothing.
- **An option may have `suggests`:** picking dental offers the treatment plan, already ticked. This lives only in the page. The server turns on what was
  saved, never what was suggested.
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
  sooner or later disagree with it. A module has a row here too, but it says only who switched it last, when, and whether a size did. The one function that
  changes `active_modules` for a shop writes both.
- **The size chosen** is a new column, `tenants.size`: empty for every shop of today. `tenants.scale` isn't converted: it means something else, and
  its default would make every shop "medium". It goes later, when nothing reads it. So does `tenants.features`.

**No row means the feature's `default`.** This is what lets an update change nothing:

| | `default` | A shop of today |
|---|---|---|
| A part cut out of a module that already did it | `on` | Keeps it |
| Something new | `off` | Doesn't get it, and sees one line saying it's there |

**Something new may start `on` when no live shop's way of working changes**, with the reason written beside it in the manifest (`why_on`). The first
is repairs' parts and invoice: no repairs shop was live yet, the owner approved it as how repairs work, and there was no page to turn it on.

So no update and no migration writes a row in any shop, in the cloud or on its own computer. **The one exception** is
`20261230_02_attendance_is_a_feature.sql` (HR): shops had already answered «المحل بيسجّل حضور الموظفين؟», and that answer moved to its new place,
`hr.attendance`, "no" as well as "yes". It is the shop's own answer (`source` is `hand`), not the update's, and a shop that never answered got no row. A size writes a row for every feature of its modules, on
or off, so a shop that picked one doesn't depend on defaults. CI refuses a change of `default` on master: it would turn something on or off in every
shop that has no row.

**What is on** = its module is on, and everything it `needs` is on, and the branch's row says so, else the company's row, else the default. This is
worked out when read. Removing HR therefore stops doctors' shares without writing anything, and adding HR again brings them back as they were.

### D4. The four places

| Picked for | Whose answer | Kept |
|---|---|---|
| Company | | A row |
| Branch | The branch **of the record**: this sale's, this visit's. The caller passes it | A row, else the company's |
| Person | The person **the record belongs to**: the visit's doctor, not whoever is signed in. A doctor with no user account gets the company's answer | A row, else the company's |
| Device | This browser | On the device, else the company's row |

- **A device's pick changes only the screen.** The server knows no devices and can't check one, so it accepts the same requests from a till in
  either view.
- **A record keeps the option it was made with.** A visit written on the general form opens on that form after the doctor moves to the
  dental one. The record stores the option in a column of its own.
- Any other choice is a field of the module's own record. Whether a kitchen station prints or shows a screen is a field of the station.

### D5. What off means
**A feature that is off takes on nothing new. It still finishes or undoes what it began, deletes nothing, and never hides what missing it could harm.**

| | When off |
|---|---|
| Routes | 404 with `code: "feature_off"`, beside ADR-022 D3's `module_not_installed`. Those that read what stays go on answering |
| Screens, widgets, settings, search, notices, menu entries | Not in the server's answer, so the app has nothing to show |
| Permissions | Not in the role editor, unless one still guards something that stays readable. A role that has one keeps it |
| Jobs | Skip the workspace |
| Its data | Stays, and past reports, prints and balances still read it |
| `/ext/v1` | Doesn't change. It is a frozen contract (ADR-007) and reads what is stored |

- **On routes:** `require_feature("hr.attendance")`. It checks the module too. For a branch feature it lets the request in when the
  feature is on in any branch the user reaches. The service then checks the record's own branch, and the same `feature_off` names that branch.
- **In the app:** `useFeature("hr.attendance")`, for buttons and tabs inside a page that stays. An open page doesn't hear of a change; its next
  refused request makes it fetch the list again and say why.
- **The other gates keep their own words:** not in your plan, turned off, not used in this branch, not allowed for you.
- **What was recorded stays readable where missing it could harm someone:** a lab result in a patient's file, a debt, a warranty. There, off only stops new
  work. The always-on screen shows it (the patient's file, the customer's account), its route has no `require_feature` and keeps its permission, and the
  feature declares it in `stays`.
- **Off never lets more people see something.** A check on who may see or do a thing is never part of a feature: it goes on applying to what was
  recorded. The clinic's record of who may open a file is one.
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
is shown. A feature that can leave nothing unfinished declares `"open_work": false`; saying neither is an error. A module may
have one for the whole of it (the till: an open shift), asked together with those of its features.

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

### D8. Sizes, and the page that shows them
In `activity.json`:

```json
"sizes": [
  {"id": "single", "name": "عيادة واحدة", "name_en": "One clinic", "on": ["clinic", "hr", "clinic.waiting_list"]},
  {"id": "group", "name": "مجمع عيادات", "name_en": "Group of clinics", "extends": "single",
   "on": ["clinic.doctor_shares", "hr.attendance"], "set": {"clinic.visit": "general"}}],
"areas": [
  {"id": "clinic", "name": "العيادة", "name_en": "Clinic", "modules": ["clinic", "scheduling"]}]
```

- **A size has no power of its own.** Picking one presses the switches a person could press, for the company. A guard refuses code that reads the size,
  apart from picking it and showing it.
- **It is copied when picked.** Editing its list changes only who picks it later.
- **Picking another size** first shows three lists, and an empty one isn't shown: «هيظهر», «هيستخبى», «هيتغيّر». Any line can be left as it is; that line
  then counts as changed by hand. What was changed by hand before is named under them, and stays.
- **What has unfinished work stays on** and says why. The rest of the change goes ahead.
- **A module can hide the same way.** It leaves `active_modules` with no row in `module_retention`, so its data is kept with no end date, and those that depend
  on it hide with it. **Nothing on this page deletes.** Deleting what a module left moves to «بياناتك».
- **«اللي غيّرته بإيدك»** lists each row with `source = hand`: what, when, who, and a link to its switch.
- **Areas** are the page's parts, each holding modules. A module no area names gets one of its own. An area's line comes from the first of its modules that
  writes one, `area_line(on, chosen)` in its `features.py`, in both languages and without the database; without one, it names the first two things that are on.
- **Sign-up asks** only when the activity offers two sizes or more. `BUSINESS_PRESETS` goes when «شكل الشغل» replaces the page that uses it.

**As built in step 4** (`app/framework/shape.py`, `platform/marketplace/`): areas, their switches and their closing, for modules and features. Seeing
the shop's size here, changing it and «اللي غيّرته بإيدك» are a step of their own, after sign-up asks for one; `BUSINESS_PRESETS` is gone.
- What was pressed is a list. `play` goes through it over what the shop has, and the page shows the same answer that `save` keeps. A save says what it
  expects to change, and is refused if someone else changed the shop meanwhile.
- An area also has `along`: modules that come and go with its first one and have no switch (a till's sales, a stock's purchases). `intro` is said over what
  is inside it. A module that is off alone, from before, has a line of its own until it is on. An area has its first module's name unless it writes its own.
- `area_line(on)` is in the module's `switching.py`, beside `says(db, part, on)`: what a press will do, said before it is saved. Its `open_work.py` names
  what isn't finished, and that press alone is refused.
- A module that is closed keeps a row in `module_retention` with no end date, so that turning the first one on again brings back those that closed with it.
  Its data is deleted only from «بياناتك», after saying how many of each kind go (`RECORDS` in `switching.py`), with its word typed, and a copy stays to download. Who deleted it, which part and the counts stay on «مين عمل إيه», also when a change of activity deleted it.

### D9. On a shop's own computer
- Everything above comes from the installed version and the shop's own database. Nothing needs the internet.
- **The licence key carries `workspace.size` beside `modules`, and both are read once, when the shop is first set up.** Later keys change the dates and the
  plan, and not what is on, unless support changed the shop's activity: the new activity then brings its modules (#717). `scale` stays in the key:
  installed versions read it.
- **A size the installed version doesn't know** is skipped: the shop gets its modules with each feature's default. It never stops a setup.
- **An update** needs no step of its own (D3).
- **Plans:** none limits a feature today. When the first one does, the list comes from the installed version's `plans.json` and the plan from the key. What
  happens to a feature already in use when a plan ends is decided with that feature.

### D10. Activities from outside developers
- An activity package may have `sizes` and `areas`. Today its check refuses both keys. They may name only the modules the package lists and Mizan's own features and variations.
- **Unknown names are refused in review and skipped afterwards.** Approved packages are read again whenever the store changes; an error over a feature retired
  since then would take the activity away from the shops that run it.
- A package's own modules have no features yet: they have no routes, listeners or jobs of the kind this turns off. A package can't add an option either. Both
  wait until a developer asks.

### D11. What keeps it true

| Refused | By |
|---|---|
| An unknown name, a circle in `needs`, a company feature that needs a branch one, a feature nothing points to, one silent about `open_work` or `stays`, a variation whose default needs something and names no `otherwise` | A test, over every manifest and activity |
| An id removed without being retired, or a changed `default` | CI, against the base commit, as for migrations |
| Code that reads the size, or a module that asks about another module's feature | The structure guard |
| `require_feature` on a route that devices queue for | A test, with the list of those routes |

**Each feature** is tested on and off in its module: with it off, what `stays` is still read, and by nobody new. A branch feature is tested with two branches, one off. **Each size** gets a whole day in the browser. **A mix of
switches** must start, open every menu page and close a shift: fixed mixes on every PR, random ones at night with the mix printed, so nobody's PR fails
over a mix it didn't cause.

## Order

| Step | What | Who | After |
|---|---|---|---|
| 0 | An update on a shop's computer keeps the shop's own modules (D9). **Done: #717** | M0 | |
| 1 | `framework/features.py`, the table, routes, listeners, screens, the app's hook, the guard. Tested with the scratch module of ADR-022 D12; no real module declares anything | M0 | 0, #637, #641 |
| 2 | Payroll pays a salary without attendance | settings | |
| 3 | HR cut into features, as the proof | settings | 1, 2 |
| 4 | «شكل الشغل», in place of the modules page. `BUSINESS_PRESETS` goes. **Done** | settings | 1, and its mockup approved |
| 5 | Clinics and restaurants declare features from their first PR | their lanes | 1, and ADR-022 D3: until then a module that is off answers while another of its activity is on |
| 6 | Other modules when next reworked; the till's view first | their lanes | 1 |

Until a module declares features it works exactly as today.

**HR: what the code asks of steps 2 and 3**
- `attendance` and `advances` both default to on. Shops use them today.
- `advances` is cash advances (سلفة) only. Bonuses, deductions and a till's shortage are in the same table, `hr_advances`, and must reach payroll with it off.
- Attendance can be switched in the middle of a month. The days before must not become absences, and an approved month keeps how it was counted.
- HR's six tabs are written in `HrPage.tsx`. A tab hides with `useFeature`, or becomes a screen of its own and hides by itself.

## Left out on purpose
- **Steps of one module** ("HR: simple, attendance, full"). HR has two switches. A size can list them, and a third layer of names isn't worth it yet.
- **The lists of features per module** in the design. Each is decided in its own module's PR, once it works alone and through a whole day.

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
| A module hides like a feature | Yes, but not through today's removal (D8) | That one deleted its data after 30 days, until 2026-12-30 |
| An option may need a feature | And the variation says what is used without it (D2) | Today's way of paying needs attendance, and has to stay the default |
| Off hides, but not what could harm | Each feature declares what stays, and access checks are never part of one (D2, D5) | Otherwise nobody can test it, and nothing tells the shop |
| A module's own sizes | Left out | Nothing needs them yet |
