# Background Automation & Cron Worker

جدولة وأتمتة العمليات اليومية: إغلاق الورديات التلقائي منتصف الليل، متابعة اشتراكات المستأجرين، وإنشاء التقارير والتنبيهات الدورية.

## Module ID
`automation_worker`

## Category
system

## Dependencies
core

## Jobs
`runner.JOB_REGISTRY` lists every job; the server's timers run them by group
(`deploy/server/mizan-cron.sh`). Nightly: `auto_close_shifts`, `generate_daily_metrics_digest`,
`measure_storage`, `accounting_reconciliation`, `recurring_expenses`, `idempotency_cleanup` (the
`Idempotency-Key` answers older than 7 days, every workspace: `app/framework/idempotency.purge_old`; refused checkouts' drafts older than 30 minutes:
`app/platform/site/checkout_draft.purge_expired`; open site carts 30 days after their last change,
90 when a signed-in customer last changed them, never one that became an order:
`app/platform/site/cart_retention.purge_abandoned`, #521). None deletes what a shop recorded
(`test_nothing_is_deleted_by_itself.py` lists the three tables a job may delete from).
