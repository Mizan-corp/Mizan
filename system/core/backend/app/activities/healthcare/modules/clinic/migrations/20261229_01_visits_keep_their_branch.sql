-- A visit, its prescriptions, its tests and its bill keep the branch they are in.
SET LOCAL lock_timeout = '3s';
ALTER TABLE clinic_appointments ADD COLUMN IF NOT EXISTS warehouse_id uuid REFERENCES warehouses(id);
ALTER TABLE clinic_encounters ADD COLUMN IF NOT EXISTS warehouse_id uuid REFERENCES warehouses(id);
ALTER TABLE clinic_prescriptions ADD COLUMN IF NOT EXISTS warehouse_id uuid REFERENCES warehouses(id);
ALTER TABLE clinic_lab_orders ADD COLUMN IF NOT EXISTS warehouse_id uuid REFERENCES warehouses(id);
ALTER TABLE clinic_invoices ADD COLUMN IF NOT EXISTS warehouse_id uuid REFERENCES warehouses(id);
CREATE INDEX IF NOT EXISTS ix_clinic_appointments_warehouse_id ON clinic_appointments (warehouse_id);
CREATE INDEX IF NOT EXISTS ix_clinic_encounters_warehouse_id ON clinic_encounters (warehouse_id);
CREATE INDEX IF NOT EXISTS ix_clinic_prescriptions_warehouse_id ON clinic_prescriptions (warehouse_id);
CREATE INDEX IF NOT EXISTS ix_clinic_lab_orders_warehouse_id ON clinic_lab_orders (warehouse_id);
CREATE INDEX IF NOT EXISTS ix_clinic_invoices_warehouse_id ON clinic_invoices (warehouse_id);

-- A bill already paid into a branch is that branch's. The rest is known only where there is one branch; with
-- several nobody recorded it, so it stays empty.
UPDATE clinic_invoices i SET warehouse_id = s.warehouse_id FROM sales s WHERE s.id = i.sale_id AND i.warehouse_id IS NULL;
CREATE TEMP TABLE only_branch ON COMMIT DROP AS
SELECT tenant_id, min(id::text)::uuid AS id FROM warehouses GROUP BY tenant_id HAVING count(*) = 1;
UPDATE clinic_appointments r SET warehouse_id = b.id FROM only_branch b WHERE r.tenant_id = b.tenant_id AND r.warehouse_id IS NULL;
UPDATE clinic_encounters r SET warehouse_id = b.id FROM only_branch b WHERE r.tenant_id = b.tenant_id AND r.warehouse_id IS NULL;
UPDATE clinic_prescriptions r SET warehouse_id = b.id FROM only_branch b WHERE r.tenant_id = b.tenant_id AND r.warehouse_id IS NULL;
UPDATE clinic_lab_orders r SET warehouse_id = b.id FROM only_branch b WHERE r.tenant_id = b.tenant_id AND r.warehouse_id IS NULL;
UPDATE clinic_invoices r SET warehouse_id = b.id FROM only_branch b WHERE r.tenant_id = b.tenant_id AND r.warehouse_id IS NULL;
