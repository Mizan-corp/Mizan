-- What a module that was turned off recorded stays until the shop deletes it (ADR-006 D2). r704 and before deleted it at night once
-- the date here had passed, so no date stays for one of them to find if it runs again.
UPDATE module_retention SET purge_after = NULL WHERE purge_after IS NOT NULL;
