-- The guides a shop writes for its website (models.py).
SET LOCAL lock_timeout = '3s';
CREATE TABLE IF NOT EXISTS guides (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    slug varchar(120),
    title varchar(120) NOT NULL DEFAULT '',
    title_en varchar(120) NOT NULL DEFAULT '',
    body text NOT NULL DEFAULT '',
    body_en text NOT NULL DEFAULT '',
    photo_url text,
    record_source varchar(64),
    record_id varchar(64),
    version integer NOT NULL DEFAULT 1,
    published_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    changed_at timestamptz NOT NULL DEFAULT now(),
    changed_by uuid REFERENCES users(id) ON DELETE SET NULL,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    CONSTRAINT guides_published_has_address CHECK (published_at IS NULL OR slug IS NOT NULL),
    CONSTRAINT guides_record_whole CHECK ((record_source IS NULL) = (record_id IS NULL))
);
ALTER TABLE guides ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
CREATE INDEX IF NOT EXISTS ix_guides_tenant_id ON guides (tenant_id);
CREATE INDEX IF NOT EXISTS ix_guides_changed ON guides (tenant_id, changed_at);
CREATE UNIQUE INDEX IF NOT EXISTS uq_guides_slug ON guides (tenant_id, slug);

ALTER TABLE guides ENABLE ROW LEVEL SECURITY;
ALTER TABLE guides FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON guides;
CREATE POLICY tenant_isolation ON guides
  USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
  WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
