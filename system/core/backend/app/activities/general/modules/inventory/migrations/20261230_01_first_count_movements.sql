-- A movement of a branch's first count that found less than was recorded: opening stock put right, and no
-- shortage. Known for stocktakes by their lines, and for a count with no note of its own by the one it was given.
SET LOCAL lock_timeout = '3s';
ALTER TABLE stock_movements ADD COLUMN IF NOT EXISTS first_count boolean NOT NULL DEFAULT false;
UPDATE stock_movements m SET first_count = true
 WHERE m.movement_type::text = 'adjustment_out'
   AND ((m.ref_type = 'count' AND m.note = 'أول جرد')
        OR (m.ref_type = 'stocktake' AND EXISTS (SELECT 1 FROM stocktake_lines l
             WHERE l.tenant_id = m.tenant_id AND l.stocktake_id = m.ref_id AND l.product_id = m.product_id AND l.first)));
