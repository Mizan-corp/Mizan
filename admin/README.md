# Mizan Admin

The Mizan team's control panel: every workspace on the platform, their plans and
invoices, and everything the team changes. English, super-admins only.

| | Folder | Local | Production |
|---|---|---|---|
| Frontend | `frontend/` | `python manage.py dev admin` → http://localhost:5175 | https://allmizan.live/admin |
| API | `backend/` | `docker compose up admin-api` → :8002 | https://admin-api.allmizan.live/api |

Sign in with a platform account. On a fresh database `python manage.py db migrate`
creates `platform` / `changeme` (override with `MIZAN_PLATFORM_USERNAME` /
`MIZAN_PLATFORM_PASSWORD`). Give teammates access from the Team page.

The session is an httpOnly cookie on this API (`__Host-mizan_admin`), never a token in the
page; writes carry the session's CSRF token (`docs/SECURITY_STANDARDS.md` §1a). The API takes
no bearer token and no ERP session. The cookie is `Secure`, which browsers accept over plain http
only on `localhost`: open the local panel at http://localhost:5175, not at a LAN address.

After the password comes a second step. The password alone never opens the panel.
- **No authenticator app yet:** a 6-digit code goes to your **staff address**, and that sign-in offers
  to set up an app (a QR code, then ten one-time recovery codes). Set it up: from then on sign-in asks
  for the app's code.
- **Your staff address** is set by a teammate on the Team page (with a code from their own app) or by
  the operator with the SQL in `docs/SECURITY_STANDARDS.md` §1a. You can't set your own. It must not
  be your owner account's address: your password can change that one in the owner panel. Locally, the first run's
  `platform` account gets `platform@mizan.localhost`, and its codes land in Mailpit
  (http://localhost:8025). A teammate you add has no address until you set one.
- **Lost phone:** sign in with a recovery code, or ask a teammate to reset your app on the Team page;
  you're back to emailed codes. With no teammate, use the SQL in §1a (locally: `python manage.py db psql`).

## Pages

| Page | What it's for |
|---|---|
| **Overview** | Counts, revenue from paid invoices, weekly signups, and **Needs you**: ended trials, unpaid invoices, upgrade requests and trials ending within 7 days, each with its action |
| **Workspaces** | Search and filter every company; last-sale activity per workspace. A workspace page has its summary, plan & billing (change plan, extend trial, invoices), modules, people, activity and settings (rename, URL name, delete) |
| **Billing** | Invoices (mark paid with a transfer reference) and upgrade requests |
| **Activity** | The audit log of every change made here, as sentences |
| **Website** | allmizan.live's own visit counters (ADR-016): page views per day, pages, languages, referring sites, WhatsApp/phone clicks, demo requests and signups. Cookieless counts, no visitor data |
| **Team** | Who can use this panel and their staff addresses; give or remove access, set a teammate's address, see who has set up an app, reset a teammate's app, set up your own or make new recovery codes. Giving access and the owner actions on a platform admin's owner account take your code (from your app, or emailed while you have none); setting an address and resetting an app take an app code |
| **System** | Live database health, migration status and stored records |

Every number comes from the database. Every change is written to the activity log,
including "Open as owner" (signing in to a workspace as its owner).

## Behaviour worth knowing

- **Single-device and LAN workspaces** (ADR-005) have a **Licence** tab: its end date,
  extend it, revoke or restore it, issue an offline key (for installs that never go online),
  and the installations that have checked in (computer, OS, version, last seen, last backup).
  "Open as owner" doesn't apply to them (their data lives on site). Revoking makes the
  install read-only at its next check-in; a key already handed out keeps working offline
  until it expires. Licence keys need `LICENSE_SIGNING_KEY` on this API.

- **Suspend** closes a workspace to its own people: they can't sign in or use the API
  until it's reactivated. Platform staff keep access. Nothing is deleted.
- **Mark paid** moves the workspace to the invoiced plan, applies its limits and ends
  the trial, through `app.services.subscriptions.activate_invoice` (the same code that
  payment webhooks use).
- **Monthly revenue** counts each paying workspace's latest paid invoice (yearly ÷ 12).
  Workspaces on a paid plan without a paid invoice are shown as complimentary.
- **Delete** requires typing the workspace's URL name and removes all of its data.

## Code

- `backend/admin_api/routers/`: `overview`, `workspaces`, `billing`, `activity`,
  `team`, `system` (all under `/admoon`, all `require_superadmin`).
- `backend/admin_api/common.py`: audit logging and lookups.
- `frontend/src/`: `Shell.tsx` (navigation), `pages/`, `ui.tsx` (buttons, tables,
  dialogs, states), `lib/data.ts` (typed API + queries), `lib/format.ts` (labels,
  money, dates), `lib/activity.ts` (log entries as sentences).
