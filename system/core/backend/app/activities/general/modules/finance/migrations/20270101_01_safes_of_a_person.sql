-- `held_by` (services/safes.py) keeps a person to one safe by a lock of its own, so the index that did goes: a later release may keep
-- one for each branch they took cash in. The release before this one works without it too. No row changes.
SET LOCAL lock_timeout = '3s';
DROP INDEX IF EXISTS uq_safes_holder;
