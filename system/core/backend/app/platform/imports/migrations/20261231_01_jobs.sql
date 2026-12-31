SET LOCAL lock_timeout = '3s';
-- An Excel import, or undoing one, that is carried out after its press is answered (platform/imports/jobs.py).
CREATE TABLE IF NOT EXISTS import_jobs (
    id uuid PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    entity varchar(32) NOT NULL,
    kind varchar(8) NOT NULL,
    key varchar(128) NOT NULL,
    request_hash varchar(64) NOT NULL,
    file_name varchar(255),
    status varchar(8) NOT NULL DEFAULT 'waiting',
    result jsonb,
    error jsonb,
    created_by uuid,
    created_by_name varchar(128),
    created_at timestamptz NOT NULL DEFAULT now(),
    ended_at timestamptz,
    CONSTRAINT uq_import_jobs_key UNIQUE (tenant_id, entity, key)
);
CREATE INDEX IF NOT EXISTS ix_import_jobs_tenant_id ON import_jobs (tenant_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_import_jobs_going ON import_jobs (tenant_id, entity) WHERE status IN ('waiting', 'running');

ALTER TABLE import_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE import_jobs FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON import_jobs;
CREATE POLICY tenant_isolation ON import_jobs
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
