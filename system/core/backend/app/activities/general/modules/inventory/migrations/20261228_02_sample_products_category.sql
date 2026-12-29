-- Sample products were made with a subcategory and no category, so the product form opened with an empty
-- category and saving it took the filing off. They get their category back, those saved that way included
-- (their form never showed one to take off), and the record of how each was made says the same, so none of
-- them looks edited by its owner.
SET LOCAL lock_timeout = '3s';
UPDATE products p SET category_id = s.category_id
  FROM subcategories s
 WHERE s.id = p.subcategory_id AND p.category_id IS NULL;
UPDATE products p SET category_id = s.category_id, subcategory_id = s.id
  FROM sample_records r JOIN subcategories s ON s.tenant_id = r.tenant_id AND s.id::text = r.state->>'subcategory_id'
 WHERE r.table_name = 'products' AND r.state->>'category_id' IS NULL
   AND r.tenant_id = p.tenant_id AND r.record_id = p.id::text
   AND p.is_demo AND p.category_id IS NULL AND p.subcategory_id IS NULL;
UPDATE sample_records r SET state = jsonb_set(r.state, '{category_id}', to_jsonb(s.category_id))
  FROM subcategories s
 WHERE s.tenant_id = r.tenant_id AND s.id::text = r.state->>'subcategory_id'
   AND r.table_name = 'products' AND r.state->>'category_id' IS NULL;
