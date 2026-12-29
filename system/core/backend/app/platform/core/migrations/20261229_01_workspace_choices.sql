-- What a workspace picked: a module's feature on or off, or the option of a variation (ADR-024 D3, framework/features.py).
-- No row means what the module's manifest says, so nothing is written here for the shops of today.
CREATE TABLE IF NOT EXISTS workspace_choices (
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    name varchar(80) NOT NULL,
    place_id uuid NOT NULL,
    value varchar(32) NOT NULL,
    source varchar(8) NOT NULL DEFAULT 'hand',
    changed_by uuid,
    changed_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (tenant_id, name, place_id)
);
ALTER TABLE workspace_choices ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
ALTER TABLE workspace_choices ENABLE ROW LEVEL SECURITY;
ALTER TABLE workspace_choices FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON workspace_choices;
CREATE POLICY tenant_isolation ON workspace_choices
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
