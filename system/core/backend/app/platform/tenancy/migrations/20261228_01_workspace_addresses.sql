-- Every name a workspace has or had as its address, once (platform/tenancy/addresses.py).
SET LOCAL lock_timeout = '3s';

CREATE TABLE IF NOT EXISTS workspace_addresses (
    slug varchar(64) PRIMARY KEY,
    tenant_id uuid REFERENCES tenants(id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_workspace_addresses_tenant_id ON workspace_addresses (tenant_id);
INSERT INTO workspace_addresses (slug, tenant_id)
SELECT slug, id FROM tenants WHERE slug IS NOT NULL ON CONFLICT (slug) DO NOTHING;
ALTER TABLE workspace_addresses ENABLE ROW LEVEL SECURITY;
ALTER TABLE workspace_addresses FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_isolation ON workspace_addresses;
CREATE POLICY tenant_isolation ON workspace_addresses
    USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
    WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');

-- Whose a name is or was is asked across workspaces. These two see past the policy for their own
-- statement only, and put the setting back.
CREATE OR REPLACE FUNCTION workspace_address(wanted text)
RETURNS TABLE (slug varchar, tenant_id uuid) LANGUAGE plpgsql AS $$
DECLARE was text := COALESCE(current_setting('app.bypass', true), '');
BEGIN
    PERFORM set_config('app.bypass', 'on', true);
    RETURN QUERY SELECT a.slug, a.tenant_id FROM workspace_addresses a WHERE a.slug = wanted;
    PERFORM set_config('app.bypass', was, true);
END $$;

CREATE OR REPLACE FUNCTION keep_workspace_address() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    was text := COALESCE(current_setting('app.bypass', true), '');
    kept boolean;
BEGIN
    PERFORM set_config('app.bypass', 'on', true);
    INSERT INTO workspace_addresses AS a (slug, tenant_id) VALUES (NEW.slug, NEW.id)
    ON CONFLICT (slug) DO UPDATE SET tenant_id = EXCLUDED.tenant_id WHERE a.tenant_id = EXCLUDED.tenant_id;
    kept := FOUND;
    PERFORM set_config('app.bypass', was, true);
    IF NOT kept THEN
        RAISE unique_violation USING MESSAGE = 'this address is or was another workspace''s',
                                     CONSTRAINT = 'workspace_addresses_pkey';
    END IF;
    RETURN NULL;
END $$;
DROP TRIGGER IF EXISTS tenants_keep_address ON tenants;
CREATE TRIGGER tenants_keep_address AFTER INSERT OR UPDATE OF slug ON tenants
    FOR EACH ROW WHEN (NEW.slug IS NOT NULL) EXECUTE FUNCTION keep_workspace_address();
