-- Appointments: who or what can be booked, their hours and time off, and the bookings.
-- btree_gist: the rule against double booking compares a resource's id and a stretch of time in one index.
SET LOCAL lock_timeout = '3s';
CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE TABLE IF NOT EXISTS scheduling_resources (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    kind varchar(16) NOT NULL,
    name varchar(160) NOT NULL,
    warehouse_id uuid REFERENCES warehouses(id),
    user_id uuid REFERENCES users(id) ON DELETE SET NULL,
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT scheduling_resources_kind_check CHECK (kind IN ('person', 'room', 'chair', 'device'))
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_scheduling_resources_user ON scheduling_resources (tenant_id, user_id) WHERE user_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS scheduling_hours (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    resource_id uuid NOT NULL REFERENCES scheduling_resources(id) ON DELETE CASCADE,
    warehouse_id uuid REFERENCES warehouses(id),
    place_id uuid REFERENCES scheduling_resources(id) ON DELETE SET NULL,
    weekday smallint NOT NULL,
    starts time NOT NULL,
    ends time NOT NULL,
    by_turn boolean NOT NULL DEFAULT false,
    slot_minutes smallint,
    most smallint,
    given jsonb NOT NULL DEFAULT '{}'::jsonb,
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT scheduling_hours_weekday_check CHECK (weekday BETWEEN 0 AND 6),
    CONSTRAINT scheduling_hours_slot_check CHECK (slot_minutes BETWEEN 1 AND 1440),
    CONSTRAINT scheduling_hours_most_check CHECK (most > 0)
);
CREATE INDEX IF NOT EXISTS ix_scheduling_hours_resource ON scheduling_hours (resource_id);

CREATE TABLE IF NOT EXISTS scheduling_closures (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    resource_id uuid REFERENCES scheduling_resources(id) ON DELETE CASCADE,
    warehouse_id uuid REFERENCES warehouses(id) ON DELETE CASCADE,
    starts_at timestamptz NOT NULL,
    ends_at timestamptz NOT NULL,
    reason varchar(160),
    created_by uuid REFERENCES users(id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT scheduling_closures_order_check CHECK (ends_at > starts_at),
    CONSTRAINT scheduling_closures_whose_check CHECK (resource_id IS NULL OR warehouse_id IS NULL)
);
CREATE INDEX IF NOT EXISTS ix_scheduling_closures_ends ON scheduling_closures (tenant_id, ends_at);

CREATE TABLE IF NOT EXISTS scheduling_services (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    product_id uuid NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    minutes smallint NOT NULL,
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT scheduling_services_minutes_check CHECK (minutes BETWEEN 1 AND 1440)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_scheduling_services_product ON scheduling_services (tenant_id, product_id);

CREATE TABLE IF NOT EXISTS scheduling_service_resources (
    service_id uuid NOT NULL REFERENCES scheduling_services(id) ON DELETE CASCADE,
    resource_id uuid NOT NULL REFERENCES scheduling_resources(id) ON DELETE CASCADE,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    PRIMARY KEY (service_id, resource_id)
);

CREATE TABLE IF NOT EXISTS scheduling_bookings (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    status varchar(16) NOT NULL,
    name varchar(160) NOT NULL DEFAULT '',
    phone varchar(32),
    customer_id uuid REFERENCES customers(id) ON DELETE SET NULL,
    warehouse_id uuid REFERENCES warehouses(id),
    resource_id uuid REFERENCES scheduling_resources(id),
    service_id uuid REFERENCES scheduling_services(id),
    day date NOT NULL,
    starts_at timestamptz,
    ends_at timestamptz,
    hours_id uuid REFERENCES scheduling_hours(id),
    turn integer,
    squeezed boolean NOT NULL DEFAULT false,
    source varchar(16),
    note text,
    arrived_at timestamptz,
    history jsonb NOT NULL DEFAULT '[]'::jsonb,
    request_key varchar(64),
    hold_key varchar(64),
    hold_until timestamptz,
    created_by uuid REFERENCES users(id) ON DELETE SET NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT scheduling_bookings_status_check
        CHECK (status IN ('held', 'requested', 'booked', 'arrived', 'started', 'done', 'cancelled', 'no_show')),
    CONSTRAINT scheduling_bookings_source_check CHECK (source IN ('desk', 'phone', 'site')),
    CONSTRAINT scheduling_bookings_time_check CHECK ((starts_at IS NULL AND ends_at IS NULL) OR ends_at > starts_at),
    CONSTRAINT scheduling_bookings_turn_check CHECK (turn IS NULL OR (hours_id IS NOT NULL AND starts_at IS NULL)),
    CONSTRAINT scheduling_bookings_hold_check
        CHECK (CASE WHEN status = 'held' THEN hold_key IS NOT NULL AND hold_until IS NOT NULL ELSE name <> '' END)
);
CREATE INDEX IF NOT EXISTS ix_scheduling_bookings_day ON scheduling_bookings (tenant_id, day);
CREATE INDEX IF NOT EXISTS ix_scheduling_bookings_customer ON scheduling_bookings (customer_id);
CREATE INDEX IF NOT EXISTS ix_scheduling_bookings_resource ON scheduling_bookings (resource_id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_scheduling_bookings_turn ON scheduling_bookings (tenant_id, hours_id, day, turn) WHERE turn IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_scheduling_bookings_request ON scheduling_bookings (tenant_id, request_key) WHERE request_key IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_scheduling_bookings_hold ON scheduling_bookings (tenant_id, hold_key) WHERE hold_key IS NOT NULL;

CREATE TABLE IF NOT EXISTS scheduling_booking_resources (
    booking_id uuid NOT NULL REFERENCES scheduling_bookings(id) ON DELETE CASCADE,
    resource_id uuid NOT NULL REFERENCES scheduling_resources(id),
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    during tstzrange NOT NULL,
    takes_time boolean NOT NULL DEFAULT true,
    PRIMARY KEY (booking_id, resource_id),
    CONSTRAINT scheduling_booking_resources_during_check CHECK (NOT isempty(during))
);
CREATE INDEX IF NOT EXISTS ix_scheduling_booking_resources_resource ON scheduling_booking_resources (resource_id);

-- On its own, not inside CREATE TABLE: a new shop's tables are made from the models first, so that statement does nothing there.
ALTER TABLE scheduling_booking_resources DROP CONSTRAINT IF EXISTS scheduling_no_double_booking;
ALTER TABLE scheduling_booking_resources ADD CONSTRAINT scheduling_no_double_booking
    EXCLUDE USING gist (resource_id WITH =, during WITH &&) WHERE (takes_time);

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['scheduling_resources', 'scheduling_hours', 'scheduling_closures', 'scheduling_services',
                             'scheduling_service_resources', 'scheduling_bookings', 'scheduling_booking_resources'] LOOP
        EXECUTE format('ALTER TABLE %I ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid', t);
        EXECUTE format('CREATE INDEX IF NOT EXISTS %I ON %I (tenant_id)', 'ix_' || t || '_tenant_id', t);
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid '
                       'OR current_setting(''app.bypass'', true) = ''on'') WITH CHECK (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid '
                       'OR current_setting(''app.bypass'', true) = ''on'')', t);
    END LOOP;
END $$;
