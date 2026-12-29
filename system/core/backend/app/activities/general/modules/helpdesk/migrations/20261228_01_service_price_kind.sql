-- How a service is priced (a price it starts from, one price, or a price after a look) and the icon it has on
-- the site. Every service recorded so far said "starting at".
SET LOCAL lock_timeout = '3s';
ALTER TABLE helpdesk_offerings ADD COLUMN IF NOT EXISTS price_kind varchar(16) NOT NULL DEFAULT 'starting_at';
ALTER TABLE helpdesk_offerings ADD COLUMN IF NOT EXISTS icon varchar(40) NOT NULL DEFAULT '';
ALTER TABLE helpdesk_offerings DROP CONSTRAINT IF EXISTS helpdesk_offerings_price_kind_check;
ALTER TABLE helpdesk_offerings ADD CONSTRAINT helpdesk_offerings_price_kind_check
    CHECK (price_kind IN ('starting_at','fixed','quote'));
