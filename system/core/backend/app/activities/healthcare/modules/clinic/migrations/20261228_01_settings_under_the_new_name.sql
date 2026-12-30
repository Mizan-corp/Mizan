-- The module's id was healthcare_clinic. Its saved settings are read under the new one; the old row stays for
-- a release that goes back. Module lists, menus and removed modules' records are read under either id instead.
INSERT INTO store_settings (id, tenant_id, key, value)
SELECT gen_random_uuid(), tenant_id, 'mod_settings_clinic', value FROM store_settings
 WHERE key = 'mod_settings_healthcare_clinic'
ON CONFLICT (tenant_id, key) DO NOTHING;
