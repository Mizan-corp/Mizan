# billing

Plans, subscription and usage in the ERP (/billing, read-only): `router.py`; `services/plan_gating.py` (limits and usage), `services/subscriptions.py`. Paying happens in the owner panel. Plan definitions: `app/catalog/plans.json` (the one plans file; `plans.py` builds `PLANS_CONFIG` from it). The monthly invoice limit counts confirmed sales invoices only (`plan_gating.counted_invoice`) and never stops a sale: from 80% of it those who run the workspace (`settings`) are told, by `services/invoice_notice.py` after each sale, in the nightly digest and on the home and plans pages.
