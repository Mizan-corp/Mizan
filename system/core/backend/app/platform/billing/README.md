# billing

Plans, subscription and usage in the ERP (/billing, read-only): `router.py`; `services/plan_gating.py` (limits and usage), `services/subscriptions.py`. Paying happens in the owner panel. Plan definitions: `app/catalog/plans.json` (the one plans file; `plans.py` builds `PLANS_CONFIG` from it). The monthly invoice limit counts confirmed sales invoices only (`plan_gating.counted_invoice`) and never stops a sale: from 80% of it those who run the workspace (`settings`) are told, by `services/invoice_notice.py` after each sale, in the nightly digest and on the home and plans pages.

## Paying

An invoice (`tenant_billing_invoices`) is paid in one of two ways, and `activate_invoice` does the rest for both: the plan, its limits, `paid_until`, the licence, the receipt. Reminders, the read-only state and the owner panel read `paid_until`, never how it was paid.

- **Online**, in the owner panel, when Paymob is configured (`online_payment`).
- **By agreement** (InstaPay, wallet, bank transfer, cash), recorded by our team: admin panel, workspace, Plan & billing, "Record a payment" (`services/payments.py`). `months` is what it buys (0: one-off items alone) and `items` holds the one-off items inside the amount (setup: 1,500, or 0 with a reason).

When a payment starts (`period_quote`, the same online): the same plan or a smaller one starts when the current period ends, or today if it has ended; a bigger plan starts today, and the paid time left becomes extra days on it.

**A plan without a payment** ("Change plan without a payment", or a new workspace on a paid plan) needs an end date. It is an invoice of 0 with the method `complimentary`, so it ends like any other; time that was paid for runs on after it. Plans given before v183 may have no `paid_until`: they never expire, and the admin panel marks them "No end date".

**Voiding** needs a reason and puts back the plan and dates kept in `undo`; the invoice stays, `void`. Only the latest one, never one paid online (refund it at Paymob) or recorded before v183 (nothing was kept to go back to). An on-site install keeps its signed key until it next checks in. Recording and voiding ask for the admin's password, or a code when two-step sign-in is on, and are in the activity log (`payment_recorded`, `payment_voided`).
