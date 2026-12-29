SET LOCAL lock_timeout = '3s';
-- The restaurant's setup: the menu (dishes, sizes, additions, what ran out), halls and tables, and who prepares what.
-- New tables with new names; the prototypes' tables (restaurant_tables, restaurant_recipes…) are untouched.
CREATE TABLE IF NOT EXISTS restaurant_halls (
    id uuid PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    branch_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE CASCADE,
    name varchar(64) NOT NULL,
    position integer NOT NULL DEFAULT 0,
    archived boolean NOT NULL DEFAULT false
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_restaurant_halls_name ON restaurant_halls (tenant_id, branch_id, lower(name)) WHERE NOT archived;

CREATE TABLE IF NOT EXISTS restaurant_hall_tables (
    id uuid PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    branch_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE CASCADE,
    hall_id uuid NOT NULL REFERENCES restaurant_halls(id) ON DELETE CASCADE,
    name varchar(32) NOT NULL,
    seats smallint NOT NULL DEFAULT 4,
    position integer NOT NULL DEFAULT 0,
    archived boolean NOT NULL DEFAULT false,
    CONSTRAINT ck_restaurant_hall_tables_seats CHECK (seats BETWEEN 1 AND 99)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_restaurant_hall_tables_name ON restaurant_hall_tables (tenant_id, branch_id, lower(name)) WHERE NOT archived;
CREATE INDEX IF NOT EXISTS ix_restaurant_hall_tables_hall_id ON restaurant_hall_tables (hall_id);

CREATE TABLE IF NOT EXISTS restaurant_dishes (
    product_id uuid PRIMARY KEY REFERENCES products(id) ON DELETE CASCADE,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    position integer NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS restaurant_option_groups (
    id uuid PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    name varchar(64) NOT NULL,
    name_en varchar(64),
    sizes boolean NOT NULL DEFAULT false,
    at_least smallint NOT NULL DEFAULT 0,
    at_most smallint,
    CONSTRAINT ck_restaurant_option_groups_picks CHECK (at_least >= 0 AND (at_most IS NULL OR (at_most >= 1 AND at_most >= at_least)))
);

CREATE TABLE IF NOT EXISTS restaurant_options (
    id uuid PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    group_id uuid NOT NULL REFERENCES restaurant_option_groups(id) ON DELETE CASCADE,
    name varchar(64) NOT NULL,
    name_en varchar(64),
    price numeric(12, 2) NOT NULL DEFAULT 0,
    position integer NOT NULL DEFAULT 0,
    archived boolean NOT NULL DEFAULT false,
    CONSTRAINT ck_restaurant_options_price CHECK (price >= 0)
);
CREATE INDEX IF NOT EXISTS ix_restaurant_options_group_id ON restaurant_options (group_id);

CREATE TABLE IF NOT EXISTS restaurant_dish_options (
    product_id uuid NOT NULL REFERENCES restaurant_dishes(product_id) ON DELETE CASCADE,
    group_id uuid NOT NULL REFERENCES restaurant_option_groups(id) ON DELETE CASCADE,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    position integer NOT NULL DEFAULT 0,
    PRIMARY KEY (product_id, group_id)
);
CREATE INDEX IF NOT EXISTS ix_restaurant_dish_options_group_id ON restaurant_dish_options (group_id);

CREATE TABLE IF NOT EXISTS restaurant_sold_out (
    product_id uuid NOT NULL REFERENCES restaurant_dishes(product_id) ON DELETE CASCADE,
    branch_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE CASCADE,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    since timestamptz NOT NULL DEFAULT now(),
    said_by uuid REFERENCES users(id) ON DELETE SET NULL,
    PRIMARY KEY (product_id, branch_id)
);

CREATE TABLE IF NOT EXISTS restaurant_stations (
    id uuid PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    branch_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE CASCADE,
    name varchar(64) NOT NULL,
    how varchar(8),
    main boolean NOT NULL DEFAULT false,
    position integer NOT NULL DEFAULT 0,
    archived boolean NOT NULL DEFAULT false,
    CONSTRAINT ck_restaurant_stations_how CHECK (how IN ('screen', 'paper', 'both', 'none'))
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_restaurant_stations_main ON restaurant_stations (tenant_id, branch_id) WHERE main AND NOT archived;
CREATE UNIQUE INDEX IF NOT EXISTS uq_restaurant_stations_name ON restaurant_stations (tenant_id, branch_id, lower(name)) WHERE NOT archived;

CREATE TABLE IF NOT EXISTS restaurant_station_items (
    id uuid PRIMARY KEY,
    tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    branch_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE CASCADE,
    station_id uuid NOT NULL REFERENCES restaurant_stations(id) ON DELETE CASCADE,
    category_id uuid REFERENCES categories(id) ON DELETE CASCADE,
    product_id uuid REFERENCES restaurant_dishes(product_id) ON DELETE CASCADE,
    CONSTRAINT uq_restaurant_station_items_category UNIQUE (tenant_id, branch_id, category_id),
    CONSTRAINT uq_restaurant_station_items_product UNIQUE (tenant_id, branch_id, product_id),
    CONSTRAINT ck_restaurant_station_items_one CHECK ((category_id IS NULL) <> (product_id IS NULL))
);
CREATE INDEX IF NOT EXISTS ix_restaurant_station_items_station_id ON restaurant_station_items (station_id);

DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['restaurant_halls', 'restaurant_hall_tables', 'restaurant_dishes', 'restaurant_option_groups', 'restaurant_options',
                             'restaurant_dish_options', 'restaurant_sold_out', 'restaurant_stations', 'restaurant_station_items'] LOOP
        EXECUTE format('CREATE INDEX IF NOT EXISTS %I ON %I (tenant_id)', 'ix_' || t || '_tenant_id', t);
        EXECUTE format('ALTER TABLE %I ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid', t);
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
        EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid '
                       'OR current_setting(''app.bypass'', true) = ''on'') WITH CHECK (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid '
                       'OR current_setting(''app.bypass'', true) = ''on'')', t);
    END LOOP;
END $$;
