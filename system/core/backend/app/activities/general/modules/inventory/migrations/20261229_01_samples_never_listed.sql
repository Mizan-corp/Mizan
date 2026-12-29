-- Sample records of a shop whose computer runs version 1.0.3. That version marked them (`is_demo`) and couldn't list how each
-- looked when it was made (framework/samples.py), so one the shop has since made its own would be removed with the rest.
-- Listed here as v185 listed those from before it: what looks edited has no `state` and stays the shop's. One already listed isn't touched.
INSERT INTO sample_records (tenant_id, table_name, record_id, state)
SELECT r.tenant_id, r.t, r.row ->> 'id',
       CASE WHEN r.edited THEN NULL ELSE r.row - ARRAY['id', 'tenant_id', 'created_at', 'updated_at', 'is_demo', 'avg_cost', 'slug', 'previous_slugs'] END
FROM (
    SELECT p.tenant_id, 'products' AS t, to_jsonb(p) AS row,
           p.updated_at > p.created_at + interval '1 minute' OR EXISTS (
               SELECT 1 FROM audit_log a WHERE a.tenant_id = p.tenant_id AND a.entity_type = 'product' AND a.entity_id = p.id
               AND a.action_type <> 'inventory_discrepancy') AS edited
    FROM products p WHERE p.is_demo
    UNION ALL
    SELECT s.tenant_id, 'subcategories', to_jsonb(s), s.name <> c.name OR s.name_en IS NOT NULL
    FROM subcategories s JOIN categories c ON c.id = s.category_id WHERE s.is_demo
    UNION ALL
    SELECT c.tenant_id, 'categories', to_jsonb(c), c.name_en IS NOT NULL OR c.image_url IS NOT NULL
           OR EXISTS (SELECT 1 FROM subcategories s WHERE s.category_id = c.id AND s.is_demo AND s.name <> c.name)
    FROM categories c WHERE c.is_demo
    UNION ALL
    SELECT w.tenant_id, 'warehouses', to_jsonb(w), NOT w.is_active OR NOT w.name = ANY(ARRAY['الفرع الرئيسي', 'فرع المعادي',
               'فرع مدينة نصر', 'فرع 6 أكتوبر', 'فرع مدينة نصر الجديدة'])
    FROM warehouses w WHERE w.is_demo
) r
ON CONFLICT (tenant_id, table_name, record_id) DO NOTHING;
