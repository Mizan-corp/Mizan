# Plan promises review

Status: open, needs the owner's decision. Tracked in the linked GitHub issue.
Source of every plan fact: `system/core/backend/app/catalog/plans.json` (one plans file since #448).
Checked against `origin/master` on 24 December 2026.

The pricing, landing and signup pages, the owner panel and the admin panel all print the
features listed in `plans.json`. Billing enforces only three numeric limits (`max_users`,
`max_branches`, `max_storage_mb`). The monthly invoices (`max_monthly_sales`) never stop a sale: the
owner and managers get a notice at 80% and at the limit. Every other line is copy.
This file lists the lines that are not backed by code, or that disagree with what the product
does, so each one can be kept, built, reworded or removed.

## Backed by code (no action needed)

The invoices are counted and told, never enforced (27 December 2026); the rest is enforced.

| Plan | Limit | Where it is enforced |
| --- | --- | --- |
| Trial | 3 users, 1 branch, 100 confirmed sales invoices a month, 1 GB | `platform/billing/plans.py` (built from `plans.json`), `plan_gating.py` |
| Starter | 5 users, 1 branch, 500 invoices, 5 GB | same |
| Pro | 15 users, 3 branches, 5,000 invoices, 20 GB | same |
| Enterprise | 99,999 users, 999 branches, 9,999,999 invoices (shown as unlimited), **100 GB** | same |

## Lines to decide

| # | Plan | Line as published (AR / EN) | Backed by code? | Notes | Decision needed |
| --- | --- | --- | --- | --- | --- |
| 1 | Enterprise | «100 جيجابايت تخزين» / "100 GB storage" | Yes (100 GB enforced) | Before #448 the pages said «غير محدود» while billing enforced 100 GB. The pages now say 100 GB. | Keep 100 GB, or raise the enforced limit. |
| 2 | Enterprise | «خادم VPS مخصص مع عزل أمني فائق» / "Dedicated VPS with strong security isolation" | No | Every cloud workspace runs on the shared production server ("homie"). No provisioning flow exists. | Build a provisioning path, sell it as a manual service, or remove. |
| 3 | Enterprise | «نطاق مخصص (Custom Domain) وشهادة SSL خاصة» / "Custom domain with its own SSL certificate" | No | Sites are served on `*.allmizan.live` hosts. No custom-domain mapping or certificate issuance exists. | Build (domain verification + certificate + routing), offer manually, or remove. |
| 4 | Enterprise | «ترخيص نسخة سطح مكتب أوفلاين (.exe)» / "Offline desktop licence (.exe)" | Partly | Installers exist (`installers.yml`, `mizan-releases`), but no licence is tied to the Enterprise plan. | Tie the desktop build to the plan (licence check), or reword as "available on request". |
| 5 | Enterprise | «مدير حساب تقني ودعم مخصص» / "Technical account manager and dedicated support" | No (service promise) | A human service, nothing to enforce in code. | Confirm the company can deliver it, or remove. |
| 6 | Pro | «دعم فني عبر واتساب والهاتف» / "Support over WhatsApp and phone" | No (service promise) | Nothing restricts support channels by plan. | Confirm, or make support channels the same for all plans. |
| 7 | Pro | «إدارة الرواتب وشؤون الموظفين (HR)» / "Payroll and staff management (HR)" | No | HR and payroll are available on every plan; nothing restricts them to Pro. Listing them only under Pro suggests Starter lacks them. | Gate HR to Pro in code, or list HR on Starter too. |
| 8 | Starter | «طباعة إيصالات حرارية 80mm/58mm» / "80mm/58mm thermal receipt printing" | **No for 58 mm** | Printing produces A4 and 80 mm only; the 58 mm setting is stored but not used (found during the 22 Dec storefront work, see PR #416's notes and the POS page copy). | Build 58 mm printing, or change the line to 80 mm. |
| 9 | Pro | «بيانات كل منشأة معزولة ومحمية» / "Each business's data isolated and protected" | Yes, but for every plan | Tenant isolation (row-level security) applies to all workspaces. Listing it under Pro suggests the others are not isolated. | Move to all plans, or remove from the comparison. |
| 10 | All | Legal pages say "14 days" as plain text (`website/frontend/src/features/legal/documents.ts`, trial and refund sections) | Matches today | Not read from `plans.json`, so a future trial-length change would leave the legal text stale. The refund window (14 days) is a separate rule. | Read the trial length from `plans.json` in the legal pages, or accept the manual sync. |

## How to apply a decision

- Copy changes: edit `plans.json` only; every surface reads it.
- Enforcement changes: `platform/billing/plans.py` and `plan_gating.py` read the same file; add a
  test in `tests/test_plans_single_source.py` style for any new enforced line.
