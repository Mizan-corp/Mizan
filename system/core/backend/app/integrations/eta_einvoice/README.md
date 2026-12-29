# Tax authority e-receipts (planned)

Egyptian Tax Authority (ETA) e-receipts, then e-invoices. **Set-up only for now: nothing is sent to the
authority.** The plan is [ADR-018](../../../../../../docs/decisions/ADR-018-eta-e-invoicing-plan.md).

- **Off by default.** It is on for the workspace slugs in the server's `ETA_WORKSPACES` (`*` for all). In
  every other workspace its routes answer 404. No menu, module list or price page names it: the manifest says
  `planned`, so the module engine mounts nothing, and its router and its page are named by hand
  (`system_api/router.py`, `App.tsx`) until the module is offered.
- **`service.setup`** is what the shop registered with the authority (tax number, details, branches,
  tills, connection) and which of the five steps is still missing something. Only branches that sell need
  registering: showrooms, and any branch with a sale.
- **The connection** (client ID and secret) is kept by `app/framework/tenant_secrets.py`, encrypted under
  `TENANT_SECRETS_KEY`. No route gives it back.
- **Screen:** `/eta`, `system/erp/frontend/src/integrations/eta_einvoice/screens/EtaSetupPage.tsx`, for `settings`.
- Tables: `eta_profile`, `eta_branches`, `eta_tills` (`migrations/`), and `tenant_secrets`, the platform's.
