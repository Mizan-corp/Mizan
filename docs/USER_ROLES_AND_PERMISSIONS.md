# Mizan ERP — Roles, Positions & Permissions

One permission system (ADR-006 phase 3, `system/core/backend/app/platform/permissions/`).

## 1. Three ideas, kept apart

1. **Permissions** say what can be done. Modules declare them in their manifest
   (`"permissions": [{"id": "pharmacy.dispense", "name": "…", "name_en": "…"}]`); the core ERP's
   are short ids (`pos`, `sales`, `inventory`, `finance`, `payroll`, `users`, `settings`,
   `designer`…). Routes check them with `require_perm("<id>")`, screens with `can("<id>")`.
   There is no `"*"` and no bypass by role name.
2. **Roles** hold permissions (`sys_roles.grants`):
   - the platform's **standard roles** (`roles.py`): `admin` (every declared permission,
     community modules' and `themes.manage` included), `manager`, `cashier`, `storekeeper`,
     `accountant`, and the clinical `doctor`, `nurse`, `receptionist`, `lab_tech`, `pharmacist`;
   - each workspace's **own roles**, made on the roles screen; nobody can grant a permission their
     own acting role doesn't hold.
   A user may be assigned several roles and **acts as one at a time**; the menu, home screen and
   dashboard follow the acting role (`/settings/screens`, ADR-006 phase 5).
3. **Positions** are job titles (`activities/<activity>/positions.json`: 122 across activities,
   `general`'s inherited by all), each suggesting roles. They describe people; they grant nothing.

## 2. Clinical records

Clinical roles (`doctor`, `nurse`, `lab_tech`, `pharmacist`) are marked `is_clinical`. Access to a
patient's clinical record (encounters, diagnoses, vitals, notes, prescriptions, lab orders,
allergies, chronic conditions, blood group) is decided **per patient** (#113,
`clinic/service.py`):

| Who | Reads / writes clinical data of |
|---|---|
| `clinic:doctor` or `clinic:nurse` | The patients whose **care team** they are on (`clinic_care_team`), plus any patient opened by **break-glass** for 60 minutes |
| … with the module setting `patient_access` = `all` (small clinics) | Every patient |
| `clinic:all_patients` | Every patient |
| `clinic:dispense` without `clinic:doctor`/`clinic:nurse` (pharmacist) | Every prescription: the pharmacy queue |
| `clinic:lab` without `clinic:doctor`/`clinic:nurse` (lab technician) | Every lab order: the lab queue |
| Anyone else in the clinic (reception, billing) | No clinical data: the patient list shows demographics with clinical fields hidden; appointments, invoices and claims as before |

- The umbrella `clinic` permission does **not** open clinical records.
- A doctor joins the care team when an appointment is booked with them (`doctor_user_id`) or
  when they register the patient; `clinic:manage` holders add and remove members. Nobody can put
  **themselves** on the team of a patient they don't already reach (that is what break-glass is
  for).
- **Break-glass** (`clinic:doctor`/`clinic:nurse`): a reason of at least 10 characters opens one
  patient for 60 minutes; it is audited and notified to `clinic:privacy` holders.
- `clinic:privacy` (the privacy officer) reads the clinical access log and reviews or revokes
  break-glass grants (the clinic's «الخصوصية والوصول» tab).
- Standard roles: `manager` holds `clinic:all_patients` and `clinic:privacy`; `admin` holds every
  permission; doctors and nurses hold neither. Workspaces' own roles get them only when granted.

### Clinic actions by role (#131)

Each clinic action checks one permission (`require_clinic_*` in `clinic/router.py`,
`useClinicPerms()` on the screen). The umbrella `clinic` passes every action check; only `admin`
and `manager` hold it. The clinical roles hold their own permissions only.

| Action | Permission (any of) | doctor | nurse | receptionist | lab_tech | pharmacist | accountant | manager / admin |
|---|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| See the clinic (patient list without clinical fields, appointments, beds) | `clinic:view` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| Register / edit / delete patients, cancel and reschedule, manage care teams | `clinic:manage` | | | ✓ | | | | ✓ |
| Book an appointment | `clinic:manage`, `clinic:doctor` | ✓ | | ✓ | | | | ✓ |
| Move a patient through the queue (waiting, in consultation, completed) | `clinic:manage`, `clinic:doctor`, `clinic:nurse` | ✓ | ✓ | ✓ | | | | ✓ |
| Record an encounter, prescribe, order a lab test | `clinic:doctor` (+ patient access) | ✓ | | | | | | ✓ |
| Admit, discharge, ready a bed | `clinic:nurse`, `clinic:manage` | | ✓ | ✓ | | | | ✓ |
| Record and sign off a lab result | `clinic:lab` | | | | ✓ | | | ✓ |
| Dispense a prescription | `clinic:dispense` | | | | | ✓ | | ✓ |
| Invoices, payments, insurance claims, the summary's money figures | `clinic:billing` | | | ✓ | | | ✓ | ✓ |

- Invoice lines don't name the medication or the test: dispensing bills «صرف أدوية — روشتة RX-…»,
  a lab result «رسوم فحص مخبري — طلب LAB-…» (billing staff see invoices, not clinical data).
- Doctors no longer hold `finance`, `clinic:manage`, `clinic:billing`, `clinic:dispense` or
  `clinic:lab`; nurses no longer hold `clinic:manage`. A small clinic where the doctor also runs
  the front desk gives that user a second role (e.g. `receptionist`) or a workspace role.
- **Workspace roles and new permissions.** The standard roles are platform rows (no workspace),
  re-synced from `roles.py` by `ensure_standard_roles` when the API starts, so a change there
  reaches every workspace at once. Roles a workspace made itself (`ws-…`) are never changed by an
  update: a new permission reaches them only when the workspace's admin grants it on the roles
  screen. The personal copies migration v54 made of a standard role for users whose access
  differed (`doctor-1a2b3c4d`) are kept as they were too, except that
  `v84_clinic_role_separation` removed the umbrella `clinic` from the copies of the five clinical
  roles (keeping `clinic:view`).

## 1b. Sensitive fields (`privacy`)

A field an activity's variant or the workspace marks `sensitive` (a patient's national ID on a
pharmacy sale, a device password on a repair ticket) reads `••••` in lists and record answers
for a role without `privacy` (ERP-GAPS G4, SYSTEM-REVIEW R19); the custom-field report refuses
such a field (403). It is never printed, and reads `••••` in every Excel file, whoever has the permission. Saving a form that sends `••••` back keeps the stored value, so these users can
still edit the record and type a new value. `admin` holds `privacy` (every permission); other standard
roles and workspaces' own roles get it only when granted. Fields are edited in Settings › Fields
(`settings`).

On a repair ticket such a field reads `••••` for everyone. Whoever may open it presses «وريني» for that one
value, and each opening is a line in «مين عمل إيه». Who may is who holds `privacy`, or what the field names
in `opens_with`: the device's password opens to `repairs:manage`, and is wiped when the ticket closes. The same
people type or change it on an open ticket, which is a line there too, without what was typed.

## 1c. Notifications

A notification goes to one user, or to the whole workspace (shared: low stock, a website order, a
notice sent by hand). Everyone reads and removes their own. A shared one is read and removed per
user (`notification_user_states`): one user's «تحديد كمقروء», «قراءة الكل» or «حذف التنبيه» changes
only their own list. Sending a notice by hand (`POST /notifications/create`) and removing a shared
notification for everyone (`DELETE /notifications/{id}/everyone`) need `settings`: `admin` and
`manager` among the standard roles, and any workspace role granted it.

## 1d. The website (`site.*`)

Five permissions, one per area of the Website tab (ADR-015, E1-02 addendum); every `/site` route
needs the one for its area:

- `site.design`: pages, both Studios, media, the look and menus, every `/site/module-settings`
  route (the data the site shows), «يظهر في جوجل» and publishing.
- `site.orders`: website orders (`/site/orders`).
- `repairs:price`: give a repair its price. The standard manager role holds it (and the owner); nobody else until the owner grants it. Writing down the customer's answer needs `repairs:manage`.
- `repairs:view`, `repairs:manage`: read repair tickets; book devices, move and cancel tickets (`/repairs/tickets`, the `repairs` module). The standard manager and receptionist roles hold both; where v169 turned the module on, so do roles that held `site.orders`.
- `site.customers`: visitor accounts and their pending sign-in codes (`/site/customers`).
- `site.messages`: form messages (`/site/forms`).
- `site.settings`: delivery (`/site/delivery`).

They replaced `site.manage` (v159): a role that held it holds all five, and the owner narrows it.

## 1e. Branches

A role says what a user does; their branches (`user_warehouses`) say where, for a manager too (ADR-025). Whoever holds
`pos`, `shifts`, `shifts:own`, `sales`, `inventory`, `operations` or a manager's right works only in the branches set for
them, and in none until one is (#171).

- **«كل الفروع»** (`users.all_branches`, one tick beside their branches): a general manager. They reach every branch, those
  opened later too, and what is the whole company's: its accounts, the salaries, closing the months and the settings. Only the
  owner or somebody who has it gives it or takes it, and the last who has it keeps it. The `admin` role reads «مدير عام» with
  the tick and «مدير فرع» without it; any other role keeps its name, with «كل الفروع» beside it.
- **A right that waits for the tick** stays in the person's role and works when the tick is given: its switch is pale until then.
- **«مدير»** (`users.is_manager`) takes money out of a safe and approves for others. Somebody added as the manager's role starts with it,
  unless whoever adds them turns it off. Any other role gets it on the person's page.
- **A change works at once.** The server reads the person with every request, and an open app hears of the change with its next
  answer (`X-Access`, `lib/myAccess.ts`).
- **Money:** a branch manager runs their branch's safes, banks and wallets, and only puts money into the company's.
- **Categories of expenses and income:** whoever holds `finance` chooses one and adds one. Only a general manager (the owner, or «مدير عام»)
  changes, stops or deletes one, in a shop of one branch too: not an accountant, even one with «كل الفروع».
- **A shop of one branch** never sees the question. When the second one opens, whoever managed the shop is ticked by itself.

- **One active branch:** it is given by itself, to a new user and, when it is the workspace's first, to
  those added before it. Migration `v180_only_branch` did the same for existing users.
- **Several:** `/settings/staff` asks for them when someone is added (`POST /users`, `warehouse_ids`) and
  changes them later with the rest of their page (`PUT /users/{id}/work`: role, permissions, branches and
  manager mark together, written in the audit log). Nothing is guessed: someone without one is marked
  «من غير فرع» in the list (`needs_branch`).
- **On the till and shifts:** only the user's branches are offered (`mine` in `GET /stock/warehouses`).
  With none, the screen says so and names who can set it (`GET /users/branch-setters`).

## 1f. What the shop pays Mizan

The plan, what is used of it, and what was paid with its receipts (Settings › Plan and payments) are read by whoever holds
`settings`. There is no permission of their own yet: a manager who holds `settings` sees what the owner paid.

## 2a. Sales and the POS

| Permission | Who holds it by default | What it allows |
|---|---|---|
| `sales` / `pos` | cashier, manager, admin | Sell, read sales (in the branches the user reaches: 1e); make, edit, delete and confirm drafts |
| `quotations` / `sales` | cashier, manager, admin | Make, edit, delete and confirm quotations (the money into one's own drawer, a safe, a wallet or on credit) |
| `sales:return` | cashier, manager, admin | Full and partial returns; cash is refunded from the user's **own** open shift in the sale's branch |
| `sales:cancel` | manager, admin | Cancel a confirmed sale |
| `sales:discount` | cashier, pharmacist, manager, admin | Take something off a line or a whole sale, up to the **role's maximum**. None for a role until the shop sets one in Settings › Staff › Roles («أقصى خصم»), except for holders of `sales:override_price`: 100% |
| `sales:override_price` | manager, admin | Sell at another price than the product's, only while the POS setting `allow_price_override` is on |
| `sales:negative_stock` | manager, admin | Sell more than the branch's stock while the inventory setting `prevent_negative_stock` is on |
| `shifts` / `pos` | cashier, manager, admin (pharmacist: `pos`) | Read a drawer (current shift, summary, rows, last amount): one's own, or any in the branches a manager or a `supervise` holder reaches |
| `shifts:own` | receptionist, admin | Open and close one's own shift and print its report: for whoever takes money away from the till. No rows by hand, delivery to a safe or handing over, and no one else's shift. A shop's own roles get it only when its admin grants it; the owner is told which of them take money without it |
| `supervise` (or the manager flag with `shifts`) | manager, admin | Approve at the counter with one's password: closing a shift with a manager, revenue delivery to a safe; cancel a drawer row entered by hand (it used to rest on the manager flag alone) |

Manager approvals (POS-4) used to rest on `users.is_manager` alone. Now the approver's acting role
must hold `supervise`, or the user must be flagged a manager **and** hold `shifts` (so managers
flagged before keep approving). Ten approval requests per user every 5 minutes; five wrong passwords
by one user lock that user's approvals for 15 minutes (not their colleagues'). A drawer is handed over (`shifts`)
only to an active user holding `shifts` who works in the shift's branch.

Until v95 cancelling and returning needed only `sales`. The personal copies of the manager and cashier
roles (`manager-1a2b3c4d`, `cashier-…`) that held `sales` were given `sales:cancel` + `sales:return`
and `sales:return` respectively, so they keep what they did; workspaces' own roles (`ws-…`) that held
`sales` got both, for the same reason (their admin can take them away).

## 2b. Stock, purchases and paying suppliers

| Action | Permission | storekeeper | accountant | manager | admin |
|---|---|:-:|:-:|:-:|:-:|
| Adjustments and damage by hand, transfers, movements, valuation | `inventory` | ✓ | ✓ | ✓ | ✓ |
| Opening stock by hand | `inventory:opening` | | | ✓ | ✓ |
| Approve a count that changes recorded stock | `inventory:approve_count` | | | ✓ | ✓ |
| Dispatch and stock requests | `operations` | ✓ | | ✓ | ✓ |
| Receive goods another branch sent | `operations` or `operations:receive` (the cashier has the second) | ✓ | | ✓ | ✓ |
| Say what became of goods that didn't arrive, or came extra | `operations:approve` | | | ✓ | ✓ |
| Cancel a dispatch (the stock goes back to the source) | `operations:cancel` | | | ✓ | ✓ |
| Approve or reject a stock request (fulfilling an approved one needs `operations` and both warehouses) | `operations:approve` | | | ✓ | ✓ |
| Purchase orders, receipts, purchase returns, suppliers and their prices | `purchases` | ✓ | ✓ | ✓ | ✓ |
| Paying a supplier or charging their account, paying on receipt, a refund on a return | `finance` (with `purchases` for the order) | | ✓ | ✓ | ✓ |

**Reading the catalogue (phase B, INV-8, PUR-5).** Products, categories, subcategories, collections
and stock balances are read with any of `inventory`, `purchases`, `operations`, `pos`, `sales`,
`quotations`, `reports`, so a cashier finds what to sell (price and the branch's stock). Costs
(`cost_price`, `avg_cost`, and the cost of an invoice's line or a batch) are shown only to `inventory`,
`purchases` or `reports`; the others get `null`, at the till too (`inventory/costs.py`). A product's movement log needs `inventory`. Purchase orders, their
costs, price history, supplier prices, suggestions and a supplier's ledger need `purchases` or
`finance`. Until phase B any signed-in user read all of these with their costs. No permission was
added, so no role needed a migration: a workspace role that read products with none of these
permissions (none of the standard roles) can't any more.

Every write on stock also needs access to the warehouse (`verify_warehouse_access`: section 1e). Migration `v96_ready_stock_ops` gave workspaces' own
roles holding `inventory` the new `purchases`, and those also holding `settings` `inventory:opening`;
none got `finance` from it. `operations:cancel` is new (a dispatch couldn't be undone before), and so
is `operations:approve` (phase C, OPS-4: stock requests couldn't be approved before), so workspaces'
own roles get them only when their admin grants them. A request's maker may cancel it while it is
pending with `operations` alone. `operations:receive` is new with transfers that are confirmed where they arrive.
`operations` includes it, so it is only for who receives and doesn't send: the standard cashier has it. A role a shop made that
only sells gets it when its admin grants it.

## 3. Permissions from the extension platform

| Permission | Who holds it by default | What it allows |
|---|---|---|
| `community.manage` | admin | Install, update and remove developers' modules; issue their connection tokens; see their webhook log |
| `<developer>.<module>.<…>` | admin | Whatever an installed community module declares (e.g. who sees its screens); grantable to custom roles |
| `themes.manage` | admin | Choose the workspace's theme; install and remove theme packages |

## 4. Accounts that aren't workspace users

| Account | Signs in at | Notes |
|---|---|---|
| Owner (`owner_accounts`) | `allmizan.live/login` | Owns workspaces; in each one also has an `admin` user (ADR-004) |
| Platform team (admin panel) | `allmizan.live/admin` | The Mizan team only |
| Developer (`developer_users`) | `dev.allmizan.live/login` | Separate from owners; in a **team** as `owner` (manages members, revokes keys) or `member` (registers keys, signs) |
