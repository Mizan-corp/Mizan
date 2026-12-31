-- Money put in a safe by hand and said to be income keeps that mark, so it can be posted later as what it was (#794).
SET LOCAL lock_timeout = '3s';
ALTER TABLE safe_deposits ADD COLUMN IF NOT EXISTS income boolean NOT NULL DEFAULT false;
