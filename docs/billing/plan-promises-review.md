# Plan promises review

Status: decided by the owner on 28 December 2026; what is still open is at the end.
Source of every plan fact: `system/core/backend/app/catalog/plans.json` (one plans file since #448).
Checked against `origin/master` on 28 December 2026.

The pricing, landing and signup pages, the owner panel and the admin panel all print the
features listed in `plans.json`. Billing enforces only three numeric limits (`max_users`,
`max_branches`, `max_storage_mb`). The monthly invoices (`max_monthly_sales`) never stop a sale: the
owner and managers get a notice at 80% and at the limit. Every other line is copy.
This file records what was decided about those lines, and what is still open.

## Backed by code (no action needed)

The invoices are counted and told, never enforced (27 December 2026); the rest is enforced.

| Plan | Limit | Where it is enforced |
| --- | --- | --- |
| Trial | 3 users, 1 branch, 100 confirmed sales invoices a month, 1 GB | `platform/billing/plans.py` (built from `plans.json`), `plan_gating.py` |
| Starter | 5 users, 1 branch, 500 invoices, 5 GB | same |
| Pro | 15 users, 3 branches, 5,000 invoices, 20 GB | same |
| Enterprise | 99,999 users, 999 branches, 9,999,999 invoices (shown as unlimited), **100 GB** | same |

## Decided on 28 December 2026

| Plan | Price a month | Price a year (10 months) | How it's bought |
| --- | --- | --- | --- |
| Starter | 449 EGP | 4,490 EGP | By agreement on WhatsApp or by phone until online payment is live |
| Pro | 899 EGP | 8,990 EGP | Same |
| Enterprise | No list price: «كلّمنا» / "Contact us" | Same | Contact only; the owner API refuses a quote or a checkout for it |

- **Setup by our team:** 1,500 EGP once, free for the first 5 shops. To end the offer, set
  `setup.first_shops_free` to `null` in `plans.json`; its line goes from every screen.
- **Removed, nothing backs them:** the dedicated server, the custom domain with its certificate, the
  account manager, the kitchen display listed as "coming soon".
- **On every plan:** the website (cloud version), the install on the shop's own computers, staff and
  payroll, each business's data kept apart, support over WhatsApp and phone. They were listed under
  one plan as if the others lacked them.
- **Limits:** unchanged. Enterprise storage stays at the enforced 100 GB.

## Paying today

Online payment is off (no Paymob keys), so the owner panel's plan buttons open WhatsApp with the plan
and the workspace written out. Once the payment is agreed and received, a platform admin uses
**Change plan** in the admin panel. That has limits:

- It creates no invoice and no receipt, and sets no end date: the plan runs until someone changes it.
- "Mark as paid" needs a pending invoice, and only the online checkout creates one.
- It doesn't move an ended paid period, so it can't renew one.
- Setup has nowhere to be recorded.

## Still open

- The legal pages (`website/frontend/src/features/legal/documents.ts`) write "14 days" as plain text
  instead of reading `plans.json`. The terms and the refund policy say payment is by agreement; the
  privacy policy still names Paymob.

## How to apply a decision

- Copy changes: edit `plans.json` only; every surface reads it.
- Enforcement changes: `platform/billing/plans.py` and `plan_gating.py` read the same file; add a
  test in `tests/test_plans_single_source.py` style for any new enforced line.
