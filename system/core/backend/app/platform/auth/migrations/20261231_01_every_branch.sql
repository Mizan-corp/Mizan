-- «كل الفروع» (users.all_branches): the role says what somebody manages, their branches say where, and this one mark says "in all of
-- them, the ones opened later too" (platform/permissions/branches.py). Until now a manager, who supervises and the finance rights
-- meant every branch by themselves: whoever holds one of them, or something that is the whole company's, keeps every branch.
SET LOCAL lock_timeout = '3s';
ALTER TABLE users ADD COLUMN IF NOT EXISTS all_branches boolean NOT NULL DEFAULT false;
UPDATE users u SET all_branches = true
 WHERE NOT u.all_branches AND (u.is_manager OR u.owner_account_id IS NOT NULL OR EXISTS (
    SELECT 1 FROM user_role_assignments a JOIN sys_roles r ON r.id = a.role_id
     WHERE a.user_id = u.id AND a.is_active AND jsonb_typeof(r.grants) = 'array'
       AND r.grants ?| ARRAY['supervise', 'users', 'finance', 'reports:finance', 'admin', 'settings', 'payroll', 'payroll:approve',
                             'payroll:pay', 'accounting:close', 'accounting:settings']));
