-- Sample records of a shop whose computer runs version 1.0.3. That version marked them (`is_demo`) and couldn't list how each
-- looked when it was made (framework/samples.py), so one the shop has since made its own would be removed with the rest.
-- Listed here as v185 listed those from before it: what looks edited has no `state` and stays the shop's. One already listed isn't touched.
INSERT INTO sample_records (tenant_id, table_name, record_id, state)
SELECT r.tenant_id, r.t, r.row ->> 'id',
       CASE WHEN r.edited THEN NULL ELSE r.row - ARRAY['id', 'tenant_id', 'created_at', 'updated_at', 'is_demo', 'balance'] END
FROM (
    SELECT w.tenant_id, 'payment_wallets' AS t, to_jsonb(w) AS row, NOT w.is_active OR COALESCE(w.phone, '') <> ''
           OR NOT w.name = ANY(ARRAY['خزينة الفرع', 'محفظة فودافون كاش', 'محفظة انستاباي']) AS edited
    FROM payment_wallets w WHERE w.is_demo
) r
ON CONFLICT (tenant_id, table_name, record_id) DO NOTHING;
