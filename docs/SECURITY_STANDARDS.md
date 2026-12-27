# Mizan ERP — Security & Access Standards

## 1. Authorization
Permissions are declared by modules and held by roles; a user acts as one assigned role at a
time, and every route checks a permission (`require_perm`), never a role name. Nobody can grant
a permission their acting role doesn't hold. Positions (job titles) describe people and grant
nothing. Details: [`USER_ROLES_AND_PERMISSIONS.md`](USER_ROLES_AND_PERMISSIONS.md). The route
sweep (§7) fails on a route that checks no permission and is on no reviewed list; the only
exception is a fixed, shrinking list of today's activity prototypes.

## 1a. The admin panel (E1-12)
- **Its session is a cookie the page cannot read.** The admin panel signs in on its own API and
  keeps no token. The session is the cookie `__Host-mizan_admin` on `admin-api.allmizan.live`,
  set as Secure, HttpOnly, SameSite=Strict, Path=/ and with no Domain. The token inside is
  signed with the admin API's key (`mizan/jwt/admin/v1`, §3) and has scope `admin`.
  - The ERP, website and owner APIs neither verify it nor take scoped tokens. The scope also
    keeps out what `SECRET_KEY` itself signed before (§3, until `LEGACY_UNTIL`).
  - The admin API takes nothing else: no bearer token and no `access_token` cookie, so a
    superadmin's ERP session does not open it.
  - Code: `app/platform/auth/admin_session.py` and `admin/backend/admin_api/routers/session.py`.
- **CSRF.** Every write carries `X-CSRF-Token`, an HMAC of the session's id under its own key
  (`mizan/admin-csrf/v1`). The panel gets it in the sign-in answer and from `GET /auth/me`, and
  keeps it in memory only. `app/middleware.py` checks it on every write that carries the admin
  cookie, whatever other headers the request has. A double-submit cookie would not do here: a
  sibling host could plant one.
- **Origins.** The admin session is taken only from a request with no `Origin` header, or from an
  origin listed in `CORS_ORIGINS` (in production, the apex and `dev.`). An origin that only
  `CORS_ORIGIN_REGEX` admits, such as a workspace's host, is refused.
- **Second step.** The password alone never gives a session or an authenticator key. Code:
  `admin/backend/admin_api/routers/session.py`, `app/platform/auth/admin_two_step.py` (the app),
  `app/platform/auth/admin_email.py` (the staff address and emailed codes), `app/platform/auth/totp.py`
  (RFC 6238, standard library only).
  - After the password, the browser holds only `__Host-mizan_admin_step`, an httpOnly cookie that
    lasts 10 minutes, works once and names the step it opens. The session cookie comes only after
    that step.
  - **An admin with an authenticator app** gives its code, or one of ten one-time recovery codes.
    An emailed code never opens their session.
  - **An admin with no app yet** gets a code at their **staff address** and signs in with it. That
    sign-in offers the app's set-up: its key is issued only then, or later from inside a session with
    a fresh emailed code. The app's first code, within 15 minutes, turns it on and shows the
    recovery codes once. The session alone cannot set up an app.
  - **The staff address** (`admin_two_step.email`) is set only by the operator, with the SQL below,
    or by a teammate on the Team page, who confirms with a code from their own app. An admin can't
    set or change their own, and the owner panel plays no part. The first emailed code accepted at
    sign-in proves it. With no address, or with no mail service on the server, an admin without an
    app can't sign in, and the panel says why. Admins with an app are not affected.
  - **It must not be the owner account's mailbox.** A platform admin's user may be linked to an owner
    account. That account's password is the admin's password, and the owner panel lets it change the
    owner address and prove the new one with a code sent there (the old address can undo it for 48
    hours, §3). So the staff address may not equal that address, case-insensitively: the Team page,
    the SQL below and the sign-in all refuse it.
  - **Emailed codes** follow the owners' rules (§4): 6 digits, valid 15 minutes, used once, 5 tries.
    Asking again replaces the previous one; at most one a minute and 3 an hour per admin and purpose
    (sign-in, set-up, confirming an action). Only a keyed hash is stored (`mizan/admin-email-code/v1`),
    in `admin_email_codes`. They go out through the owners' mail service.
  - **Storage:** table `admin_two_step`. The app's key is sealed (Fernet) with its own key,
    `mizan/admin-two-step/v1`, and the recovery codes are HMACs under `mizan/admin-recovery/v1`.
    The challenge is signed with `mizan/jwt/admin-step/v1`, so it is no session anywhere.
  - App codes: each works once. One 30-second step of clock drift is allowed either way.
  - **Limits:** 5 wrong codes per admin in 15 minutes, app and emailed codes together, then 429. The
    sign-in routes also take 10 a minute per address.
  - **Actions the session alone cannot take.** Each needs the acting admin's own code, from their
    app or, while they have none, emailed to their staff address:
    - giving someone access (Team page);
    - resetting the password of an owner account linked to a platform admin;
    - merging such an account;
    - moving a workspace so that an admin's owner link changes.

    Two actions take an app code only: setting a teammate's staff address, and resetting a teammate's
    app. New recovery codes take an app code too. An owner account linked to a platform admin can't
    be deleted until the admin's access is removed. Each action goes to the platform audit log.
  - **Who are the platform admins, and their addresses** (read-only):

    ```sh
    cd /srv/mizan && docker compose exec -T postgres psql -U mizan -d mizan -v ON_ERROR_STOP=1 -c "
      BEGIN READ ONLY;
      SELECT set_config('app.bypass', 'on', true);
      SELECT u.username, u.is_active, t.slug AS home_workspace, s.email AS staff_address,
             s.email_verified_at IS NOT NULL AS proven, s.enabled_at IS NOT NULL AS app,
             o.email AS owner_address
        FROM users u
        LEFT JOIN tenants t ON t.id = u.tenant_id
        LEFT JOIN admin_two_step s ON s.user_id = u.id
        LEFT JOIN owner_accounts o ON o.id = u.owner_account_id
       WHERE u.is_superadmin OR u.role = 'superadmin'
       ORDER BY u.username;
      ROLLBACK;"
    ```

  - **Set an admin's staff address.** This is the first step on a new server: the bootstrap's
    `platform` admin has none. It is also the fix for an address that is wrong or lost. Run it once
    per admin. It replaces any address that admin had; the new one is proven by the next sign-in.

    ```sh
    cd /srv/mizan && docker compose exec -T postgres psql -U mizan -d mizan -v ON_ERROR_STOP=1 -c "
      BEGIN;
      SELECT set_config('app.bypass', 'on', true);
      INSERT INTO admin_two_step (user_id, email)
        SELECT u.id, lower('<address>') FROM users u LEFT JOIN owner_accounts o ON o.id = u.owner_account_id
         WHERE u.username = '<username>' AND (u.is_superadmin OR u.role = 'superadmin')
           AND lower('<address>') IS DISTINCT FROM lower(o.email)
        ON CONFLICT (user_id) DO UPDATE SET email = EXCLUDED.email, email_verified_at = NULL;
      COMMIT;"
    ```

    It prints `INSERT 0 1`. `INSERT 0 0` means that no platform admin has that username, or that the
    address is their owner account's. Local compose gives the first run's `platform` admin a Mailpit
    address instead (`MIZAN_PLATFORM_EMAIL`, ignored in production).
  - **Recovery when the phone and the recovery codes are both lost:** a teammate resets the app on
    the Team page. With no teammate (one superadmin), run this on the server. It forgets that
    admin's app and recovery codes, and keeps their staff address. They sign in with their password
    and an emailed code again, and set up a new app.

    ```sh
    cd /srv/mizan && docker compose exec -T postgres psql -U mizan -d mizan -v ON_ERROR_STOP=1 -c "
      BEGIN;
      SELECT set_config('app.bypass', 'on', true);
      UPDATE admin_two_step SET secret = NULL, secret_issued_at = NULL, enabled_at = NULL, last_step = 0,
             recovery_codes = '[]'::jsonb
       WHERE user_id IN (
        SELECT id FROM users WHERE username = '<username>' AND (is_superadmin OR role = 'superadmin'));
      COMMIT;"
    ```

    It prints `UPDATE 1`. Locally, run the same SQL in `python manage.py db psql`. After a new
    `SECRET_KEY`, no stored app key, recovery code or emailed code works any more. Run the `UPDATE`
    without its `WHERE` the same way, and every admin signs in with an emailed code and sets up again.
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
- **A platform admin's login is protected inside its workspace.** It is still a `users` row of a workspace, until
  platform staff get their own table (ADR-022).
  - Neither the owner nor the admin panel can delete a workspace one lives in: the row, the staff address
    and the authenticator would go with it. The owner is only told to contact support; the reason is in the
    API's log and in the admin panel's answer.
  - The workspace's people can't reset its password, change its role or deactivate it.
  - Routes of the system API that act on every workspace (running jobs, the activities' layouts) refuse every
    ERP session (`require_admin_panel`): a password alone must not reach them. The scheduler has its own secret.
  - Code: `app/platform/auth/services/staff.py`.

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
- Not covered: the 24 prototype `/healthcare/*` screens (HLT-01..24) have their own endpoints
  without these checks; they are previews, not the clinic's records.

## 3. Cryptographic & Data Protection Controls
- Passwords hashed with bcrypt (per-password salt).
- **One key per purpose** (`app/core/keys.py`). `SECRET_KEY` itself signs nothing: each purpose has
  its own 256-bit key, HKDF-SHA256 of `SECRET_KEY` with a fixed label (`mizan/jwt/erp/v1`,
  `mizan/jwt/admin/v1`, `mizan/jwt/owner/v1`, `mizan/jwt/developer/v1`, `mizan/jwt/print/v1`,
  `mizan/owner-code/v1`, `mizan/signed-link/v1/<purpose>`, `mizan/dev-licence/v1`,
  `mizan/admin-csrf/v1`, `mizan/jwt/admin-step/v1`, `mizan/admin-two-step/v1`,
  `mizan/admin-recovery/v1`, `mizan/admin-email-code/v1`). What is made
  for one purpose never verifies for another, and one key reveals neither `SECRET_KEY` nor the
  others. Labels never change; rotating `SECRET_KEY` changes every key (everyone signs in again).
  Until `keys.LEGACY_UNTIL` (1 Feb 2027) what `SECRET_KEY` itself signed before still verifies,
  never signs; after it, the fallbacks are dead code to delete.
- Session tokens are JWTs signed with HMAC-SHA256, with the key of their API: workspace sessions
  (the system API, also those the owner and admin panels hand over), the admin API's own sessions
  (its cookie, §1a; a superadmin's ERP session does not open it, nor the other way round), owner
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
- Owner tokens carry `scope: owner` and are signed with the owner key: the ERP refuses them, and
  the owner API refuses ERP tokens.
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
   dependency tree (`require_perm`, the clinic's guards, `require_superadmin`…), or is listed with a
   reason: `SIGNED_IN` (open to every signed-in user: one's own profile, pickers that return names
   only…) or `CHECKED_INSIDE` (the handler checks the permission, or the installation's scope, itself;
   the entry names it). The only other exception is `PROTOTYPES`: today's activity prototypes, each
   module with the number of its routes that check no permission. That list only shrinks: a route
   that gains a permission lowers its module's count (a count above the routes fails too), a module at
   0 leaves, and nothing is added. So a route in a new module, in a new activity, or added to a listed
   prototype fails from its first commit, whatever it answers to random input. The tests prove it with
   a router mounted the way modules are (`test_a_module_off_the_allow_list_fails`,
   `test_a_route_added_to_a_listed_prototype_fails`).
3. **What signup offers is productised.** No activity signup offers runs a module on `PROTOTYPES`
   (its own modules, the ones signup turns on, its optional ones). Offered is
   `app.catalog.sectors.OFFERED`: every activity whose `activity.json` doesn't say `"offered": false`
   (PLAN E1-08). Website sign-up, the owner portal's new workspace and its activity change refuse the
   others (422); the admin panel can still create any. The 28 activities that run a prototype say
   `"offered": false`, so signup no longer reaches a prototype module (SYSTEM-REVIEW R7's signup gap).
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

**Activities' modules** (gym, hotel, logistics…, outside the production plan for now) answer only
workspaces that use the activity: `require_activity` is added when the module's router is mounted
(`system_api/router.py`) unless all its signed-in routes already check their module. Inside such a
workspace the ones on `PROTOTYPES` (33 modules, 372 routes on 25 Dec 2026) check no permission yet
(their manifests declare none): a known limit (SYSTEM-REVIEW R7), which may only shrink.

**Not swept:** workspace upload files are served by the `/uploads/{path}` readback route, which is swept: it checks the ERP session and the owning module's permission inside, and answers anonymous requests only for the current sign-in branding. Also not called with real records: the community modules' screens (on `CHECKED_INSIDE`: their permission is checked per screen inside the route and needs an installed package). Not swept at all: the owner, admin and website APIs.
