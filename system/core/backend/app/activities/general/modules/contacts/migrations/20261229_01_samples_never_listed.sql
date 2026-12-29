-- Sample records of a shop whose computer runs version 1.0.3. That version marked them (`is_demo`) and couldn't list how each
-- looked when it was made (framework/samples.py), so one the shop has since made its own would be removed with the rest.
-- Listed here as v185 listed those from before it: what looks edited has no `state` and stays the shop's. One already listed isn't touched.
INSERT INTO sample_records (tenant_id, table_name, record_id, state)
SELECT r.tenant_id, r.t, r.row ->> 'id',
       CASE WHEN r.edited THEN NULL ELSE r.row - ARRAY['id', 'tenant_id', 'created_at', 'updated_at', 'is_demo', 'balance'] END
FROM (
    SELECT c.tenant_id, 'customers' AS t, to_jsonb(c) AS row, NOT c.name = ANY(ARRAY['محمد عبد الله', 'شركة النهضة للمقاولات', 'ورشة السباك الحديثة',
               'أحمد سيد', 'م. كريم فؤاد', 'مؤسسة البناء المتين', 'حسن إبراهيم', 'ورشة الهرم للتكييف', 'سمير رمضان',
               'شركة الأمل للتشطيبات', 'مصطفى كامل', 'ورشة النور', 'عمرو زكي', 'مؤسسة الصفوة', 'إبراهيم نجيب', 'شركة الوفاء',
               'ياسر عبد العال', 'ورشة المعادي الحديثة', 'خالد شوقي', 'تسنيم للتركيبات'])
           OR COALESCE(c.phone, '') !~ '^01[12][0-9]{1,8}$' OR COALESCE(c.address, '') <> '' OR COALESCE(c.email, '') <> ''
           OR COALESCE(c.tax_id, '') <> '' OR c.credit_limit IS NOT NULL OR NOT c.is_active
           OR COALESCE(c.extra, '{}'::jsonb) <> '{}'::jsonb AS edited
    FROM customers c WHERE c.is_demo
    UNION ALL
    SELECT s.tenant_id, 'suppliers', to_jsonb(s), NOT s.name = ANY(ARRAY['شركة الأهرام للتوريدات', 'مصنع الدلتا للبلاستك',
               'الوكيل التجاري الصيني', 'مجموعة النيل التجارية', 'مستوردون مصر', 'مصنع الشرق للمواسير', 'الشرق الأوسط للتوريدات',
               'بيت الخبرة للتوريدات', 'النور للاستيراد', 'المتحدون للتوريدات', 'توكيل تركي', 'إمبورت كو'])
           OR COALESCE(s.phone, '') !~ '^02[0-9]{1,7}$' OR COALESCE(s.address, '') <> '' OR COALESCE(s.email, '') <> ''
           OR COALESCE(s.tax_id, '') <> '' OR COALESCE(s.notes, '') <> '' OR NOT COALESCE(s.is_active, true)
           OR COALESCE(s.extra, '{}'::jsonb) <> '{}'::jsonb
    FROM suppliers s WHERE s.is_demo
) r
ON CONFLICT (tenant_id, table_name, record_id) DO NOTHING;
