# billing

Plans, subscription and usage in the ERP (/billing, read-only): `router.py`; `services/plan_gating.py` (limits and usage), `services/subscriptions.py`. Paying happens in the owner panel. Plan definitions: `app/catalog/plans.json` (the one plans file; `plans.py` builds `PLANS_CONFIG` from it). The monthly invoice limit counts confirmed sales invoices only (`plan_gating.counted_invoice`), checked when a sale is made and when a draft or quotation is confirmed.
