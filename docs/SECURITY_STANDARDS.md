# Mizan ERP — Security & Access Standards

## 1. Authorization
Permissions are declared by modules and held by roles; a user acts as one assigned role at a
time, and every route checks a permission (`require_perm`), never a role name. Nobody can grant
a permission their acting role doesn't hold. Positions (job titles) describe people and grant
nothing. Details: [`USER_ROLES_AND_PERMISSIONS.md`](USER_ROLES_AND_PERMISSIONS.md). The route
sweep (§7) fails on a route that checks no permission and is on no reviewed list; the only
exception is a fixed, shrinking list: today the restaurant and its kitchen display.

## 1a. The admin panel (E1-12)
- **Its session is a cookie the page cannot read.** The admin panel signs in on its own API and
  keeps no token. The session is the cookie `__Host-mizan_admin` on `admin-api.allmizan.live`,
  set as Secure, HttpOnly, SameSite=Strict, Path=/ and with no Domain. The token inside is
  signed with the admin API's key (`mizan/jwt/admin/v1`, §3) and has scope `admin`.
  - The ERP, website and owner APIs neither verify it nor take scoped tokens. The scope also
    keeps out what `SECRET_KEY` itself signed before (§3, until `LEGACY_UNTIL`).
  - The admin API takes nothing else: no bearer token and no `access_token` cookie, so a
    platform admin's ERP session does not open it.
  - Code: `app/platform/auth/admin_session.py`, on `cookie_session.py` (shared with the owner panel, §4),
    and `admin/backend/admin_api/routers/session.py`.
- **CSRF.** Every write carries `X-CSRF-Token`, an HMAC of the session's id under its own key
  (`mizan/admin-csrf/v1`). The panel gets it in the sign-in answer and from `GET /auth/me`, and
  keeps it in memory only. `app/middleware.py` checks it on every write to the admin API that
  carries the admin cookie, whatever other headers the request has. An API checks only the session it
  declares (`app.state.cookie_session` in its `main.py`): on localhost the four APIs receive each
  other's cookies. A double-submit cookie would not do here: a sibling host could plant one.
- **Origins.** The admin session is taken only from a request with no `Origin` header, or from an
  origin listed in `CORS_ORIGINS` (in production, the apex and `dev.`). An origin that only
  `CORS_ORIGIN_REGEX` admits, such as a workspace's host, is refused.
- **Two-step sign-in is each admin's choice, off by default** (the owner's decision, 2026-12-27; until
  then it was required). Code: `admin/backend/admin_api/routers/session.py`,
  `app/platform/auth/admin_two_step.py`, `app/platform/auth/totp.py` (RFC 6238, standard library only).
  - **Off:** the username and password open the session. Nothing else is asked, and the panel doesn't urge
    anyone to turn it on. Whoever learns the password has the panel, from anywhere: use a long one that
    isn't used elsewhere.
  - **On** (`admin_two_step.enabled_at` is set): after the password, the browser holds only
    `__Host-mizan_admin_step`, an httpOnly cookie that lasts 10 minutes and works once. The session comes
    only after a code from the admin's authenticator app, or one of ten one-time recovery codes. Whoever
    holds only that cookie gets no session and no app key, and can't change the setting.
  - **Turning it on,** on the panel's Account page: the password, then the app's key and the recovery
    codes, shown once. It stays off until a code from the app arrives, within 15 minutes.
  - **Turning it off:** the password and a code from the app, or a recovery code. The key and the recovery
    codes are forgotten.
  - **Storage:** table `admin_two_step`. The app's key is sealed (Fernet) with its own key,
    `mizan/admin-two-step/v1`, and the recovery codes are HMACs under `mizan/admin-recovery/v1`.
    The challenge is signed with `mizan/jwt/admin-step/v1`, so it is no session anywhere. Its columns
    `email` and `email_verified_at`, and the table `admin_email_codes`, are from the emailed codes used
    before that decision; nothing reads them.
  - App codes: each works once. One 30-second step of clock drift is allowed either way.
- **Limits on guessing.** The sign-in routes take 10 tries a minute per address. Wrong codes, and wrong
  passwords typed inside a session, count together per admin: 5 in 15 minutes, then 429.
- **Platform staff have accounts of their own** (ADR-022, v174): the table `platform_staff`, in no workspace.
  One person may also hold an owner account and a workspace login. Those are other rows with other passwords,
  and nothing done to one reaches another: not a reset, not the workspace being deleted. No flag or role on a
  `users` row opens the panel. Code: `app/platform/auth/services/platform_staff.py`.
- **The password** is changed on the Account page: the current one, and a code while two-step is on. Every
  other session ends.
- **Actions the session alone cannot take.** Each needs the acting admin's own proof: a code from their app
  while their two-step is on, their password while it is off.
  - adding a teammate (Team page);
  - giving a teammate a new, temporary password;
  - turning a teammate's two-step sign-in off.
- **The platform audit log** records each of these actions, every sign-in (and whether a code was used),
  two-step turned on or off, and password changes.
- **On the server:**
  - **Who are the platform admins** (read-only):

    ```sh
    cd /srv/mizan && docker compose exec -T postgres psql -U mizan -d mizan -v ON_ERROR_STOP=1 -c "
      BEGIN READ ONLY;
      SELECT set_config('app.bypass', 'on', true);
      SELECT p.username, p.full_name, p.is_active, s.enabled_at IS NOT NULL AS two_step
        FROM platform_staff p LEFT JOIN admin_two_step s ON s.user_id = p.id
       ORDER BY p.username;
      ROLLBACK;"
    ```

  - **Password lost:** a teammate gives them a temporary one on the Team page. With no teammate, this
    prints one and ends their sessions (it changes nothing else):

    ```sh
    cd /srv/mizan && docker compose exec -T "api-$(cat active-slot)" python -m app.platform.auth.services.platform_staff <username>
    ```

  - **Phone and recovery codes both lost:** a teammate turns it off on the Team page. With no teammate
    (one admin), run this. They sign in with their password again.

    ```sh
    cd /srv/mizan && docker compose exec -T postgres psql -U mizan -d mizan -v ON_ERROR_STOP=1 -c "
      BEGIN;
      SELECT set_config('app.bypass', 'on', true);
      UPDATE admin_two_step SET secret = NULL, secret_issued_at = NULL, enabled_at = NULL, last_step = 0,
             recovery_codes = '[]'::jsonb
       WHERE user_id = (SELECT id FROM platform_staff WHERE lower(username) = lower('<username>'));
      COMMIT;"
    ```

    It prints `UPDATE 1`. Locally, run the same SQL in `python manage.py db psql`. After a new
    `SECRET_KEY`, no stored app key or recovery code works any more: run the `UPDATE` without its `WHERE`
    the same way.
  - **On-site installs** have no admin panel or admin API (`app/onprem/server.py` serves the system
    API and the ERP only), so none of this applies there. Their database gets the empty tables.
- **Limits.** The panel still shares its origin with the website and the owner panel (ADR-008).
  A script that runs there can use the session while the panel is open, but it can no longer
  carry the token away. The Content-Security-Policy limits which scripts run there. A separate
  origin for the panel would close the rest.
- **Content-Security-Policy.** nginx sends one for every app: `deploy/server/nginx.conf`. What
  each app allows, and why, is in `deploy/server/README.md`. Scripts come only from the app's
  own files. On the website they also come from the inline code of the build, by hash, and from
  Google's tag after consent.

## 2. Clinical Isolation
- Medical records are enforced **per patient** on the server, in the clinic module (`/clinic/*`,
  #113): a doctor or nurse reads and writes only the records of patients whose care team they are
  on, unless they hold `clinic:all_patients` or the workspace sets `patient_access` to `all`.
  With `?patient_id` a refused read is a 403; lists return only reachable patients' rows. Writes
  (encounters, prescriptions, lab orders, and changing a patient's allergies, chronic conditions
  or blood group) need the same access.
- Reception and billing never receive clinical fields: the patient list and record are returned
  with allergies, chronic conditions and blood group set to `null` and `clinical_access: false`.
- Pharmacy and lab work queues: non-clinicians holding `clinic:dispense` / `clinic:lab` see every
  prescription / lab order (logged as `queue`).
- **Break-glass**: time-limited (60 minutes), one patient, mandatory reason, audited, notified to
  `clinic:privacy` holders, reviewable and revocable (`clinic_access_grants`).
- Every read that returns clinical data writes one row to `clinic_access_log` (user, patient or
  `NULL` for a list, resource, how access was granted, row count); `clinic:privacy` reads it.
- Not covered: the routers of the planned hospital modules (`/healthcare/*`, HLT-01..24) have none of
  these checks. They are never mounted, and their preview screens were removed.

## 3. Cryptographic & Data Protection Controls
- Passwords hashed with bcrypt (per-password salt).
- **One key per purpose** (`app/core/keys.py`). `SECRET_KEY` itself signs nothing: each purpose has
  its own 256-bit key, HKDF-SHA256 of `SECRET_KEY` with a fixed label (`mizan/jwt/erp/v1`,
  `mizan/jwt/admin/v1`, `mizan/jwt/owner/v1`, `mizan/jwt/developer/v1`, `mizan/jwt/print/v1`,
  `mizan/owner-code/v1`, `mizan/signed-link/v1/<purpose>`, `mizan/dev-licence/v1`,
  `mizan/admin-csrf/v1`, `mizan/jwt/admin-step/v1`, `mizan/admin-two-step/v1`,
  `mizan/admin-recovery/v1`). What is made
  for one purpose never verifies for another, and one key reveals neither `SECRET_KEY` nor the
  others. Labels never change; rotating `SECRET_KEY` changes every key (everyone signs in again).
  Until `keys.LEGACY_UNTIL` (1 Feb 2027) what `SECRET_KEY` itself signed before still verifies,
  never signs; after it, the fallbacks are dead code to delete.
- **Workspaces' secrets for other services** (`app/framework/tenant_secrets.py`, table `tenant_secrets`):
  the tax authority's client ID and secret first. They are encrypted with Fernet under `TENANT_SECRETS_KEY`,
  a server secret of its own, so rotating `SECRET_KEY` doesn't lose them.
  - Each value is sealed with its workspace and name: a row copied to another workspace doesn't open there.
  - No route returns a value. A screen gets the date it was saved, when it ends and an ID's last 4 characters.
  - Without the key (32 characters or more), Mizan's cloud refuses to save one. On-site installs and
    development use a key derived from their own `SECRET_KEY`.
  - **To rotate:** put the new key first (`TENANT_SECRETS_KEY=new,old`). Drop the old one once every value
    has been saved again. Lost, each workspace types its details in again. Keep a copy off the server,
    apart from the database backups: together they open the secrets.
- Session tokens are JWTs signed with HMAC-SHA256, with the key of their API: workspace sessions
  (the system API, also those the owner and admin panels hand over), the admin API's own sessions
  (its cookie, §1a; an ERP session does not open it, whoever holds it, nor the other way round), owner
  sessions, developer sessions and print tokens. They carry a token id: signing out revokes it
  (`revoked_tokens`) and a password change ends every earlier session (#77). Tokens also carry a
  scope (workspace, `admin`, `owner`, `developer`, `print`) and each API refuses the others'. A print token
  opens only documents, and each document still checks its own permission and branch
  (`app/platform/printing`); every text a document prints is HTML-escaped.
- Machine tokens (installation tokens `mzx_`, CLI tokens `mzd_`) are random, shown once, and
  stored only as SHA-256.
- Owners' email codes (#71, #72) are 6 random digits stored only as an HMAC (their own key),
  valid 15 minutes, single use, locked after 5 wrong tries, limited to one a minute and three an
  hour per owner; reset codes go only to a verified address, and "forgot password" answers the
  same whether the account exists or not.
- An owner's email changes only with the current password; the new address is pending (the old
  one in force) until its code proves it, and the old address can undo the change for 48 hours
  (signed single-use link: the old address back, every session ended, the password voided).
  Owner accounts linked to platform staff never get a reset code (ADR-004).
- Sensitive patient identifiers (Egyptian National ID, Passport) masked in non-clinical views (e.g., `2980101****512`).

## 3a. Workspace isolation
- Every workspace table is `TenantScoped` and has row-level security; while a workspace is bound,
  queries run as the `mizan_app` role, which can't bypass RLS (see `DATABASE_DESIGN.md`).
- Cross-workspace reads (scheduler, token lookups) switch the bypass on for one transaction and
  off before binding a workspace. Tests check that two workspaces with the same module or theme
  never see each other's records.
- Tables without a workspace column of their own (`user_warehouses`) are reached only through a
  row that has one: a user's branches are set only for a user of the bound workspace, to its own
  branches (404 otherwise).

## 3b. Sessions and public sites (ADR-021 D10 "Origins")
Public sites run on their own hosts (`PUBLIC_SITE_HOST`, `{slug}-c.allmizan.live` in production) and
will run scripts: the site runtime and, after consent, the owner's analytics. Those hosts are
same-site with the APIs, so a shop page's credentialed `fetch` to `api.allmizan.live` carries the
visitor's API session cookie. Two rules keep an ERP session out of a site's reach
(`app/core/origins.py`):
- **Cookies are host-only.** No backend sets a cookie with a `Domain` attribute. The session
  (`access_token`) and `csrf_token` stay on the API host that set them; a visitor's cart and account
  cookies stay on the site host. `tests/test_site_origins.py` scans every `set_cookie` in the five
  backends, and the frontends for cookie writes with a domain. The only one is the marketing site's
  clean-up of Google Analytics' own cookies after consent is withdrawn.
- **Cookies are Secure by one rule.** Every `set_cookie` decides Secure with
  `app.core.cookies.secure_cookie(request)`. On the cloud that is always (`COOKIE_SECURE=always`);
  elsewhere it follows the visitor's https. A `__Host-` cookie is always Secure, because the prefix
  requires it. `tests/test_cookie_secure.py` scans every `set_cookie`.
- **The APIs' CORS never answers a site host.** All four APIs, whatever `CORS_ORIGINS` and
  `CORS_ORIGIN_REGEX` allow, give a site host's origin no `Access-Control-Allow-Origin` and no
  `Access-Control-Allow-Credentials`, refuse its preflight (400), and leave the error handler's
  answer bare. The site's own pages need no CORS: their forms and links go to their own host.
- **Keep `PUBLIC_SITE_HOST` off the ERP's hosts.** A pattern that also matches the ERP's or the
  panels' hosts (`{slug}.allmizan.live`) makes them site hosts, and they lose their CORS answer.
  Production's `{slug}-c.allmizan.live` does not overlap the ERP's `<workspace>.allmizan.live`, except
  for a workspace whose URL name ends in `-c`: its subdomain is already the site of the workspace
  without the suffix (nginx serves it as one).

## 4. Owner Accounts & Payments (ADR-004)
- **The owner's session is a cookie no page can read** (E1-12). It is `__Host-mizan_owner` on
  `owner-api.allmizan.live`, with the same attributes, CSRF token (`mizan/owner-csrf/v1`) and origin rule
  as the admin's (§1a). The origin rule covers reads too: workspace and shop hosts are same-site with
  the owner API, so the browser sends the cookie from their pages.
  - The token inside has scope `owner` and is signed with `mizan/jwt/owner/v2`. The owner API takes
    nothing else: no bearer token and no ERP session. The ERP refuses it.
  - **Signing in.** Passwords are checked on the system API and signup is on the website API, but a
    `__Host-` cookie can only be set by its own host. So `/account/login`, `/account/password/reset`
    and signup answer with a one-time code, and the page trades it at the owner API's
    `POST /account/session`. The code lasts 60 seconds, works once (`revoked_tokens`), is taken only
    from the panels' own origins, dies when the owner's sessions are ended, and never goes in a URL.
  - **The website** learns who is signed in from `GET /account/me`, and asks only when a sign-in left
    the mark `mizan_owner_here` in this browser. The mark opens nothing. Visitors' pages send no request
    with cookies (ADR-016).
  - Opening a workspace still hands an ERP token over in the URL fragment (ADR-003).
  - Code: `app/platform/auth/owner_session.py`, `owner_api/routers/account.py`,
    `system/core/frontend/src/lib/ownerMark.ts`.
- Paymob callbacks are verified with HMAC-SHA512 over Paymob's field list before anything is
  activated, and recorded once per Paymob transaction id (idempotent). Plans change only through
  `activate_invoice`, never from inside a workspace.

## 5. On-Site Installs & Licences (ADR-005)
- **Platform signing key.** Licences, release offers (`MZR1`) and developer certificates (`MZD1`)
  are signed with Ed25519 (`LICENSE_SIGNING_KEY`, set only on the owner, admin and website APIs in
  production). It is the platform's most sensitive secret: leaked, anyone can mint licences and
  certify developer keys; lost, every install needs an update with a new public key. Keep an
  offline copy. The production public key is built into the app (`app.platform.licensing.keys`);
  outside production a development key derived from `SECRET_KEY` (its own label) is used, which
  production installs never accept.
- **Offline enforcement.** An expired or revoked licence makes the install read-only (sign-in and
  licence endpoints still work). A copied key can't be prevented offline; installs are visible
  to the admin panel once they check in, and a licence is bound to one computer (#92).
- **Database.** The bundled PostgreSQL listens on `127.0.0.1` only, with SCRAM passwords
  generated per install; it is never exposed to the network.
- **Network.** Single device listens on `127.0.0.1` only. LAN serves HTTPS with a certificate
  authority generated per install (server certificates ≤ 397 days, renewed automatically);
  on Windows the firewall rule admits the local subnet only.
- **Files.** `config.json` (database password, secret key) is readable by the service account
  only. On Windows, setup grants explicit access to the data folder (installing account and
  SYSTEM) and read/execute on the PostgreSQL programs, because PostgreSQL drops administrator
  rights when it starts.
- **Data stays on site.** Check-ins send the installation id, host name, OS, version and last
  backup time, never business data. Cloud backup will be opt-in and encrypted (#117).

## 6. The Developer Platform (ADR-007, ADR-010)
- **Nothing outside runs inside Mizan.** Community modules, theme packs and activity packages are
  declarative (JSON and assets); developers' logic runs on their own servers. Code modules wait
  for isolated containers.
- **Packages are signed.** A `.mzm` carries the developer's Ed25519 signature over every file's
  hash and Mizan's certificate for that key; installs verify both offline, refuse any changed file,
  and refuse a module id outside the key's team. Cloud installs also refuse keys revoked in the
  portal. Package size ≤ 4 MB; only known file types and paths (no `..`, no absolute paths).
- **Owners approve access.** A module's scopes are shown in plain Arabic before install (new ones
  marked on updates); nothing installs without approving all of them. Its own records need no
  scope; everything else (customers, sales, stock…) is by scope, read-only unless a `:write`
  scope says otherwise.
- **Installation tokens** reach one workspace and its approved scopes only (`/ext/v1`, 240/min);
  issuing a new one or uninstalling ends the old one at once.
- **Webhooks** go only to public HTTPS hosts, signed with the installation's secret and a
  timestamp (replays older than five minutes are to be rejected by the receiver;
  `mizan_sdk.verify_webhook` does). Against SSRF (`app/platform/community/events.py`): the name is
  resolved once and every address must be public (no loopback, private, link-local, shared
  `100.64.0.0/10`, cloud metadata or multicast address, also not inside an IPv4-mapped, NAT64,
  6to4 or Teredo IPv6 address); the POST connects to one of exactly those addresses, with TLS and
  `Host` still for the name, so a name that changes its answer cannot redirect the connection;
  redirects are not followed (a 3xx is a failed attempt). There is no egress proxy: these checks
  are the boundary.
- **Themes can't inject code or break layouts**: only known tokens, strict colour, font and length
  formats, readable contrast; values are checked again in the browser before becoming CSS. A
  theme reaches no data.
- **Developer accounts** are separate from owner accounts; team owners manage members and revoke
  keys; CLI tokens can be revoked one by one; a password change ends every portal session.

## 7. The route security sweep (every route, every run)
`system/erp/backend/tests/test_route_security_sweep.py` checks every route of the system API the same
way, in about a minute (helpers in `tests/route_sweep.py`):

1. **Inventory.** Each route is protected by its dependency tree (an ERP sign-in through
   `get_current_user`, a print token through `get_print_user`, an installed module's installation
   token) or is on the `PUBLIC` allow-list with a reason. A new route that is neither fails the test,
   so no route becomes public by accident. Anything else mounted (static files, the API's own docs
   pages) is on `NOT_API_ROUTES` with a reason.
2. **Every route checks a permission** (no database, `test_every_route_checks_a_permission_or_is_listed`).
   A route behind a sign-in, a print token or an installation token has a permission check in its
   dependency tree (`require_perm`, the clinic's guards…), or is listed with a
   reason: `SIGNED_IN` (open to every signed-in user: one's own profile, pickers that return names
   only…) or `CHECKED_INSIDE` (the handler checks the permission, or the installation's scope, itself;
   the entry names it). The only other exception is `PROTOTYPES`: activity prototypes, each
   module with the number of its routes that check no permission. It is empty now, and it only shrinks: a route
   that gains a permission lowers its module's count (a count above the routes fails too), a module at
   0 leaves, and nothing is added. So a route in a new module, in a new activity, or added to a listed
   prototype fails from its first commit, whatever it answers to random input. The tests prove it with
   a router mounted the way modules are (`test_a_module_off_the_allow_list_fails`,
   `test_a_route_added_to_a_listed_prototype_fails`).
3. **What signup offers is productised.** No activity signup offers runs a module on `PROTOTYPES`
   (its own modules, the ones signup turns on, its optional ones). Offered is
   `app.catalog.sectors.OFFERED`: every activity whose `activity.json` doesn't say `"offered": false`
   (PLAN E1-08). Website sign-up, the owner portal's new workspace and its activity change refuse the
   others (422); the admin panel can still create any. An activity that isn't finished says
   `"offered": false`, so signup never reaches a prototype module (SYSTEM-REVIEW R7's signup gap).
4. **Anonymous.** Every signed-in route answers 401 without a session.
5. **Calling every route without permissions.** A user whose role holds no permission calls every
   signed-in route, with random ids and minimal bodies built from the OpenAPI schema. A route with a
   permission check in its dependency tree must answer 401/403; a `CHECKED_INSIDE` route must refuse
   (a 4xx); `SIGNED_IN` routes and the prototypes' may answer.
6. **No 500.** That user, then the workspace's admin, call every route: nothing answers 500, and no
   general module relies on the database refusing the input (an unknown id, a text too long).
7. **Isolation.** Workspace B is filled (a sale, a customer, a supplier, a product, an expense, an
   employee, a purchase order, ledger entries, and a record through every create route); workspace
   A's admin calls every GET route with B's ids. A record route answers 403/404, and no answer carries
   the id of any of B's rows or B's marker text.

**Adding a route.** Protect it with a dependency: `require_perm("<permission>")` for anything that
changes or reveals data. Only when it is meant for everyone:
- without a session: add `("GET", "/path/{param}")` to `PUBLIC` with the reason and how the route
  protects itself (a signed token, a secret header, a rate limit), and bind no workspace's data;
- for every signed-in user: add it to `SIGNED_IN` with the reason, and return nothing sensitive
  (balances, costs, salaries, phone numbers of customers: only to who holds the permission);
- when the permission can only be checked in the handler (it depends on the record, like a print
  document's branch or an installed module's screen): add it to `CHECKED_INSIDE`, naming the check.
A route that must not be called with generated input goes in `SKIP` with the reason. The lists are
checked too: an entry for a route that no longer exists, or that gained a permission, fails.

**A new activity or module** passes from day one: its modules declare permissions in their manifests
and every route checks one. Never add it to `PROTOTYPES`, never raise a count there, and never offer at
signup an activity that runs a module on that list: give the prototype's routes permissions first,
then lower or remove its entry.

**Activities' modules** (restaurant, pharmacy, clinic) answer only workspaces that use the activity: `require_activity` is added when the module's router is mounted
(`system_api/router.py`) unless all its signed-in routes already check their module. Every route
checks a permission as well: the restaurant's and the kitchen display's came last, and the 31 other
prototypes were removed (ADR-023).

**Not swept:** workspace upload files are served by the `/uploads/{path}` readback route, which is swept: it checks the ERP session and the owning module's permission inside, and answers anonymous requests only for the current sign-in branding. Also not called with real records: the community modules' screens (on `CHECKED_INSIDE`: their permission is checked per screen inside the route and needs an installed package). Not swept at all: the owner, admin and website APIs.
