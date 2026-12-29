-- The branch an action happened in, and one shop's rows by date.
SET LOCAL lock_timeout = '3s';
ALTER TABLE audit_log ADD COLUMN IF NOT EXISTS branch_id uuid;
CREATE INDEX IF NOT EXISTS ix_audit_log_tenant_created ON audit_log (tenant_id, created_at);
