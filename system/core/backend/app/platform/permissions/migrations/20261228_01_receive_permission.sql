-- Goods sent to a branch are confirmed there: the workspaces' own roles that move stock or sell may receive, as the
-- standard ones do (platform/permissions/roles.py).
UPDATE sys_roles SET grants = grants || '["operations:receive"]'::jsonb
 WHERE tenant_id IS NOT NULL AND (grants @> '["operations"]'::jsonb OR grants @> '["pos"]'::jsonb) AND NOT grants @> '["operations:receive"]'::jsonb;
