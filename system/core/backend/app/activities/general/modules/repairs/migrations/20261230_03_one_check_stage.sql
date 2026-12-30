-- Repair tickets have one list of stages in every activity (framework/stages.py ONE_LIST). Electronics called the check
-- «diagnosing» and every other shop «diagnosis»: now both do. A release before this one reads «diagnosis» in any other shop.
SET LOCAL lock_timeout = '3s';
UPDATE repair_tickets SET stage = 'diagnosis' WHERE stage = 'diagnosing';
UPDATE record_stage_events
   SET from_stage = CASE from_stage WHEN 'diagnosing' THEN 'diagnosis' ELSE from_stage END,
       to_stage = CASE to_stage WHEN 'diagnosing' THEN 'diagnosis' ELSE to_stage END
 WHERE record = 'repair_ticket' AND 'diagnosing' IN (from_stage, to_stage);
-- What the shop changed of the stage (its name, hidden, seen by customers). A shop that changed activity may have it twice:
-- the one its present activity reads stays.
DELETE FROM workspace_stages gone USING workspace_stages kept, tenants t
 WHERE gone.record = 'repair_ticket' AND kept.record = gone.record AND kept.tenant_id = gone.tenant_id AND t.id = gone.tenant_id
   AND gone.stage_id = CASE WHEN t.sector = 'electronics' THEN 'diagnosis' ELSE 'diagnosing' END
   AND kept.stage_id = CASE WHEN t.sector = 'electronics' THEN 'diagnosing' ELSE 'diagnosis' END;
UPDATE workspace_stages SET stage_id = 'diagnosis' WHERE record = 'repair_ticket' AND stage_id = 'diagnosing';
