"""Mizan's tracked migrations: the ordered MIGRATIONS list, the foundation SQL and mizan_app's grants.

The entries written here are history and take no new one: a new migration is a file in its owner's own
folder, `migrations/<yyyymmdd>_<nn>_<what>.sql` (ADR-022 D11, app/framework/migrations.py). Those files are
added at the end, so MIGRATIONS is the whole list.

Data only (no database driver), so manage.py can read it with the standard library. The one
executor that applies it is app.db.migrate.
"""
from pathlib import Path

from app.framework.migrations import module_migrations

MIGRATIONS_DIR = Path(__file__).resolve().parent / "sql"

def split_statements(sql: str):
    """Split on top-level semicolons with PostgreSQL lexing rules:
    single-quoted strings ('' escape, standard_conforming_strings=on
    semantics), double-quoted identifiers, dollar-quoted blocks
    ($$...$$ and $tag$...$tag$), -- line comments and nested /* */ block
    comments all protect their contents; first-opened wins, so a quote inside
    a comment or a -- inside a string never changes the split. A semicolon in
    a comment never ends a statement: v116 carried one inside a -- comment and
    a fresh migrate died executing the comment prose as SQL.
    Boundary: E'' escape strings and standard_conforming_strings=off are not
    special-cased; the shipped-migration guard in test_split_statements.py
    pins that migrations use neither."""
    import re as _re
    stmts, buf = [], []
    i, n = 0, len(sql)
    while i < n:
        ch = sql[i]
        # Line comment: copy through the newline; semicolons inside never split.
        if ch == "-" and sql[i:i + 2] == "--":
            end = sql.find("\n", i)
            if end == -1:
                buf.append(sql[i:])
                i = n
            else:
                buf.append(sql[i:end + 1])
                i = end + 1
            continue
        # Block comment, nested per PostgreSQL rules.
        if ch == "/" and sql[i:i + 2] == "/*":
            depth = 1
            j = i + 2
            while j < n and depth:
                if sql[j:j + 2] == "/*":
                    depth += 1
                    j += 2
                elif sql[j:j + 2] == "*/":
                    depth -= 1
                    j += 2
                else:
                    j += 1
            buf.append(sql[i:j])
            i = j
            continue
        # Single-quoted string, '' is an escaped quote.
        if ch == "'":
            j = i + 1
            while j < n:
                if sql[j] == "'":
                    if sql[j + 1:j + 2] == "'":
                        j += 2
                        continue
                    j += 1
                    break
                j += 1
            buf.append(sql[i:j])
            i = j
            continue
        # Double-quoted identifier, "" is an escaped quote.
        if ch == '"':
            j = i + 1
            while j < n:
                if sql[j] == '"':
                    if sql[j + 1:j + 2] == '"':
                        j += 2
                        continue
                    j += 1
                    break
                j += 1
            buf.append(sql[i:j])
            i = j
            continue
        # Dollar-quoted block: consume through the matching close tag.
        if ch == "$":
            m = _re.match(r"\$[A-Za-z_]*\$", sql[i:])
            if m:
                tag = m.group(0)
                end = sql.find(tag, i + len(tag))
                if end == -1:
                    buf.append(sql[i:])
                    i = n
                else:
                    buf.append(sql[i:end + len(tag)])
                    i = end + len(tag)
                continue
        if ch == ";":
            stmt = "".join(buf).strip()
            if stmt:
                stmts.append(stmt)
            buf = []
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        stmts.append(tail)
    return stmts



# Runs before the migrations on a new database and on every local and on-site migrate
# (app.db.migrate): the tenants table, its column defaults, a default workspace on an
# empty database, and the tenant_id column defaults that read the app.tenant_id GUC.
# Idempotent, and run like a migration: one transaction, errors propagate.
FOUNDATION_SQL = """
        CREATE TABLE IF NOT EXISTS tenants (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            name text NOT NULL,
            sector text NOT NULL DEFAULT 'plumbing',
            scale text NOT NULL DEFAULT 'medium',
            palette jsonb NOT NULL DEFAULT '{}'::jsonb,
            features jsonb NOT NULL DEFAULT '[]'::jsonb,
            plan text NOT NULL DEFAULT 'trial',
            trial_ends_at timestamptz,
            storefront_slug text UNIQUE,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        DO $fn$
        BEGIN
            IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='tenants' AND column_name='status') THEN
                ALTER TABLE tenants ALTER COLUMN status SET DEFAULT 'active';
            END IF;
            IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='tenants' AND column_name='deployment_mode') THEN
                ALTER TABLE tenants ALTER COLUMN deployment_mode SET DEFAULT 'cloud_saas';
            END IF;
            IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='tenants' AND column_name='business_type') THEN
                ALTER TABLE tenants ALTER COLUMN business_type SET DEFAULT 'retail';
            END IF;
            IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='tenants' AND column_name='tech_stack') THEN
                ALTER TABLE tenants ALTER COLUMN tech_stack SET DEFAULT '{}'::jsonb;
            END IF;
            IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='tenants' AND column_name='active_modules') THEN
                ALTER TABLE tenants ALTER COLUMN active_modules SET DEFAULT '[]'::jsonb;
            END IF;
            IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='tenants' AND column_name='limits') THEN
                ALTER TABLE tenants ALTER COLUMN limits SET DEFAULT '{}'::jsonb;
            END IF;
        END
        $fn$;
        INSERT INTO tenants (id, name, sector, scale, palette, features, plan)
        SELECT gen_random_uuid(), 'ميزان', 'retail', 'small', '{}'::jsonb, '[]'::jsonb, 'enterprise'
        WHERE NOT EXISTS (SELECT 1 FROM tenants);
        DO $fn$
        DECLARE t text;
        BEGIN
            -- Only tables that already carry tenant_id: on a new database the legacy baseline
            -- tables get the column from later migrations, and the whole block used to fail there.
            FOREACH t IN ARRAY ARRAY[
                'accounting_periods', 'archived_documents', 'audit_log', 'categories',
                'collection_items', 'customer_payments', 'customers', 'device_tokens',
                'drawer_transactions', 'employees', 'expense_vendors', 'expenses',
                'financial_categories', 'hr_advances', 'hr_attendance', 'hr_audit_log',
                'hr_employees', 'hr_payroll', 'hr_payroll_entries', 'hr_payroll_periods',
                'hr_settings', 'hr_shifts', 'hr_sync_log', 'payment_wallets',
                'payroll_entries', 'product_barcodes', 'product_collections', 'product_images',
                'products', 'purchase_order_items', 'purchase_orders', 'purchase_price_history',
                'safe_deposits', 'safe_transactions', 'safes', 'sale_items',
                'sale_payments', 'sales', 'shifts', 'stock_balances',
                'stock_movements', 'store_settings', 'subcategories', 'supplier_prices',
                'supplier_transactions', 'suppliers', 'users', 'wallet_transactions',
                'warehouse_product_status', 'warehouses'
            ] LOOP
                IF EXISTS (SELECT 1 FROM information_schema.columns
                           WHERE table_schema = 'public' AND table_name = t AND column_name = 'tenant_id') THEN
                    EXECUTE format('ALTER TABLE %I ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid', t);
                END IF;
            END LOOP;
        END
        $fn$;
    """


MIGRATIONS = [
    # v0 — migration tracking table
    ("v0_schema_migrations", """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            id text PRIMARY KEY,
            applied_at timestamptz DEFAULT now()
        );
    """),

    # v1.1 — accounting_periods: add id column and make it PK (live DB has month as PK)
    ("v1.1_accounting_periods_pk", """
        ALTER TABLE accounting_periods ADD COLUMN IF NOT EXISTS id uuid;
        UPDATE accounting_periods SET id = gen_random_uuid() WHERE id IS NULL;
        ALTER TABLE accounting_periods ALTER COLUMN id SET NOT NULL;
        ALTER TABLE accounting_periods DROP CONSTRAINT IF EXISTS accounting_periods_pkey;
        ALTER TABLE accounting_periods ADD PRIMARY KEY (id);
        CREATE UNIQUE INDEX IF NOT EXISTS idx_accounting_periods_month ON accounting_periods(month);
    """),

    # v1 — stock_status on products
    ("v1_stock_status", """
        ALTER TABLE products ADD COLUMN IF NOT EXISTS stock_status text NOT NULL DEFAULT 'tracked';
    """),

    # v2 — safe_transactions table
    ("v2_safe_transactions", """
        CREATE TABLE IF NOT EXISTS safe_transactions (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          safe_id uuid NOT NULL REFERENCES safes(id),
          tx_type text NOT NULL CHECK (tx_type IN ('deposit','withdraw')),
          amount numeric(14,2) NOT NULL,
          balance_after numeric(14,2) NOT NULL,
          note text,
          created_by uuid,
          created_at timestamptz DEFAULT now()
        );
    """),

    # v3 — safe_type on safes
    ("v3_safe_type", """
        ALTER TABLE safes ADD COLUMN IF NOT EXISTS safe_type text NOT NULL DEFAULT 'permanent';
    """),

    # v4 — product_collections
    ("v4_collections", """
        CREATE TABLE IF NOT EXISTS product_collections (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          name text NOT NULL,
          description text,
          retail_price numeric(12,2) DEFAULT 0,
          wholesale_price numeric(12,2) DEFAULT 0,
          is_active boolean DEFAULT true,
          created_at timestamptz DEFAULT now()
        );
        CREATE TABLE IF NOT EXISTS collection_items (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          collection_id uuid NOT NULL REFERENCES product_collections(id) ON DELETE CASCADE,
          product_id uuid NOT NULL REFERENCES products(id),
          qty numeric(12,3) NOT NULL DEFAULT 1
        );
        CREATE INDEX IF NOT EXISTS idx_collection_items_collection ON collection_items(collection_id);
    """),

    # v5 — paper_size setting
    ("v5_paper_size", """
        INSERT INTO store_settings (key, value) VALUES ('paper_size', '"A4"') ON CONFLICT DO NOTHING;
    """),

    # v7 — wallet_transactions audit table
    ("v7_wallet_transactions", """
        CREATE TABLE IF NOT EXISTS wallet_transactions (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          wallet_id uuid NOT NULL REFERENCES payment_wallets(id),
          amount numeric(14,2) NOT NULL,
          tx_type text NOT NULL,
          ref_id uuid,
          note text,
          created_by uuid,
          created_at timestamptz DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS idx_wallet_tx_wallet ON wallet_transactions(wallet_id);
    """),

    # v6 — wallet_id on sales
    ("v6_wallet_id_sales", """
        ALTER TABLE sales ADD COLUMN IF NOT EXISTS wallet_id uuid REFERENCES payment_wallets(id) ON DELETE SET NULL;
        ALTER TABLE sales ADD COLUMN IF NOT EXISTS payment_method text DEFAULT 'cash';
    """),

    # v7 — ZK device sync log + device settings
    ("v7_hr_sync_log", """
        CREATE TABLE IF NOT EXISTS hr_sync_log (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            synced_at timestamptz DEFAULT now(),
            status text NOT NULL,
            fetched int DEFAULT 0,
            added int DEFAULT 0,
            updated int DEFAULT 0,
            message text
        );
        -- The device settings rows this step once inserted named hr_settings.id, which a database
        -- built from the baseline only gets in v26: they never applied there (the old runner
        -- skipped the error) and are not inserted any more.
    """),

    ("v8_warehouse_product_status", """
         CREATE TABLE IF NOT EXISTS warehouse_product_status (
             warehouse_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE CASCADE,
             product_id   uuid NOT NULL REFERENCES products(id) ON DELETE CASCADE,
             status       text NOT NULL DEFAULT 'untracked',
             PRIMARY KEY (warehouse_id, product_id)
         );
         ALTER TABLE warehouse_product_status ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
         ALTER TABLE warehouse_product_status ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
         INSERT INTO warehouse_product_status (tenant_id, warehouse_id, product_id, status)
         SELECT (SELECT id FROM tenants ORDER BY created_at LIMIT 1), warehouse_id, product_id, 'tracked'
         FROM stock_movements
         ON CONFLICT DO NOTHING;
     """),

    ("v9_product_barcodes", """
         CREATE TABLE IF NOT EXISTS product_barcodes (
             id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
             product_id uuid NOT NULL REFERENCES products(id) ON DELETE CASCADE,
             barcode text NOT NULL,
             is_primary boolean NOT NULL DEFAULT false,
             created_at timestamptz DEFAULT now(),
             UNIQUE(barcode)
         );
         CREATE INDEX IF NOT EXISTS idx_product_barcodes_product ON product_barcodes(product_id);
         CREATE INDEX IF NOT EXISTS idx_product_barcodes_barcode ON product_barcodes(barcode);
         -- Table may pre-exist from create_all without a DB-side id default
         ALTER TABLE product_barcodes ALTER COLUMN id SET DEFAULT gen_random_uuid();
         -- Migrate existing barcodes from products table if they exist
         INSERT INTO product_barcodes (product_id, barcode, is_primary)
         SELECT p.id, p.barcode, true FROM products p
         WHERE p.barcode IS NOT NULL
           AND NOT EXISTS (SELECT 1 FROM product_barcodes pb WHERE pb.barcode = p.barcode);
     """),

    ("v10_supplier_prices", """
         CREATE TABLE IF NOT EXISTS supplier_prices (
             id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
             supplier_id uuid NOT NULL REFERENCES suppliers(id) ON DELETE CASCADE,
             product_id uuid NOT NULL REFERENCES products(id) ON DELETE CASCADE,
             price numeric(12,2) NOT NULL,
             currency text DEFAULT 'EGP',
             min_qty numeric(12,3) DEFAULT 1,
             last_purchase_date timestamptz,
             notes text,
             is_active boolean DEFAULT true,
             created_at timestamptz DEFAULT now(),
             updated_at timestamptz DEFAULT now(),
             UNIQUE(supplier_id, product_id)
         );
         CREATE INDEX IF NOT EXISTS idx_supplier_prices_supplier ON supplier_prices(supplier_id);
         CREATE INDEX IF NOT EXISTS idx_supplier_prices_product ON supplier_prices(product_id);
         -- Table may pre-exist from create_all without DB-side defaults
         ALTER TABLE supplier_prices ALTER COLUMN currency  SET DEFAULT 'EGP';
         ALTER TABLE supplier_prices ALTER COLUMN min_qty   SET DEFAULT 1;
         ALTER TABLE supplier_prices ALTER COLUMN is_active SET DEFAULT true;
         -- Best-effort seed from existing purchase orders if tables exist.
         DO $$
         BEGIN
           IF to_regclass('purchase_orders') IS NOT NULL AND to_regclass('purchase_order_items') IS NOT NULL THEN
             INSERT INTO supplier_prices (supplier_id, product_id, price, last_purchase_date)
             SELECT po.supplier_id, poi.product_id, poi.unit_cost, po.created_at
             FROM purchase_orders po
             JOIN purchase_order_items poi ON poi.po_id = po.id
             WHERE po.supplier_id IS NOT NULL
             ON CONFLICT (supplier_id, product_id) DO NOTHING;
           END IF;
         END $$;
     """),

    # v11 — HR payroll period workflow
    ("v11_hr_payroll_periods", """
        CREATE TABLE IF NOT EXISTS hr_payroll_periods (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            month text UNIQUE NOT NULL,
            status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','review','approved','paid')),
            submitted_by uuid REFERENCES users(id),
            submitted_at timestamptz,
            approved_by uuid REFERENCES users(id),
            approved_at timestamptz,
            paid_by uuid REFERENCES users(id),
            paid_at timestamptz,
            created_at timestamptz DEFAULT now(),
            updated_at timestamptz DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS idx_hr_payroll_periods_status ON hr_payroll_periods(status);
        CREATE INDEX IF NOT EXISTS idx_hr_payroll_periods_month ON hr_payroll_periods(month);
    """),

    # v12 — suppliers soft-delete
    ("v12_suppliers_soft_delete", """
        ALTER TABLE suppliers ADD COLUMN IF NOT EXISTS is_active boolean NOT NULL DEFAULT true;
        UPDATE suppliers SET is_active = true WHERE is_active IS NULL;
        CREATE INDEX IF NOT EXISTS idx_suppliers_is_active ON suppliers(is_active);
    """),

    # v13 — sales total/net_total/paid_amount columns (added after model refactor)
    ("v13_sales_amount_columns", """
        ALTER TABLE sales ADD COLUMN IF NOT EXISTS total numeric(12,2) NOT NULL DEFAULT 0;
        ALTER TABLE sales ADD COLUMN IF NOT EXISTS net_total numeric(12,2) NOT NULL DEFAULT 0;
        ALTER TABLE sales ADD COLUMN IF NOT EXISTS paid_amount numeric(12,2) DEFAULT 0;
        ALTER TABLE sales ALTER COLUMN total SET DEFAULT 0;
        ALTER TABLE sales ALTER COLUMN net_total SET DEFAULT 0;
    """),

    # v14 — sale_payments split-payment table
    ("v14_sale_payments", """
        CREATE TABLE IF NOT EXISTS sale_payments (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            sale_id uuid NOT NULL REFERENCES sales(id) ON DELETE CASCADE,
            method text NOT NULL,
            amount numeric(12,2) NOT NULL,
            wallet_id uuid REFERENCES payment_wallets(id) ON DELETE SET NULL
        );
        CREATE INDEX IF NOT EXISTS idx_sale_payments_sale ON sale_payments(sale_id);
    """),

    # v15 — shift model: expected_balance, difference, deposit tracking
    ("v15_shift_expected_balance", """
        ALTER TABLE shifts ADD COLUMN IF NOT EXISTS expected_balance numeric(12,2);
        ALTER TABLE shifts ADD COLUMN IF NOT EXISTS difference numeric(12,2);
        ALTER TABLE shifts ADD COLUMN IF NOT EXISTS deposit_received_by uuid REFERENCES users(id);
        ALTER TABLE shifts ADD COLUMN IF NOT EXISTS deposit_amount numeric(12,2);
    """),

    # v16 — hr_payroll_entries: add missing columns from old hr_payroll table
    ("v16_hr_payroll_entries_full", """
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS working_days integer;
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS actual_working_days integer;
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS absent_days integer;
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS vacation_days integer;
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS total_hours numeric(12,2);
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS lateness_minutes integer;
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS early_leave_minutes integer;
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS missing_scan_minutes integer;
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS lateness_deduction numeric(12,2);
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS overtime_hours numeric(12,2);
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS overtime_pay numeric(12,2);
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS bonus_days integer;
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS bonus_payment numeric(12,2);
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS bonus numeric(12,2);
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS deductions numeric(12,2);
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS advances numeric(12,2);
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS drawer_variance numeric(12,2);
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS net_salary numeric(12,2);
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS hourly_rate numeric(12,2);
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS daily_breakdown jsonb;
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS created_by uuid REFERENCES users(id);
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS status text DEFAULT 'draft';
    """),

    # v17 — unique constraint on (period_id, employee_id) for upsert
    ("v17_hr_payroll_entries_unique", """
        ALTER TABLE hr_payroll_entries DROP CONSTRAINT IF EXISTS hr_payroll_entries_period_id_employee_id_key;
        ALTER TABLE hr_payroll_entries ADD CONSTRAINT hr_payroll_entries_period_id_employee_id_key UNIQUE (period_id, employee_id);
    """),

    # v18 — hr_payroll_periods: add default for id column
    ("v18_hr_payroll_periods_id_default", """
        ALTER TABLE hr_payroll_periods ALTER COLUMN id SET DEFAULT gen_random_uuid();
    """),

    # v19 — 54 missing FK indexes across 27 tables (from model<->DB audit)
    ("v19_missing_fk_indexes",
     (MIGRATIONS_DIR / "add_missing_indexes.sql").read_text() if (MIGRATIONS_DIR / "add_missing_indexes.sql").exists() else ""),

    # v20 — stock_balances maintained table: O(1) balance reads + backfill from movements
    ("v20_stock_balances",
     (MIGRATIONS_DIR / "add_stock_balances.sql").read_text() if (MIGRATIONS_DIR / "add_stock_balances.sql").exists() else ""),

    # v21 — reconcile columns present in models but missing from older databases
    ("v21_model_column_reconciliation", """
        ALTER TABLE customers ADD COLUMN IF NOT EXISTS credit_limit numeric(14,2);
        ALTER TABLE financial_categories ADD COLUMN IF NOT EXISTS is_active boolean NOT NULL DEFAULT true;
        ALTER TABLE financial_categories ADD COLUMN IF NOT EXISTS updated_at timestamptz NOT NULL DEFAULT now();
    """),

    # v22 — reconcile enum values + uuid PK defaults used by raw-SQL inserts
    ("v22_defaults_and_enum_reconciliation", """
        ALTER TYPE drawer_tx_type_enum ADD VALUE IF NOT EXISTS 'revenue_delivery';
        ALTER TABLE accounting_periods   ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE archived_documents   ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE expenses             ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE expense_vendors      ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE sale_items           ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE sale_payments        ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE stock_movements      ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE suppliers            ALTER COLUMN id SET DEFAULT gen_random_uuid();
    """),

    # v23 — payment wallet types are free-form String(32) in the model
    # (clients register custom wallet types); drop the legacy 3-value check
    ("v23_drop_wallet_type_check", """
        ALTER TABLE payment_wallets DROP CONSTRAINT IF EXISTS payment_wallets_type_check;
    """),

    # v24 — boolean flag defaults so raw-SQL inserts that omit them succeed
    ("v24_flag_defaults", """
        ALTER TABLE expense_vendors ALTER COLUMN is_active SET DEFAULT true;
        ALTER TABLE expenses        ALTER COLUMN is_recurring SET DEFAULT false;
    """),

    # v25 — nullability reconciliation with models (loosen legacy NOT NULLs)
    ("v25_nullability_reconciliation", """
        ALTER TABLE expenses           ALTER COLUMN recurring_interval DROP NOT NULL;
        ALTER TABLE expenses           ALTER COLUMN recurring_end_date DROP NOT NULL;
        ALTER TABLE hr_settings        ALTER COLUMN value DROP NOT NULL;
        ALTER TABLE products           ALTER COLUMN subcategory_id DROP NOT NULL;
        ALTER TABLE hr_payroll_entries ALTER COLUMN deductions DROP NOT NULL;
    """),

    # v26 — columns present in models but missing from pre-refactor snapshots
    ("v26_model_column_backfill", """
        ALTER TABLE audit_log            ADD COLUMN IF NOT EXISTS action_type text;
        ALTER TABLE audit_log            ADD COLUMN IF NOT EXISTS reason text;
        ALTER TABLE audit_log            ADD COLUMN IF NOT EXISTS details text;
        ALTER TABLE categories           ADD COLUMN IF NOT EXISTS code varchar(32);
        ALTER TABLE categories           ADD COLUMN IF NOT EXISTS image_url varchar(512);
        ALTER TABLE subcategories        ADD COLUMN IF NOT EXISTS code varchar(32);
        ALTER TABLE products             ADD COLUMN IF NOT EXISTS code varchar(32);
        ALTER TABLE products             ADD COLUMN IF NOT EXISTS shelf_number varchar(32);
        ALTER TABLE products             ADD COLUMN IF NOT EXISTS description text;
        -- Secondary-language product name for bilingual storefronts.
        ALTER TABLE products             ADD COLUMN IF NOT EXISTS name_en varchar(256);
        ALTER TABLE sales                ADD COLUMN IF NOT EXISTS returns_total numeric(12,2) NOT NULL DEFAULT 0;
        ALTER TABLE sales                ADD COLUMN IF NOT EXISTS last_paid_at timestamptz;
        ALTER TABLE customer_payments    ADD COLUMN IF NOT EXISTS sale_id uuid;
        ALTER TABLE stock_movements      ADD COLUMN IF NOT EXISTS sale_id uuid;
        ALTER TABLE stock_movements      ADD COLUMN IF NOT EXISTS purchase_id uuid;
        ALTER TABLE hr_advances          ADD COLUMN IF NOT EXISTS updated_at timestamptz DEFAULT now();
        ALTER TABLE hr_attendance        ADD COLUMN IF NOT EXISTS updated_at timestamptz DEFAULT now();
        ALTER TABLE hr_payroll           ADD COLUMN IF NOT EXISTS updated_at timestamptz DEFAULT now();
        ALTER TABLE payroll_entries      ADD COLUMN IF NOT EXISTS created_at timestamptz DEFAULT now();
        ALTER TABLE supplier_transactions ADD COLUMN IF NOT EXISTS tx_type varchar(16);
        ALTER TABLE hr_shifts            ADD COLUMN IF NOT EXISTS is_active boolean NOT NULL DEFAULT true;
        ALTER TABLE hr_shifts            ADD COLUMN IF NOT EXISTS created_at timestamptz DEFAULT now();
        ALTER TABLE hr_shifts            ADD COLUMN IF NOT EXISTS updated_at timestamptz DEFAULT now();
        ALTER TABLE hr_settings          ADD COLUMN IF NOT EXISTS id uuid NOT NULL DEFAULT gen_random_uuid();
        ALTER TABLE hr_settings          ADD COLUMN IF NOT EXISTS created_at timestamptz DEFAULT now();
        ALTER TABLE hr_settings          ADD COLUMN IF NOT EXISTS updated_at timestamptz DEFAULT now();
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid='hr_settings'::regclass AND contype='p') THEN
                ALTER TABLE hr_settings ADD PRIMARY KEY (id);
            END IF;
        END $$;
    """),

    # v27 — uuid PK defaults everywhere (ORM inserts rely on them on every table)
    ("v27_uuid_pk_defaults", """
        ALTER TABLE categories           ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE collection_items     ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE customer_payments    ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE customers            ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE device_tokens        ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE drawer_transactions  ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE employees            ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE hr_payroll_entries   ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE hr_sync_log          ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE payroll_entries      ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE payroll_periods      ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE product_barcodes     ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE product_collections  ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE product_images       ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE products             ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE purchase_order_items ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE purchase_orders      ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE sales                ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE shifts               ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE subcategories        ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE supplier_prices      ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE users                ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE wallet_transactions  ALTER COLUMN id SET DEFAULT gen_random_uuid();
        ALTER TABLE warehouses           ALTER COLUMN id SET DEFAULT gen_random_uuid();
    """),

    # v28 — hr_sync_log counters: raw-SQL failure path inserts without them
    ("v28_sync_log_counter_defaults", """
        ALTER TABLE hr_sync_log ALTER COLUMN fetched SET DEFAULT 0;
        ALTER TABLE hr_sync_log ALTER COLUMN added   SET DEFAULT 0;
        ALTER TABLE hr_sync_log ALTER COLUMN updated SET DEFAULT 0;
    """),
    # v29 — multi-tenancy: tenants + tenant_id on all business tables (backfill = tenant #1)
    ("v29_multi_tenancy", """
        CREATE TABLE IF NOT EXISTS tenants (id uuid PRIMARY KEY DEFAULT gen_random_uuid(), name text NOT NULL, sector text NOT NULL DEFAULT 'plumbing', scale text NOT NULL DEFAULT 'medium', palette jsonb NOT NULL DEFAULT '{}'::jsonb, features jsonb NOT NULL DEFAULT '[]'::jsonb, plan text NOT NULL DEFAULT 'trial', trial_ends_at timestamptz, storefront_slug text UNIQUE, created_at timestamptz NOT NULL DEFAULT now());
        CREATE TABLE IF NOT EXISTS subscriptions (id uuid PRIMARY KEY DEFAULT gen_random_uuid(), tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE, plan text NOT NULL, status text NOT NULL DEFAULT 'requested', contact_phone text, created_at timestamptz NOT NULL DEFAULT now());
        DO $fn$
        BEGIN
            IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='tenants' AND column_name='status') THEN
                ALTER TABLE tenants ALTER COLUMN status SET DEFAULT 'active';
            END IF;
            IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='tenants' AND column_name='deployment_mode') THEN
                ALTER TABLE tenants ALTER COLUMN deployment_mode SET DEFAULT 'cloud_saas';
            END IF;
            IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='tenants' AND column_name='business_type') THEN
                ALTER TABLE tenants ALTER COLUMN business_type SET DEFAULT 'retail';
            END IF;
            IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='tenants' AND column_name='tech_stack') THEN
                ALTER TABLE tenants ALTER COLUMN tech_stack SET DEFAULT '{}'::jsonb;
            END IF;
            IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='tenants' AND column_name='active_modules') THEN
                ALTER TABLE tenants ALTER COLUMN active_modules SET DEFAULT '[]'::jsonb;
            END IF;
            IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_name='tenants' AND column_name='limits') THEN
                ALTER TABLE tenants ALTER COLUMN limits SET DEFAULT '{}'::jsonb;
            END IF;
        END
        $fn$;
        INSERT INTO tenants (id, name, sector, scale, palette, features, plan) SELECT gen_random_uuid(), 'ميزان', 'retail', 'small', '{}'::jsonb, '[]'::jsonb, 'enterprise' WHERE NOT EXISTS (SELECT 1 FROM tenants);
        ALTER TABLE accounting_periods ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE archived_documents ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE audit_log ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE categories ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE collection_items ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE employees ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE users ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE customer_payments ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE customers ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE device_tokens ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE drawer_transactions ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE expense_vendors ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE expenses ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE financial_categories ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE hr_advances ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE hr_attendance ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE hr_audit_log ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE hr_employees ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE hr_payroll ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE hr_payroll_periods ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE hr_settings ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE hr_shifts ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE hr_sync_log ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE payment_wallets ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE payroll_entries ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE product_barcodes ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE product_collections ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE product_images ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE products ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE purchase_order_items ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE purchase_orders ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE purchase_price_history ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE safe_deposits ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE safe_transactions ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE safes ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE sale_items ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE sale_payments ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE sales ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE shifts ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE stock_balances ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE stock_movements ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE store_settings ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE subcategories ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE supplier_prices ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE supplier_transactions ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE suppliers ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE wallet_transactions ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE warehouse_product_status ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        ALTER TABLE warehouses ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id);
        UPDATE users SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE accounting_periods SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE archived_documents SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE audit_log SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE categories SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE customer_payments SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE collection_items SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE employees SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE customers SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE device_tokens SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE drawer_transactions SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE expense_vendors SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE expenses SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE financial_categories SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE hr_advances SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE hr_attendance SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE hr_audit_log SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE hr_employees SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE hr_payroll SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE hr_payroll_entries SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE hr_payroll_periods SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE hr_settings SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE hr_shifts SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE hr_sync_log SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE payment_wallets SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE payroll_entries SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE product_barcodes SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE product_collections SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE product_images SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE products SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE purchase_order_items SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE purchase_orders SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE purchase_price_history SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE safe_deposits SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE safe_transactions SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE safes SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE sale_items SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE sale_payments SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE sales SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE shifts SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE stock_balances SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE stock_movements SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE store_settings SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE subcategories SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE supplier_prices SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE supplier_transactions SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE suppliers SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE wallet_transactions SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE warehouse_product_status SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        UPDATE warehouses SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        CREATE INDEX IF NOT EXISTS ix_accounting_periods_tenant_id ON accounting_periods(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_archived_documents_tenant_id ON archived_documents(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_audit_log_tenant_id ON audit_log(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_categories_tenant_id ON categories(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_customer_payments_tenant_id ON customer_payments(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_collection_items_tenant_id ON collection_items(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_employees_tenant_id ON employees(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_customers_tenant_id ON customers(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_device_tokens_tenant_id ON device_tokens(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_drawer_transactions_tenant_id ON drawer_transactions(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_expense_vendors_tenant_id ON expense_vendors(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_expenses_tenant_id ON expenses(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_financial_categories_tenant_id ON financial_categories(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_hr_advances_tenant_id ON hr_advances(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_hr_attendance_tenant_id ON hr_attendance(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_hr_audit_log_tenant_id ON hr_audit_log(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_hr_employees_tenant_id ON hr_employees(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_hr_payroll_tenant_id ON hr_payroll(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_hr_payroll_entries_tenant_id ON hr_payroll_entries(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_hr_payroll_periods_tenant_id ON hr_payroll_periods(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_hr_settings_tenant_id ON hr_settings(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_hr_shifts_tenant_id ON hr_shifts(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_hr_sync_log_tenant_id ON hr_sync_log(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_payment_wallets_tenant_id ON payment_wallets(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_payroll_entries_tenant_id ON payroll_entries(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_product_barcodes_tenant_id ON product_barcodes(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_product_collections_tenant_id ON product_collections(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_product_images_tenant_id ON product_images(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_products_tenant_id ON products(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_purchase_order_items_tenant_id ON purchase_order_items(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_purchase_orders_tenant_id ON purchase_orders(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_purchase_price_history_tenant_id ON purchase_price_history(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_safe_deposits_tenant_id ON safe_deposits(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_safe_transactions_tenant_id ON safe_transactions(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_safes_tenant_id ON safes(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_sale_items_tenant_id ON sale_items(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_sale_payments_tenant_id ON sale_payments(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_sales_tenant_id ON sales(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_shifts_tenant_id ON shifts(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_stock_balances_tenant_id ON stock_balances(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_stock_movements_tenant_id ON stock_movements(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_store_settings_tenant_id ON store_settings(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_subcategories_tenant_id ON subcategories(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_supplier_prices_tenant_id ON supplier_prices(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_supplier_transactions_tenant_id ON supplier_transactions(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_suppliers_tenant_id ON suppliers(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_wallet_transactions_tenant_id ON wallet_transactions(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_warehouse_product_status_tenant_id ON warehouse_product_status(tenant_id);
        CREATE INDEX IF NOT EXISTS ix_warehouses_tenant_id ON warehouses(tenant_id);
        ALTER TABLE accounting_periods ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE archived_documents ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE audit_log ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE categories ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE customer_payments ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE collection_items ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE employees ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE customers ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE device_tokens ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE drawer_transactions ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE expense_vendors ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE expenses ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE financial_categories ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE hr_advances ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE hr_attendance ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE hr_audit_log ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE hr_employees ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE hr_payroll ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE hr_payroll_entries ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE hr_payroll_periods ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE hr_settings ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE hr_shifts ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE hr_sync_log ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE payment_wallets ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE payroll_entries ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE product_barcodes ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE product_collections ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE product_images ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE products ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE purchase_order_items ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE purchase_orders ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE purchase_price_history ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE safe_deposits ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE safe_transactions ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE safes ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE sale_items ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE sale_payments ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE sales ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE shifts ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE stock_balances ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE stock_movements ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE store_settings ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE subcategories ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE supplier_prices ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE supplier_transactions ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE suppliers ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE wallet_transactions ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE warehouse_product_status ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE warehouses ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE categories DROP CONSTRAINT IF EXISTS categories_name_key;
        DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_categories_name') THEN ALTER TABLE categories ADD CONSTRAINT uq_categories_name UNIQUE (tenant_id, name); END IF; END $$;
        ALTER TABLE warehouses DROP CONSTRAINT IF EXISTS warehouses_code_key;
        DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_warehouses_code') THEN ALTER TABLE warehouses ADD CONSTRAINT uq_warehouses_code UNIQUE (tenant_id, code); END IF; END $$;
        ALTER TABLE payment_wallets DROP CONSTRAINT IF EXISTS payment_wallets_name_key;
        DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_payment_wallets_name') THEN ALTER TABLE payment_wallets ADD CONSTRAINT uq_payment_wallets_name UNIQUE (tenant_id, name); END IF; END $$;
        ALTER TABLE sales DROP CONSTRAINT IF EXISTS sales_invoice_number_key;
        DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_sales_invoice_number') THEN ALTER TABLE sales ADD CONSTRAINT uq_sales_invoice_number UNIQUE (tenant_id, invoice_number); END IF; END $$;
        ALTER TABLE purchase_orders DROP CONSTRAINT IF EXISTS purchase_orders_po_number_key;
        DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_purchase_orders_po_number') THEN ALTER TABLE purchase_orders ADD CONSTRAINT uq_purchase_orders_po_number UNIQUE (tenant_id, po_number); END IF; END $$;
        ALTER TABLE hr_payroll_periods DROP CONSTRAINT IF EXISTS hr_payroll_periods_month_key;
        DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_hr_payroll_periods_month') THEN ALTER TABLE hr_payroll_periods ADD CONSTRAINT uq_hr_payroll_periods_month UNIQUE (tenant_id, month); END IF; END $$;
        ALTER TABLE accounting_periods DROP CONSTRAINT IF EXISTS accounting_periods_month_key;
        DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_accounting_periods_month') THEN ALTER TABLE accounting_periods ADD CONSTRAINT uq_accounting_periods_month UNIQUE (tenant_id, month); END IF; END $$;
        ALTER TABLE hr_settings DROP CONSTRAINT IF EXISTS hr_settings_key_key;
        DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_hr_settings_key') THEN ALTER TABLE hr_settings ADD CONSTRAINT uq_hr_settings_key UNIQUE (tenant_id, key); END IF; END $$;
        ALTER TABLE hr_employees DROP CONSTRAINT IF EXISTS hr_employees_emp_code_key;
        DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_hr_employees_emp_code') THEN ALTER TABLE hr_employees ADD CONSTRAINT uq_hr_employees_emp_code UNIQUE (tenant_id, emp_code); END IF; END $$;
    """),
    # v30 — row-level security: DB-enforced tenancy for ORM AND raw SQL
    ("v30_rls", """
        ALTER TABLE accounting_periods ENABLE ROW LEVEL SECURITY;
        ALTER TABLE accounting_periods FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'accounting_periods' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON accounting_periods
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE archived_documents ENABLE ROW LEVEL SECURITY;
        ALTER TABLE archived_documents FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'archived_documents' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON archived_documents
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE audit_log ENABLE ROW LEVEL SECURITY;
        ALTER TABLE audit_log FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'audit_log' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON audit_log
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE categories ENABLE ROW LEVEL SECURITY;
        ALTER TABLE categories FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'categories' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON categories
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE collection_items ENABLE ROW LEVEL SECURITY;
        ALTER TABLE collection_items FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'collection_items' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON collection_items
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE customer_payments ENABLE ROW LEVEL SECURITY;
        ALTER TABLE customer_payments FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'customer_payments' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON customer_payments
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE customers ENABLE ROW LEVEL SECURITY;
        ALTER TABLE customers FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'customers' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON customers
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE device_tokens ENABLE ROW LEVEL SECURITY;
        ALTER TABLE device_tokens FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'device_tokens' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON device_tokens
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE drawer_transactions ENABLE ROW LEVEL SECURITY;
        ALTER TABLE drawer_transactions FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'drawer_transactions' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON drawer_transactions
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE employees ENABLE ROW LEVEL SECURITY;
        ALTER TABLE employees FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'employees' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON employees
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE expense_vendors ENABLE ROW LEVEL SECURITY;
        ALTER TABLE expense_vendors FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'expense_vendors' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON expense_vendors
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE expenses ENABLE ROW LEVEL SECURITY;
        ALTER TABLE expenses FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'expenses' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON expenses
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE financial_categories ENABLE ROW LEVEL SECURITY;
        ALTER TABLE financial_categories FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'financial_categories' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON financial_categories
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE hr_advances ENABLE ROW LEVEL SECURITY;
        ALTER TABLE hr_advances FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'hr_advances' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON hr_advances
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE hr_attendance ENABLE ROW LEVEL SECURITY;
        ALTER TABLE hr_attendance FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'hr_attendance' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON hr_attendance
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE hr_audit_log ENABLE ROW LEVEL SECURITY;
        ALTER TABLE hr_audit_log FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'hr_audit_log' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON hr_audit_log
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE hr_employees ENABLE ROW LEVEL SECURITY;
        ALTER TABLE hr_employees FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'hr_employees' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON hr_employees
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE hr_payroll ENABLE ROW LEVEL SECURITY;
        ALTER TABLE hr_payroll FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'hr_payroll' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON hr_payroll
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE hr_payroll_entries ENABLE ROW LEVEL SECURITY;
        ALTER TABLE hr_payroll_entries FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'hr_payroll_entries' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON hr_payroll_entries
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE hr_payroll_periods ENABLE ROW LEVEL SECURITY;
        ALTER TABLE hr_payroll_periods FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'hr_payroll_periods' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON hr_payroll_periods
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE hr_settings ENABLE ROW LEVEL SECURITY;
        ALTER TABLE hr_settings FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'hr_settings' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON hr_settings
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE hr_shifts ENABLE ROW LEVEL SECURITY;
        ALTER TABLE hr_shifts FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'hr_shifts' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON hr_shifts
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE hr_sync_log ENABLE ROW LEVEL SECURITY;
        ALTER TABLE hr_sync_log FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'hr_sync_log' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON hr_sync_log
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE payment_wallets ENABLE ROW LEVEL SECURITY;
        ALTER TABLE payment_wallets FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'payment_wallets' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON payment_wallets
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE payroll_entries ENABLE ROW LEVEL SECURITY;
        ALTER TABLE payroll_entries FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'payroll_entries' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON payroll_entries
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE product_barcodes ENABLE ROW LEVEL SECURITY;
        ALTER TABLE product_barcodes FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'product_barcodes' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON product_barcodes
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE product_collections ENABLE ROW LEVEL SECURITY;
        ALTER TABLE product_collections FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'product_collections' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON product_collections
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE product_images ENABLE ROW LEVEL SECURITY;
        ALTER TABLE product_images FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'product_images' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON product_images
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE products ENABLE ROW LEVEL SECURITY;
        ALTER TABLE products FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'products' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON products
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE purchase_order_items ENABLE ROW LEVEL SECURITY;
        ALTER TABLE purchase_order_items FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'purchase_order_items' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON purchase_order_items
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE purchase_orders ENABLE ROW LEVEL SECURITY;
        ALTER TABLE purchase_orders FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'purchase_orders' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON purchase_orders
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE purchase_price_history ENABLE ROW LEVEL SECURITY;
        ALTER TABLE purchase_price_history FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'purchase_price_history' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON purchase_price_history
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE safe_deposits ENABLE ROW LEVEL SECURITY;
        ALTER TABLE safe_deposits FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'safe_deposits' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON safe_deposits
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE safe_transactions ENABLE ROW LEVEL SECURITY;
        ALTER TABLE safe_transactions FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'safe_transactions' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON safe_transactions
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE safes ENABLE ROW LEVEL SECURITY;
        ALTER TABLE safes FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'safes' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON safes
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE sale_items ENABLE ROW LEVEL SECURITY;
        ALTER TABLE sale_items FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'sale_items' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON sale_items
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE sale_payments ENABLE ROW LEVEL SECURITY;
        ALTER TABLE sale_payments FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'sale_payments' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON sale_payments
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE sales ENABLE ROW LEVEL SECURITY;
        ALTER TABLE sales FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'sales' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON sales
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE shifts ENABLE ROW LEVEL SECURITY;
        ALTER TABLE shifts FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'shifts' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON shifts
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE stock_balances ENABLE ROW LEVEL SECURITY;
        ALTER TABLE stock_balances FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'stock_balances' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON stock_balances
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE stock_movements ENABLE ROW LEVEL SECURITY;
        ALTER TABLE stock_movements FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'stock_movements' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON stock_movements
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE store_settings ENABLE ROW LEVEL SECURITY;
        ALTER TABLE store_settings FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'store_settings' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON store_settings
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE subcategories ENABLE ROW LEVEL SECURITY;
        ALTER TABLE subcategories FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'subcategories' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON subcategories
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE supplier_prices ENABLE ROW LEVEL SECURITY;
        ALTER TABLE supplier_prices FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'supplier_prices' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON supplier_prices
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE supplier_transactions ENABLE ROW LEVEL SECURITY;
        ALTER TABLE supplier_transactions FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'supplier_transactions' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON supplier_transactions
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE suppliers ENABLE ROW LEVEL SECURITY;
        ALTER TABLE suppliers FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'suppliers' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON suppliers
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE wallet_transactions ENABLE ROW LEVEL SECURITY;
        ALTER TABLE wallet_transactions FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'wallet_transactions' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON wallet_transactions
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE warehouse_product_status ENABLE ROW LEVEL SECURITY;
        ALTER TABLE warehouse_product_status FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'warehouse_product_status' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON warehouse_product_status
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
        ALTER TABLE warehouses ENABLE ROW LEVEL SECURITY;
        ALTER TABLE warehouses FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'warehouses' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON warehouses
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;
    """),
    # v31 — raw-SQL inserts get tenant_id from the RLS GUC automatically
    ("v31_tenant_default", """
        ALTER TABLE accounting_periods ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE archived_documents ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE audit_log ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE categories ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE collection_items ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE customer_payments ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE customers ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE device_tokens ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE drawer_transactions ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE employees ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE expense_vendors ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE expenses ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE financial_categories ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE hr_advances ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE hr_attendance ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE hr_audit_log ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE hr_employees ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE hr_payroll ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE hr_payroll_entries ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE hr_payroll_periods ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE hr_settings ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE hr_shifts ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE hr_sync_log ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE payment_wallets ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE payroll_entries ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE product_barcodes ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE product_collections ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE product_images ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE products ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE purchase_order_items ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE purchase_orders ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE purchase_price_history ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE safe_deposits ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE safe_transactions ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE safes ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE sale_items ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE sale_payments ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE sales ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE shifts ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE stock_balances ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE stock_movements ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE store_settings ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE subcategories ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE supplier_prices ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE supplier_transactions ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE suppliers ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE wallet_transactions ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE warehouse_product_status ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
        ALTER TABLE warehouses ALTER COLUMN tenant_id SET DEFAULT current_setting('app.tenant_id', true)::uuid;
    """),
    # v32 — tenant deletion cascades to all tenant data (incl. user accounts)
    ("v32_tenant_cascade", """
        ALTER TABLE users DROP CONSTRAINT IF EXISTS users_tenant_id_fkey;
        ALTER TABLE users ADD CONSTRAINT users_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE accounting_periods DROP CONSTRAINT IF EXISTS accounting_periods_tenant_id_fkey;
        ALTER TABLE accounting_periods ADD CONSTRAINT accounting_periods_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE archived_documents DROP CONSTRAINT IF EXISTS archived_documents_tenant_id_fkey;
        ALTER TABLE archived_documents ADD CONSTRAINT archived_documents_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE audit_log DROP CONSTRAINT IF EXISTS audit_log_tenant_id_fkey;
        ALTER TABLE audit_log ADD CONSTRAINT audit_log_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE categories DROP CONSTRAINT IF EXISTS categories_tenant_id_fkey;
        ALTER TABLE categories ADD CONSTRAINT categories_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE collection_items DROP CONSTRAINT IF EXISTS collection_items_tenant_id_fkey;
        ALTER TABLE collection_items ADD CONSTRAINT collection_items_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE customer_payments DROP CONSTRAINT IF EXISTS customer_payments_tenant_id_fkey;
        ALTER TABLE customer_payments ADD CONSTRAINT customer_payments_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE customers DROP CONSTRAINT IF EXISTS customers_tenant_id_fkey;
        ALTER TABLE customers ADD CONSTRAINT customers_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE device_tokens DROP CONSTRAINT IF EXISTS device_tokens_tenant_id_fkey;
        ALTER TABLE device_tokens ADD CONSTRAINT device_tokens_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE drawer_transactions DROP CONSTRAINT IF EXISTS drawer_transactions_tenant_id_fkey;
        ALTER TABLE drawer_transactions ADD CONSTRAINT drawer_transactions_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE employees DROP CONSTRAINT IF EXISTS employees_tenant_id_fkey;
        ALTER TABLE employees ADD CONSTRAINT employees_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE expense_vendors DROP CONSTRAINT IF EXISTS expense_vendors_tenant_id_fkey;
        ALTER TABLE expense_vendors ADD CONSTRAINT expense_vendors_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE expenses DROP CONSTRAINT IF EXISTS expenses_tenant_id_fkey;
        ALTER TABLE expenses ADD CONSTRAINT expenses_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE financial_categories DROP CONSTRAINT IF EXISTS financial_categories_tenant_id_fkey;
        ALTER TABLE financial_categories ADD CONSTRAINT financial_categories_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE hr_advances DROP CONSTRAINT IF EXISTS hr_advances_tenant_id_fkey;
        ALTER TABLE hr_advances ADD CONSTRAINT hr_advances_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE hr_attendance DROP CONSTRAINT IF EXISTS hr_attendance_tenant_id_fkey;
        ALTER TABLE hr_attendance ADD CONSTRAINT hr_attendance_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE hr_audit_log DROP CONSTRAINT IF EXISTS hr_audit_log_tenant_id_fkey;
        ALTER TABLE hr_audit_log ADD CONSTRAINT hr_audit_log_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE hr_employees DROP CONSTRAINT IF EXISTS hr_employees_tenant_id_fkey;
        ALTER TABLE hr_employees ADD CONSTRAINT hr_employees_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE hr_payroll DROP CONSTRAINT IF EXISTS hr_payroll_tenant_id_fkey;
        ALTER TABLE hr_payroll ADD CONSTRAINT hr_payroll_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE hr_payroll_entries DROP CONSTRAINT IF EXISTS hr_payroll_entries_tenant_id_fkey;
        ALTER TABLE hr_payroll_entries ADD CONSTRAINT hr_payroll_entries_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE hr_payroll_periods DROP CONSTRAINT IF EXISTS hr_payroll_periods_tenant_id_fkey;
        ALTER TABLE hr_payroll_periods ADD CONSTRAINT hr_payroll_periods_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE hr_settings DROP CONSTRAINT IF EXISTS hr_settings_tenant_id_fkey;
        ALTER TABLE hr_settings ADD CONSTRAINT hr_settings_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE hr_shifts DROP CONSTRAINT IF EXISTS hr_shifts_tenant_id_fkey;
        ALTER TABLE hr_shifts ADD CONSTRAINT hr_shifts_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE hr_sync_log DROP CONSTRAINT IF EXISTS hr_sync_log_tenant_id_fkey;
        ALTER TABLE hr_sync_log ADD CONSTRAINT hr_sync_log_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE payment_wallets DROP CONSTRAINT IF EXISTS payment_wallets_tenant_id_fkey;
        ALTER TABLE payment_wallets ADD CONSTRAINT payment_wallets_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE payroll_entries DROP CONSTRAINT IF EXISTS payroll_entries_tenant_id_fkey;
        ALTER TABLE payroll_entries ADD CONSTRAINT payroll_entries_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE product_barcodes DROP CONSTRAINT IF EXISTS product_barcodes_tenant_id_fkey;
        ALTER TABLE product_barcodes ADD CONSTRAINT product_barcodes_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE product_collections DROP CONSTRAINT IF EXISTS product_collections_tenant_id_fkey;
        ALTER TABLE product_collections ADD CONSTRAINT product_collections_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE product_images DROP CONSTRAINT IF EXISTS product_images_tenant_id_fkey;
        ALTER TABLE product_images ADD CONSTRAINT product_images_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE products DROP CONSTRAINT IF EXISTS products_tenant_id_fkey;
        ALTER TABLE products ADD CONSTRAINT products_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE purchase_order_items DROP CONSTRAINT IF EXISTS purchase_order_items_tenant_id_fkey;
        ALTER TABLE purchase_order_items ADD CONSTRAINT purchase_order_items_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE purchase_orders DROP CONSTRAINT IF EXISTS purchase_orders_tenant_id_fkey;
        ALTER TABLE purchase_orders ADD CONSTRAINT purchase_orders_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE purchase_price_history DROP CONSTRAINT IF EXISTS purchase_price_history_tenant_id_fkey;
        ALTER TABLE purchase_price_history ADD CONSTRAINT purchase_price_history_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE safe_deposits DROP CONSTRAINT IF EXISTS safe_deposits_tenant_id_fkey;
        ALTER TABLE safe_deposits ADD CONSTRAINT safe_deposits_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE safe_transactions DROP CONSTRAINT IF EXISTS safe_transactions_tenant_id_fkey;
        ALTER TABLE safe_transactions ADD CONSTRAINT safe_transactions_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE safes DROP CONSTRAINT IF EXISTS safes_tenant_id_fkey;
        ALTER TABLE safes ADD CONSTRAINT safes_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE sale_items DROP CONSTRAINT IF EXISTS sale_items_tenant_id_fkey;
        ALTER TABLE sale_items ADD CONSTRAINT sale_items_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE sale_payments DROP CONSTRAINT IF EXISTS sale_payments_tenant_id_fkey;
        ALTER TABLE sale_payments ADD CONSTRAINT sale_payments_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE sales DROP CONSTRAINT IF EXISTS sales_tenant_id_fkey;
        ALTER TABLE sales ADD CONSTRAINT sales_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE shifts DROP CONSTRAINT IF EXISTS shifts_tenant_id_fkey;
        ALTER TABLE shifts ADD CONSTRAINT shifts_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE stock_balances DROP CONSTRAINT IF EXISTS stock_balances_tenant_id_fkey;
        ALTER TABLE stock_balances ADD CONSTRAINT stock_balances_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE stock_movements DROP CONSTRAINT IF EXISTS stock_movements_tenant_id_fkey;
        ALTER TABLE stock_movements ADD CONSTRAINT stock_movements_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE store_settings DROP CONSTRAINT IF EXISTS store_settings_tenant_id_fkey;
        ALTER TABLE store_settings ADD CONSTRAINT store_settings_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE subcategories DROP CONSTRAINT IF EXISTS subcategories_tenant_id_fkey;
        ALTER TABLE subcategories ADD CONSTRAINT subcategories_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE supplier_prices DROP CONSTRAINT IF EXISTS supplier_prices_tenant_id_fkey;
        ALTER TABLE supplier_prices ADD CONSTRAINT supplier_prices_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE supplier_transactions DROP CONSTRAINT IF EXISTS supplier_transactions_tenant_id_fkey;
        ALTER TABLE supplier_transactions ADD CONSTRAINT supplier_transactions_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE suppliers DROP CONSTRAINT IF EXISTS suppliers_tenant_id_fkey;
        ALTER TABLE suppliers ADD CONSTRAINT suppliers_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE wallet_transactions DROP CONSTRAINT IF EXISTS wallet_transactions_tenant_id_fkey;
        ALTER TABLE wallet_transactions ADD CONSTRAINT wallet_transactions_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE warehouse_product_status DROP CONSTRAINT IF EXISTS warehouse_product_status_tenant_id_fkey;
        ALTER TABLE warehouse_product_status ADD CONSTRAINT warehouse_product_status_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
        ALTER TABLE warehouses DROP CONSTRAINT IF EXISTS warehouses_tenant_id_fkey;
        ALTER TABLE warehouses ADD CONSTRAINT warehouses_tenant_id_fkey FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE;
    """),
    ("v33_tenant_constraints_and_demo", """
        -- 1. Fix global product_barcodes uniqueness to composite (tenant_id, barcode)
        DROP INDEX IF EXISTS ix_product_barcodes_barcode;
        ALTER TABLE product_barcodes DROP CONSTRAINT IF EXISTS product_barcodes_barcode_key;
        CREATE UNIQUE INDEX IF NOT EXISTS uq_product_barcodes_tenant_barcode ON product_barcodes(tenant_id, barcode);

        -- 2. Drop redundant global unique index on accounting_periods(month)
        DROP INDEX IF EXISTS idx_accounting_periods_month;

        -- 3. Fix safe_deposits uniqueness to composite (tenant_id, doc_number)
        ALTER TABLE safe_deposits DROP CONSTRAINT IF EXISTS safe_deposits_doc_number_key;
        CREATE UNIQUE INDEX IF NOT EXISTS uq_safe_deposits_tenant_doc_number ON safe_deposits(tenant_id, doc_number);

        -- 4. Harden users table: backfill, NOT NULL tenant_id, composite unique, and RLS
        UPDATE users SET tenant_id = (SELECT id FROM tenants ORDER BY created_at LIMIT 1) WHERE tenant_id IS NULL;
        ALTER TABLE users ALTER COLUMN tenant_id SET NOT NULL;
        ALTER TABLE users ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
        ALTER TABLE users DROP CONSTRAINT IF EXISTS users_username_key;
        CREATE UNIQUE INDEX IF NOT EXISTS uq_users_tenant_username ON users(tenant_id, username);
        ALTER TABLE users ENABLE ROW LEVEL SECURITY;
        ALTER TABLE users FORCE ROW LEVEL SECURITY;
        DO $fn$
        BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'users' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON users
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END
        $fn$;

        -- 5. Add is_demo column to business tables for clean onboarding demo wipes
        DO $fn$
        DECLARE
          tbl text;
        BEGIN
          FOR tbl IN SELECT unnest(ARRAY[
            'products', 'categories', 'subcategories', 'warehouses', 'customers', 'suppliers',
            'payment_wallets', 'safes', 'sales', 'sale_items', 'sale_payments', 'stock_movements',
            'stock_balances', 'drawer_transactions', 'purchase_orders', 'purchase_order_items', 'users'
          ]) LOOP
            IF to_regclass('public.' || tbl) IS NOT NULL THEN
              EXECUTE 'ALTER TABLE ' || tbl || ' ADD COLUMN IF NOT EXISTS is_demo BOOLEAN NOT NULL DEFAULT FALSE;';
              EXECUTE 'CREATE INDEX IF NOT EXISTS idx_' || tbl || '_is_demo ON ' || tbl || '(is_demo) WHERE is_demo = TRUE;';
            END IF;
          END LOOP;
        END
        $fn$;
    """),

    # v33 — tenant routing, multi-tenancy columns, and user superadmin
    ("v33_tenant_routing_and_superadmin", """
        ALTER TABLE tenants ADD COLUMN IF NOT EXISTS slug varchar(64);
        ALTER TABLE tenants ADD COLUMN IF NOT EXISTS custom_domain varchar(128);
        ALTER TABLE tenants ADD COLUMN IF NOT EXISTS status varchar(32) NOT NULL DEFAULT 'active';
        ALTER TABLE tenants ADD COLUMN IF NOT EXISTS deployment_mode varchar(32) NOT NULL DEFAULT 'cloud_saas';
        ALTER TABLE tenants ADD COLUMN IF NOT EXISTS business_type varchar(64) NOT NULL DEFAULT 'retail';
        ALTER TABLE tenants ADD COLUMN IF NOT EXISTS tech_stack jsonb NOT NULL DEFAULT '{}'::jsonb;
        ALTER TABLE tenants ADD COLUMN IF NOT EXISTS active_modules jsonb NOT NULL DEFAULT '[]'::jsonb;
        ALTER TABLE tenants ADD COLUMN IF NOT EXISTS limits jsonb NOT NULL DEFAULT '{}'::jsonb;
        CREATE UNIQUE INDEX IF NOT EXISTS idx_tenants_slug ON tenants(slug);
        CREATE UNIQUE INDEX IF NOT EXISTS idx_tenants_custom_domain ON tenants(custom_domain);

        ALTER TABLE users ADD COLUMN IF NOT EXISTS is_superadmin boolean NOT NULL DEFAULT false;
        ALTER TABLE payroll_periods ADD COLUMN IF NOT EXISTS tenant_id uuid;
    """),
    # v34 — per-user personal settings (separate from global store settings)
    ("v34_user_settings", """
        ALTER TABLE users ADD COLUMN IF NOT EXISTS settings jsonb NOT NULL DEFAULT '{}'::jsonb;
    """),
    # v35 — store_settings: per-tenant primary key (was global key PK, broke multi-tenancy)
    ("v35_store_settings_per_tenant_pk", """
        ALTER TABLE store_settings ADD COLUMN IF NOT EXISTS id uuid DEFAULT gen_random_uuid();
        UPDATE store_settings SET id = gen_random_uuid() WHERE id IS NULL;
        ALTER TABLE store_settings ALTER COLUMN id SET NOT NULL;
        ALTER TABLE store_settings DROP CONSTRAINT IF EXISTS store_settings_pkey;
        ALTER TABLE store_settings ADD PRIMARY KEY (id);
        ALTER TABLE store_settings ADD CONSTRAINT uq_store_settings_tenant_key UNIQUE (tenant_id, key);
    """),
    # v36 — clinic referential integrity: patient_id FKs (P0 #5)
    ("v36_clinic_patient_fks", """
        -- Ensure new tables exist (create_all is disabled on Vercel)
        CREATE TABLE IF NOT EXISTS clinic_invoices (
            id varchar(36) PRIMARY KEY DEFAULT gen_random_uuid()::text,
            tenant_id uuid NOT NULL,
            invoice_ref varchar(32) NOT NULL,
            patient_id varchar(36) NOT NULL,
            patient_name varchar(128) NOT NULL,
            appointment_id varchar(36),
            encounter_ref varchar(32),
            charges jsonb NOT NULL DEFAULT '[]'::jsonb,
            total double precision NOT NULL DEFAULT 0,
            copay_percent double precision NOT NULL DEFAULT 0,
            insurance_amount double precision NOT NULL DEFAULT 0,
            patient_amount double precision NOT NULL DEFAULT 0,
            paid_amount double precision NOT NULL DEFAULT 0,
            status varchar(32) NOT NULL DEFAULT 'pending',
            payment_method varchar(32) NOT NULL DEFAULT 'cash',
            created_at timestamptz NOT NULL DEFAULT now(),
            paid_at timestamptz
        );
        CREATE TABLE IF NOT EXISTS clinic_insurance_claims (
            id varchar(36) PRIMARY KEY DEFAULT gen_random_uuid()::text,
            tenant_id uuid NOT NULL,
            claim_ref varchar(32) NOT NULL,
            patient_id varchar(36) NOT NULL,
            patient_name varchar(128) NOT NULL,
            invoice_id varchar(36),
            insurance_provider varchar(128) NOT NULL,
            policy_no varchar(64) NOT NULL DEFAULT 'N/A',
            copay_percent double precision NOT NULL DEFAULT 0,
            claimed_amount double precision NOT NULL DEFAULT 0,
            approved_amount double precision NOT NULL DEFAULT 0,
            status varchar(32) NOT NULL DEFAULT 'submitted',
            submitted_at timestamptz NOT NULL DEFAULT now(),
            resolved_at timestamptz,
            notes text NOT NULL DEFAULT ''
        );
        -- RLS + tenant_id default
        ALTER TABLE clinic_invoices ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
        ALTER TABLE clinic_insurance_claims ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;

        DELETE FROM clinic_appointments WHERE patient_id NOT IN (SELECT id FROM clinic_patients);
        DELETE FROM clinic_encounters WHERE patient_id NOT IN (SELECT id FROM clinic_patients);
        DELETE FROM clinic_prescriptions WHERE patient_id NOT IN (SELECT id FROM clinic_patients);
        DELETE FROM clinic_lab_orders WHERE patient_id NOT IN (SELECT id FROM clinic_patients);
        DELETE FROM clinic_invoices WHERE patient_id NOT IN (SELECT id FROM clinic_patients);
        DELETE FROM clinic_insurance_claims WHERE patient_id NOT IN (SELECT id FROM clinic_patients);

        DO $fn$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_clinic_appointments_patient') THEN
                ALTER TABLE clinic_appointments ADD CONSTRAINT fk_clinic_appointments_patient FOREIGN KEY (patient_id) REFERENCES clinic_patients(id) ON DELETE CASCADE;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_clinic_encounters_patient') THEN
                ALTER TABLE clinic_encounters ADD CONSTRAINT fk_clinic_encounters_patient FOREIGN KEY (patient_id) REFERENCES clinic_patients(id) ON DELETE CASCADE;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_clinic_prescriptions_patient') THEN
                ALTER TABLE clinic_prescriptions ADD CONSTRAINT fk_clinic_prescriptions_patient FOREIGN KEY (patient_id) REFERENCES clinic_patients(id) ON DELETE CASCADE;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_clinic_lab_orders_patient') THEN
                ALTER TABLE clinic_lab_orders ADD CONSTRAINT fk_clinic_lab_orders_patient FOREIGN KEY (patient_id) REFERENCES clinic_patients(id) ON DELETE CASCADE;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_clinic_invoices_patient') THEN
                ALTER TABLE clinic_invoices ADD CONSTRAINT fk_clinic_invoices_patient FOREIGN KEY (patient_id) REFERENCES clinic_patients(id) ON DELETE CASCADE;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_clinic_claims_patient') THEN
                ALTER TABLE clinic_insurance_claims ADD CONSTRAINT fk_clinic_claims_patient FOREIGN KEY (patient_id) REFERENCES clinic_patients(id) ON DELETE CASCADE;
            END IF;
        END
        $fn$;
    """),
    # v37 — rename module id 'clinic' -> 'healthcare_clinic' (naming convention pilot)
    ("v37_rename_clinic_module", """
        UPDATE tenants SET active_modules = (
            SELECT jsonb_agg(CASE WHEN elem = 'clinic' THEN 'healthcare_clinic' ELSE elem END)
            FROM jsonb_array_elements_text(active_modules) AS elem
        ) WHERE active_modules @> '["clinic"]'::jsonb;

        UPDATE store_settings SET value = (
            SELECT jsonb_agg(CASE WHEN elem = 'clinic' THEN 'healthcare_clinic' ELSE elem END)::text
            FROM jsonb_array_elements_text(value::jsonb) AS elem
        ) WHERE key = 'installed_modules' AND value::jsonb @> '["clinic"]'::jsonb;
    """),
    # v38 — RLS enforcement for healthcare & vertical module tables
    ("v38_module_rls", """
        DO $$
        DECLARE
            tbl text;
            tables text[] := ARRAY[
                'clinic_patients',
                'clinic_appointments',
                'clinic_encounters',
                'clinic_prescriptions',
                'clinic_lab_orders',
                'clinic_beds',
                'clinic_inpatient_beds',
                'clinic_invoices',
                'clinic_insurance_claims'
            ];
        BEGIN
            FOREACH tbl IN ARRAY tables LOOP
                IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'public' AND table_name = tbl) THEN
                    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY;', tbl);
                    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY;', tbl);
                    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = tbl AND policyname = 'tenant_isolation') THEN
                        EXECUTE format('
                            CREATE POLICY tenant_isolation ON %I
                            USING (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid OR current_setting(''app.bypass'', true) = ''on'')
                            WITH CHECK (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid OR current_setting(''app.bypass'', true) = ''on'');
                        ', tbl);
                    END IF;
                END IF;
            END LOOP;
        END $$;
    """),
    # v39 — RLS enforcement for clinic inpatient beds
    ("v39_inpatient_beds_rls", """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'public' AND table_name = 'clinic_inpatient_beds') THEN
                ALTER TABLE clinic_inpatient_beds ENABLE ROW LEVEL SECURITY;
                ALTER TABLE clinic_inpatient_beds FORCE ROW LEVEL SECURITY;
                IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'clinic_inpatient_beds' AND policyname = 'tenant_isolation') THEN
                    CREATE POLICY tenant_isolation ON clinic_inpatient_beds
                        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
                        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
                END IF;
            END IF;
        END $$;
    """),
    # v40 — Standalone Healthcare ERP 24 Modules tables and RLS enforcement
    ("v40_healthcare_standalone_suite", """
        CREATE TABLE IF NOT EXISTS hlt_facilities (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            name VARCHAR(150) NOT NULL,
            name_en VARCHAR(150),
            code VARCHAR(50) NOT NULL,
            facility_type VARCHAR(50) DEFAULT 'clinic',
            phone VARCHAR(50),
            email VARCHAR(100),
            license_no VARCHAR(100),
            accreditation VARCHAR(100),
            currency VARCHAR(10) DEFAULT 'SAR',
            operating_hours JSONB,
            is_active BOOLEAN DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE TABLE IF NOT EXISTS hlt_departments (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            facility_id INTEGER NOT NULL REFERENCES hlt_facilities(id) ON DELETE CASCADE,
            name VARCHAR(100) NOT NULL,
            name_en VARCHAR(100),
            code VARCHAR(50) NOT NULL,
            dept_type VARCHAR(50) DEFAULT 'outpatient',
            floor VARCHAR(50),
            is_active BOOLEAN DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE TABLE IF NOT EXISTS hlt_patients (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            mrn VARCHAR(50) NOT NULL,
            national_id VARCHAR(50),
            first_name VARCHAR(100) NOT NULL,
            last_name VARCHAR(100) NOT NULL,
            date_of_birth DATE,
            gender VARCHAR(20) DEFAULT 'unknown',
            phone VARCHAR(50) NOT NULL,
            email VARCHAR(100),
            blood_group VARCHAR(10),
            emergency_contact_name VARCHAR(100),
            emergency_contact_phone VARCHAR(50),
            guardian_name VARCHAR(100),
            is_merged BOOLEAN DEFAULT FALSE,
            merged_into_id INTEGER,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE TABLE IF NOT EXISTS hlt_appointments (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            appointment_number VARCHAR(50) NOT NULL,
            patient_id INTEGER NOT NULL,
            doctor_id INTEGER NOT NULL,
            department_id INTEGER,
            service_type VARCHAR(50) DEFAULT 'consultation',
            appointment_date DATE NOT NULL,
            start_time VARCHAR(20) NOT NULL,
            end_time VARCHAR(20),
            status VARCHAR(30) DEFAULT 'scheduled',
            cancellation_reason TEXT,
            queue_number INTEGER,
            notes TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE TABLE IF NOT EXISTS hlt_medical_staff (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            staff_type VARCHAR(50) DEFAULT 'physician',
            first_name VARCHAR(100) NOT NULL,
            last_name VARCHAR(100) NOT NULL,
            specialty VARCHAR(100) NOT NULL,
            license_number VARCHAR(100),
            license_expiry DATE,
            consultation_fee NUMERIC(10, 2) DEFAULT 0.0,
            commission_rate NUMERIC(5, 2) DEFAULT 0.0,
            phone VARCHAR(50),
            email VARCHAR(100),
            is_active BOOLEAN DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE TABLE IF NOT EXISTS hlt_patient_vitals (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            patient_id INTEGER NOT NULL,
            systolic_bp INTEGER,
            diastolic_bp INTEGER,
            pulse_rate INTEGER,
            temperature NUMERIC(4, 1),
            respiratory_rate INTEGER,
            oxygen_saturation INTEGER,
            height_cm NUMERIC(5, 1),
            weight_kg NUMERIC(5, 1),
            bmi NUMERIC(4, 1),
            recorded_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE TABLE IF NOT EXISTS hlt_patient_allergies (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            patient_id INTEGER NOT NULL,
            allergen VARCHAR(150) NOT NULL,
            allergy_type VARCHAR(50) DEFAULT 'medication',
            severity VARCHAR(50) DEFAULT 'moderate',
            reaction VARCHAR(200),
            is_active BOOLEAN DEFAULT TRUE
        );
        CREATE TABLE IF NOT EXISTS hlt_clinical_encounters (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            encounter_number VARCHAR(50) NOT NULL,
            patient_id INTEGER NOT NULL,
            doctor_id INTEGER NOT NULL,
            chief_complaint TEXT NOT NULL,
            examination TEXT,
            diagnosis VARCHAR(255),
            icd10_code VARCHAR(50),
            treatment_plan TEXT,
            status VARCHAR(30) DEFAULT 'draft',
            signed_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE TABLE IF NOT EXISTS hlt_inpatient_admissions (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            admission_number VARCHAR(50) NOT NULL,
            patient_id INTEGER NOT NULL,
            doctor_id INTEGER NOT NULL,
            ward_id INTEGER,
            bed_id INTEGER,
            admission_date TIMESTAMPTZ NOT NULL DEFAULT now(),
            discharge_date TIMESTAMPTZ,
            admission_reason TEXT NOT NULL,
            discharge_summary TEXT,
            status VARCHAR(30) DEFAULT 'admitted'
        );
        CREATE TABLE IF NOT EXISTS hlt_hospital_wards (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            name VARCHAR(100) NOT NULL,
            code VARCHAR(50) NOT NULL,
            ward_type VARCHAR(50) DEFAULT 'general',
            floor VARCHAR(50),
            is_active BOOLEAN DEFAULT TRUE
        );
        CREATE TABLE IF NOT EXISTS hlt_hospital_beds (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            ward_id INTEGER NOT NULL REFERENCES hlt_hospital_wards(id) ON DELETE CASCADE,
            bed_number VARCHAR(50) NOT NULL,
            bed_type VARCHAR(50) DEFAULT 'standard',
            daily_rate NUMERIC(10, 2) DEFAULT 0.0,
            status VARCHAR(30) DEFAULT 'available',
            current_patient_id INTEGER
        );
        CREATE TABLE IF NOT EXISTS hlt_mar_records (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            patient_id INTEGER NOT NULL,
            medication_name VARCHAR(150) NOT NULL,
            dosage VARCHAR(50) NOT NULL,
            route VARCHAR(30) DEFAULT 'oral',
            scheduled_time VARCHAR(30) NOT NULL,
            status VARCHAR(30) DEFAULT 'given',
            nurse_notes TEXT,
            administered_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE TABLE IF NOT EXISTS hlt_lab_catalog (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            code VARCHAR(50) NOT NULL,
            name VARCHAR(150) NOT NULL,
            category VARCHAR(50) DEFAULT 'biochemistry',
            sample_type VARCHAR(50) DEFAULT 'blood',
            unit VARCHAR(30),
            normal_range VARCHAR(100),
            price NUMERIC(10, 2) DEFAULT 0.0
        );
        CREATE TABLE IF NOT EXISTS hlt_lab_specimens (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            barcode VARCHAR(50) NOT NULL,
            patient_id INTEGER NOT NULL,
            test_id INTEGER NOT NULL,
            result_value VARCHAR(100),
            is_abnormal BOOLEAN DEFAULT FALSE,
            is_critical BOOLEAN DEFAULT FALSE,
            status VARCHAR(30) DEFAULT 'collected',
            completed_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE TABLE IF NOT EXISTS hlt_radiology_orders (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            order_number VARCHAR(50) NOT NULL,
            patient_id INTEGER NOT NULL,
            doctor_id INTEGER NOT NULL,
            modality VARCHAR(20) NOT NULL,
            body_part VARCHAR(100) NOT NULL,
            clinical_notes TEXT,
            findings TEXT,
            status VARCHAR(30) DEFAULT 'scheduled',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE TABLE IF NOT EXISTS hlt_pharmacy_formulary (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            code VARCHAR(50) NOT NULL,
            trade_name VARCHAR(150) NOT NULL,
            generic_name VARCHAR(150) NOT NULL,
            dosage_form VARCHAR(50) DEFAULT 'tablet',
            strength VARCHAR(50),
            unit_price NUMERIC(10, 2) DEFAULT 0.0,
            stock_qty INTEGER DEFAULT 0,
            is_controlled BOOLEAN DEFAULT FALSE
        );
        CREATE TABLE IF NOT EXISTS hlt_prescription_dispense (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            patient_id INTEGER NOT NULL,
            medication_id INTEGER NOT NULL,
            quantity INTEGER DEFAULT 1,
            dispensed_by VARCHAR(100),
            dispensed_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE TABLE IF NOT EXISTS hlt_emergency_admissions (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            case_number VARCHAR(50) NOT NULL,
            patient_id INTEGER NOT NULL,
            triage_level INTEGER DEFAULT 3,
            chief_complaint TEXT NOT NULL,
            arrival_mode VARCHAR(50) DEFAULT 'walk_in',
            assigned_bay VARCHAR(50),
            status VARCHAR(30) DEFAULT 'triaged',
            arrived_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE TABLE IF NOT EXISTS hlt_surgical_cases (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            case_number VARCHAR(50) NOT NULL,
            patient_id INTEGER NOT NULL,
            surgeon_id INTEGER NOT NULL,
            theater_name VARCHAR(50) NOT NULL,
            procedure_name VARCHAR(200) NOT NULL,
            scheduled_date DATE NOT NULL,
            who_checklist_completed BOOLEAN DEFAULT FALSE,
            status VARCHAR(30) DEFAULT 'scheduled',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE TABLE IF NOT EXISTS hlt_patient_invoices (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            invoice_number VARCHAR(50) NOT NULL,
            patient_id INTEGER NOT NULL,
            total_amount NUMERIC(10, 2) DEFAULT 0.0,
            insurance_share NUMERIC(10, 2) DEFAULT 0.0,
            patient_share NUMERIC(10, 2) DEFAULT 0.0,
            paid_amount NUMERIC(10, 2) DEFAULT 0.0,
            payment_status VARCHAR(30) DEFAULT 'unpaid',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE TABLE IF NOT EXISTS hlt_insurance_claims (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            claim_number VARCHAR(50) NOT NULL,
            provider_name VARCHAR(100) NOT NULL,
            patient_id INTEGER NOT NULL,
            claimed_amount NUMERIC(10, 2) DEFAULT 0.0,
            approved_amount NUMERIC(10, 2) DEFAULT 0.0,
            status VARCHAR(30) DEFAULT 'submitted',
            rejection_reason TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE TABLE IF NOT EXISTS hlt_medical_items (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            item_code VARCHAR(50) NOT NULL,
            name VARCHAR(150) NOT NULL,
            category VARCHAR(50) DEFAULT 'consumable',
            unit VARCHAR(30) DEFAULT 'piece',
            stock_qty INTEGER DEFAULT 0,
            min_alert_qty INTEGER DEFAULT 10,
            cost_price NUMERIC(10, 2) DEFAULT 0.0
        );
        CREATE TABLE IF NOT EXISTS hlt_cost_centers (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            code VARCHAR(50) NOT NULL,
            name VARCHAR(100) NOT NULL,
            center_type VARCHAR(50) DEFAULT 'cost_center',
            budget NUMERIC(12, 2) DEFAULT 0.0,
            actual_spent NUMERIC(12, 2) DEFAULT 0.0
        );
        CREATE TABLE IF NOT EXISTS hlt_clinical_credentials (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            staff_id INTEGER NOT NULL,
            credential_title VARCHAR(150) NOT NULL,
            issuing_authority VARCHAR(100) NOT NULL,
            expiry_date DATE NOT NULL,
            status VARCHAR(30) DEFAULT 'active'
        );
        CREATE TABLE IF NOT EXISTS hlt_biomedical_devices (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            asset_tag VARCHAR(50) NOT NULL,
            device_name VARCHAR(150) NOT NULL,
            serial_number VARCHAR(100),
            department_name VARCHAR(100),
            last_calibration_date DATE,
            next_calibration_due DATE,
            status VARCHAR(30) DEFAULT 'operational'
        );
        CREATE TABLE IF NOT EXISTS hlt_portal_requests (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            patient_id INTEGER NOT NULL,
            request_type VARCHAR(50) NOT NULL,
            details TEXT,
            status VARCHAR(30) DEFAULT 'submitted',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE TABLE IF NOT EXISTS hlt_teleconsultations (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            session_id VARCHAR(100) NOT NULL,
            patient_id INTEGER NOT NULL,
            doctor_id INTEGER NOT NULL,
            scheduled_at TIMESTAMPTZ NOT NULL,
            meeting_link VARCHAR(255),
            status VARCHAR(30) DEFAULT 'waiting',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE TABLE IF NOT EXISTS hlt_alerts (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            alert_type VARCHAR(50) NOT NULL,
            patient_id INTEGER,
            title VARCHAR(150) NOT NULL,
            message TEXT NOT NULL,
            priority VARCHAR(20) DEFAULT 'normal',
            is_read BOOLEAN DEFAULT FALSE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE TABLE IF NOT EXISTS hlt_daily_metrics (
            id SERIAL PRIMARY KEY,
            tenant_id uuid NOT NULL,
            metric_date DATE NOT NULL,
            total_visits INTEGER DEFAULT 0,
            admissions_count INTEGER DEFAULT 0,
            discharges_count INTEGER DEFAULT 0,
            bed_occupancy_rate NUMERIC(5, 2) DEFAULT 0.0,
            average_wait_minutes INTEGER DEFAULT 0,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );

        -- Apply Row-Level Security (RLS) to all 24 healthcare tables
        DO $$
        DECLARE
            tbl text;
            tables text[] := ARRAY[
                'hlt_facilities', 'hlt_departments', 'hlt_patients', 'hlt_appointments',
                'hlt_medical_staff', 'hlt_patient_vitals', 'hlt_patient_allergies',
                'hlt_clinical_encounters', 'hlt_inpatient_admissions', 'hlt_hospital_wards',
                'hlt_hospital_beds', 'hlt_mar_records', 'hlt_lab_catalog', 'hlt_lab_specimens',
                'hlt_radiology_orders', 'hlt_pharmacy_formulary', 'hlt_prescription_dispense',
                'hlt_emergency_admissions', 'hlt_surgical_cases', 'hlt_patient_invoices',
                'hlt_insurance_claims', 'hlt_medical_items', 'hlt_cost_centers',
                'hlt_clinical_credentials', 'hlt_biomedical_devices', 'hlt_portal_requests',
                'hlt_teleconsultations', 'hlt_alerts', 'hlt_daily_metrics'
            ];
        BEGIN
            FOREACH tbl IN ARRAY tables LOOP
                IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'public' AND table_name = tbl) THEN
                    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY;', tbl);
                    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY;', tbl);
                    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = tbl AND policyname = 'tenant_isolation') THEN
                        EXECUTE format('
                            CREATE POLICY tenant_isolation ON %I
                            USING (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid OR current_setting(''app.bypass'', true) = ''on'')
                            WITH CHECK (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid OR current_setting(''app.bypass'', true) = ''on'');
                        ', tbl);
                    END IF;
                END IF;
            END LOOP;
        END $$;
    """),
    # v41 — Hospitality Suite (Banquets, Rooms, Housekeeping, Folios, Night Audit) RLS enforcement
    ("v41_hospitality_suite_rls", """
        CREATE TABLE IF NOT EXISTS hotel_banquet_events (
            id VARCHAR(36) PRIMARY KEY,
            tenant_id uuid NOT NULL DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
            booking_ref VARCHAR(32) NOT NULL,
            hall_name VARCHAR(128) NOT NULL,
            client_name VARCHAR(128) NOT NULL,
            client_phone VARCHAR(32) NOT NULL,
            event_type VARCHAR(64) NOT NULL,
            event_date VARCHAR(32) NOT NULL,
            start_time VARCHAR(32) NOT NULL,
            end_time VARCHAR(32) NOT NULL,
            guest_count INTEGER DEFAULT 100,
            catering_package VARCHAR(128) NOT NULL,
            total_amount DOUBLE PRECISION DEFAULT 0.0,
            deposit_amount DOUBLE PRECISION DEFAULT 0.0,
            status VARCHAR(32) DEFAULT 'confirmed',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );

        DO $$
        DECLARE
            tbl text;
            hotel_tables text[] := ARRAY[
                'hotel_rooms',
                'hotel_reservations',
                'hotel_folio_items',
                'hotel_housekeeping_tasks',
                'hotel_night_audits',
                'hotel_banquet_events'
            ];
        BEGIN
            FOREACH tbl IN ARRAY hotel_tables LOOP
                IF to_regclass('public.' || tbl) IS NOT NULL THEN
                    EXECUTE format('ALTER TABLE %I ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid;', tbl);
                    EXECUTE format('CREATE INDEX IF NOT EXISTS idx_%s_tenant ON %I (tenant_id);', tbl, tbl);
                    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY;', tbl);
                    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY;', tbl);
                    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = tbl AND policyname = 'tenant_isolation') THEN
                        EXECUTE format('
                            CREATE POLICY tenant_isolation ON %I
                            USING (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid OR current_setting(''app.bypass'', true) = ''on'')
                            WITH CHECK (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid OR current_setting(''app.bypass'', true) = ''on'');
                        ', tbl);
                    END IF;
                END IF;
            END LOOP;
        END $$;
    """),

    # v42 — Platform-wide RBAC & ABAC Suite (Positions, Account Types, Roles, Permissions, Overrides, Break-Glass & HIPAA Audit)
    ("v42_platform_rbac_abac_suite", """
        -- 1. Extend users with account_type
        ALTER TABLE users ADD COLUMN IF NOT EXISTS account_type VARCHAR(32) NOT NULL DEFAULT 'employee';

        -- 2. Positions Catalog (Job Titles A-I)
        CREATE TABLE IF NOT EXISTS org_positions (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID,
            code VARCHAR(64) NOT NULL,
            name VARCHAR(128) NOT NULL,
            name_en VARCHAR(128) NOT NULL,
            category VARCHAR(64) NOT NULL,
            department_name VARCHAR(128),
            description TEXT,
            is_active BOOLEAN DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE UNIQUE INDEX IF NOT EXISTS uq_position_code_tenant ON org_positions(code, COALESCE(tenant_id, '00000000-0000-0000-0000-000000000000'::uuid));
        CREATE INDEX IF NOT EXISTS idx_org_positions_cat ON org_positions(category);

        -- 3. Granular System Permissions Catalog
        CREATE TABLE IF NOT EXISTS sys_permissions (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            code VARCHAR(64) UNIQUE NOT NULL,
            module VARCHAR(64) NOT NULL,
            action VARCHAR(32) NOT NULL,
            name VARCHAR(128) NOT NULL,
            name_en VARCHAR(128) NOT NULL,
            description TEXT,
            is_clinical BOOLEAN DEFAULT FALSE,
            data_sensitivity VARCHAR(32) DEFAULT 'normal',
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS idx_sys_permissions_module ON sys_permissions(module);

        -- 4. Roles (RBAC)
        CREATE TABLE IF NOT EXISTS sys_roles (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID,
            code VARCHAR(64) NOT NULL,
            name VARCHAR(128) NOT NULL,
            name_en VARCHAR(128) NOT NULL,
            description TEXT,
            is_system BOOLEAN DEFAULT FALSE,
            is_clinical BOOLEAN DEFAULT FALSE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE UNIQUE INDEX IF NOT EXISTS uq_sys_role_code_tenant ON sys_roles(code, COALESCE(tenant_id, '00000000-0000-0000-0000-000000000000'::uuid));

        -- 5. Role Permissions Junction
        CREATE TABLE IF NOT EXISTS sys_role_permissions (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            role_id UUID NOT NULL REFERENCES sys_roles(id) ON DELETE CASCADE,
            permission_id UUID NOT NULL REFERENCES sys_permissions(id) ON DELETE CASCADE,
            CONSTRAINT uq_role_permission UNIQUE (role_id, permission_id)
        );

        -- 6. User Position Assignment
        CREATE TABLE IF NOT EXISTS user_positions (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            position_id UUID NOT NULL REFERENCES org_positions(id) ON DELETE CASCADE,
            department_id INTEGER,
            department_name VARCHAR(128),
            start_date DATE DEFAULT CURRENT_DATE,
            end_date DATE,
            is_primary BOOLEAN DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );

        -- 7. User Role Assignments (with ABAC facility and department scope)
        CREATE TABLE IF NOT EXISTS user_role_assignments (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            role_id UUID NOT NULL REFERENCES sys_roles(id) ON DELETE CASCADE,
            facility_id INTEGER,
            department_id INTEGER,
            valid_from TIMESTAMPTZ,
            valid_until TIMESTAMPTZ,
            is_active BOOLEAN DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );

        -- 8. User Facility Assignments (Physical ABAC boundary)
        CREATE TABLE IF NOT EXISTS user_facility_assignments (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            facility_id INTEGER NOT NULL,
            facility_name VARCHAR(150) NOT NULL,
            department_id INTEGER,
            department_name VARCHAR(150),
            is_primary BOOLEAN DEFAULT TRUE,
            can_switch_facility BOOLEAN DEFAULT FALSE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );

        -- 9. Explicit User Permission Overrides
        CREATE TABLE IF NOT EXISTS user_permission_overrides (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            permission_id UUID NOT NULL REFERENCES sys_permissions(id) ON DELETE CASCADE,
            override_type VARCHAR(16) NOT NULL,
            reason TEXT,
            granted_by UUID REFERENCES users(id),
            expires_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_user_perm_override UNIQUE (user_id, permission_id)
        );

        -- 10. Patient Access Assignments (ABAC Patient Boundary)
        CREATE TABLE IF NOT EXISTS patient_access_assignments (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            patient_id INTEGER NOT NULL,
            encounter_id INTEGER,
            admission_id INTEGER,
            assignment_type VARCHAR(32) DEFAULT 'primary_physician',
            access_level VARCHAR(32) DEFAULT 'full',
            is_active BOOLEAN DEFAULT TRUE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );

        -- 11. Temporary Access Grants (Emergency Break-Glass & Delegation)
        CREATE TABLE IF NOT EXISTS temporary_access_grants (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            target_patient_id INTEGER,
            target_facility_id INTEGER,
            grant_reason TEXT NOT NULL,
            granted_role_id UUID REFERENCES sys_roles(id),
            granted_permissions JSONB DEFAULT '[]'::jsonb,
            authorized_by UUID REFERENCES users(id),
            starts_at TIMESTAMPTZ DEFAULT now(),
            expires_at TIMESTAMPTZ NOT NULL,
            is_revoked BOOLEAN DEFAULT FALSE,
            revoked_at TIMESTAMPTZ,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );

        -- 12. User Access Audit Log (HIPAA/GDPR Grade)
        CREATE TABLE IF NOT EXISTS user_access_audits (
            id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id UUID NOT NULL,
            user_id UUID REFERENCES users(id) ON DELETE SET NULL,
            account_type VARCHAR(32) DEFAULT 'employee',
            action VARCHAR(64) NOT NULL,
            resource_type VARCHAR(64) NOT NULL,
            resource_id VARCHAR(64),
            is_clinical BOOLEAN DEFAULT FALSE,
            decision VARCHAR(16) DEFAULT 'granted',
            facility_id INTEGER,
            department_id INTEGER,
            ip_address VARCHAR(64),
            user_agent TEXT,
            details JSONB DEFAULT '{}'::jsonb,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );

        -- 13. Tenant Isolation & Row-Level Security Policies
        DO $$
        DECLARE
            tbl text;
            authz_tables text[] := ARRAY[
                'user_positions',
                'user_role_assignments',
                'user_facility_assignments',
                'user_permission_overrides',
                'patient_access_assignments',
                'temporary_access_grants',
                'user_access_audits'
            ];
        BEGIN
            FOREACH tbl IN ARRAY authz_tables LOOP
                IF to_regclass('public.' || tbl) IS NOT NULL THEN
                    EXECUTE format('ALTER TABLE %I ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid;', tbl);
                    EXECUTE format('CREATE INDEX IF NOT EXISTS idx_%s_tenant ON %I (tenant_id);', tbl, tbl);
                    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY;', tbl);
                    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY;', tbl);
                    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = tbl AND policyname = 'tenant_isolation') THEN
                        EXECUTE format('
                            CREATE POLICY tenant_isolation ON %I
                            USING (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid OR current_setting(''app.bypass'', true) = ''on'')
                            WITH CHECK (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid OR current_setting(''app.bypass'', true) = ''on'');
                        ', tbl);
                    END IF;
                END IF;
            END LOOP;
        END $$;
    """),
    # v45 — DB-01: Global Row Level Security enforcement across ALL tenant-scoped tables
    ("v45_global_tenant_rls_enforcement", """
        DO $$
        DECLARE
            rec RECORD;
        BEGIN
            FOR rec IN
                SELECT c.table_name
                FROM information_schema.columns c
                JOIN information_schema.tables t 
                  ON t.table_name = c.table_name 
                 AND t.table_schema = c.table_schema
                WHERE c.table_schema = 'public'
                  AND c.column_name = 'tenant_id'
                  AND t.table_type = 'BASE TABLE'
            LOOP
                EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY;', rec.table_name);
                EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY;', rec.table_name);
                IF NOT EXISTS (
                    SELECT 1 FROM pg_policies 
                    WHERE schemaname = 'public' 
                      AND tablename = rec.table_name 
                      AND policyname = 'tenant_isolation'
                ) THEN
                    EXECUTE format('
                        CREATE POLICY tenant_isolation ON %I
                        USING (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid OR current_setting(''app.bypass'', true) = ''on'')
                        WITH CHECK (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid OR current_setting(''app.bypass'', true) = ''on'');
                    ', rec.table_name);
                END IF;
            END LOOP;
        END $$;
    """),
    # v46 — products reorder_level column
    ("v46_products_reorder_level", """
        ALTER TABLE products ADD COLUMN IF NOT EXISTS reorder_level INTEGER NOT NULL DEFAULT 5;
    """),
    # v47 — owner accounts (one owner, many workspaces) and gateway payment log.
    # Backfills one owner account per existing workspace from its first admin,
    # reusing that admin's username and password.
    ("v47_owner_accounts", """
        CREATE TABLE IF NOT EXISTS owner_accounts (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            login varchar(64) NOT NULL UNIQUE,
            full_name varchar(128) NOT NULL,
            email varchar(254),
            phone varchar(32),
            password_hash varchar(256) NOT NULL,
            is_active boolean NOT NULL DEFAULT true,
            settings jsonb NOT NULL DEFAULT '{}'::jsonb,
            last_login_at timestamptz,
            created_at timestamptz DEFAULT now()
        );
        ALTER TABLE tenants ADD COLUMN IF NOT EXISTS owner_account_id uuid REFERENCES owner_accounts(id) ON DELETE SET NULL;
        CREATE INDEX IF NOT EXISTS ix_tenants_owner_account_id ON tenants (owner_account_id);
        ALTER TABLE users ADD COLUMN IF NOT EXISTS owner_account_id uuid REFERENCES owner_accounts(id) ON DELETE SET NULL;
        CREATE TABLE IF NOT EXISTS payment_transactions (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            provider varchar(32) NOT NULL,
            event_key varchar(128) NOT NULL UNIQUE,
            provider_txn_id varchar(64) NOT NULL,
            invoice_id uuid REFERENCES tenant_billing_invoices(id) ON DELETE SET NULL,
            state varchar(16) NOT NULL,
            amount_cents integer NOT NULL DEFAULT 0,
            currency varchar(8) NOT NULL DEFAULT 'EGP',
            raw jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at timestamptz DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS ix_payment_transactions_provider_txn_id ON payment_transactions (provider_txn_id);
        CREATE INDEX IF NOT EXISTS ix_payment_transactions_invoice_id ON payment_transactions (invoice_id);
        DO $$
        DECLARE
            r RECORD;
            new_id uuid;
            candidate text;
            n int;
        BEGIN
            PERFORM set_config('app.bypass', 'on', true);
            FOR r IN
                SELECT DISTINCT ON (u.tenant_id) u.id AS user_id, u.tenant_id, u.username, u.full_name, u.password_hash
                FROM users u JOIN tenants t ON t.id = u.tenant_id
                WHERE t.owner_account_id IS NULL AND u.is_active AND u.role = 'admin'
                  AND NOT COALESCE(u.is_superadmin, false)
                ORDER BY u.tenant_id, u.created_at
            LOOP
                candidate := lower(r.username);
                n := 1;
                WHILE EXISTS (SELECT 1 FROM owner_accounts WHERE login = candidate) LOOP
                    n := n + 1;
                    candidate := lower(r.username) || '-' || n;
                END LOOP;
                new_id := gen_random_uuid();
                INSERT INTO owner_accounts (id, login, full_name, password_hash)
                VALUES (new_id, candidate, r.full_name, r.password_hash);
                UPDATE tenants SET owner_account_id = new_id WHERE id = r.tenant_id;
                UPDATE users SET owner_account_id = new_id WHERE id = r.user_id;
            END LOOP;
        END $$;
    """),
    # v48 — licences and installations for single-device and LAN workspaces (ADR-005).
    ("v48_licences_and_installations", """
        CREATE TABLE IF NOT EXISTS licences (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL UNIQUE REFERENCES tenants(id) ON DELETE CASCADE,
            mode varchar(16) NOT NULL,
            valid_until timestamptz NOT NULL,
            revoked_at timestamptz,
            created_at timestamptz DEFAULT now(),
            updated_at timestamptz DEFAULT now()
        );
        CREATE TABLE IF NOT EXISTS installations (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            licence_id uuid NOT NULL REFERENCES licences(id) ON DELETE CASCADE,
            mode varchar(16) NOT NULL,
            hostname varchar(128),
            os varchar(64),
            app_version varchar(32),
            last_ip varchar(45),
            last_backup_at timestamptz,
            first_seen_at timestamptz DEFAULT now(),
            last_seen_at timestamptz DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS ix_installations_tenant_id ON installations (tenant_id);
        ALTER TABLE licences ENABLE ROW LEVEL SECURITY;
        ALTER TABLE licences FORCE ROW LEVEL SECURITY;
        -- The v45 loop already made this policy where create_all built the table before v45.
        DROP POLICY IF EXISTS tenant_isolation ON licences;
        CREATE POLICY tenant_isolation ON licences
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
            WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
        ALTER TABLE installations ENABLE ROW LEVEL SECURITY;
        ALTER TABLE installations FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON installations;
        CREATE POLICY tenant_isolation ON installations
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
            WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    """),
    # Workspace isolation (#112): requests bound to a workspace run as mizan_app (SET LOCAL ROLE,
    # app/core/tenancy.py), which cannot bypass RLS, unlike the login role (Neon's owner, or a
    # local superuser). It gets the login role's data rights, now and for tables made later.
    ("v48b_rls_app_role", """
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mizan_app') THEN
                CREATE ROLE mizan_app NOLOGIN NOBYPASSRLS;
            END IF;
        END $$;
        DO $$ BEGIN
            EXECUTE format('GRANT mizan_app TO %I', current_user);
        END $$;
        GRANT USAGE ON SCHEMA public TO mizan_app;
        GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES ON ALL TABLES IN SCHEMA public TO mizan_app;
        GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO mizan_app;
        GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO mizan_app;
        ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES ON TABLES TO mizan_app;
        ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO mizan_app;
        ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT EXECUTE ON FUNCTIONS TO mizan_app;
    """),
    # Codes a workspace types or numbers itself (and the modules' demo seeds) were unique
    # across all workspaces: the second pharmacy to write prescription RX-0001, or the
    # second workspace to seed a module's demo data, got a 500.
    ("v49_tenant_scoped_unique_codes", """
        DO $$ BEGIN
        IF to_regclass('public.school_students') IS NOT NULL THEN
            DROP INDEX IF EXISTS ix_school_students_code;
            CREATE INDEX IF NOT EXISTS ix_school_students_code ON school_students (code);
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_school_students_code') THEN
                ALTER TABLE school_students ADD CONSTRAINT uq_school_students_code UNIQUE (tenant_id, code);
            END IF;
        END IF;
        IF to_regclass('public.pharmacy_prescriptions') IS NOT NULL THEN
            DROP INDEX IF EXISTS ix_pharmacy_prescriptions_rx_number;
            CREATE INDEX IF NOT EXISTS ix_pharmacy_prescriptions_rx_number ON pharmacy_prescriptions (rx_number);
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_pharmacy_prescriptions_rx_number') THEN
                ALTER TABLE pharmacy_prescriptions ADD CONSTRAINT uq_pharmacy_prescriptions_rx_number UNIQUE (tenant_id, rx_number);
            END IF;
        END IF;
        IF to_regclass('public.logistics_vehicles') IS NOT NULL THEN
            DROP INDEX IF EXISTS ix_logistics_vehicles_plate_number;
            CREATE INDEX IF NOT EXISTS ix_logistics_vehicles_plate_number ON logistics_vehicles (plate_number);
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_logistics_vehicles_plate_number') THEN
                ALTER TABLE logistics_vehicles ADD CONSTRAINT uq_logistics_vehicles_plate_number UNIQUE (tenant_id, plate_number);
            END IF;
        END IF;
        IF to_regclass('public.logistics_route_trips') IS NOT NULL THEN
            DROP INDEX IF EXISTS ix_logistics_route_trips_trip_code;
            CREATE INDEX IF NOT EXISTS ix_logistics_route_trips_trip_code ON logistics_route_trips (trip_code);
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_logistics_route_trips_trip_code') THEN
                ALTER TABLE logistics_route_trips ADD CONSTRAINT uq_logistics_route_trips_trip_code UNIQUE (tenant_id, trip_code);
            END IF;
        END IF;
        IF to_regclass('public.ecom_order_fulfillments') IS NOT NULL THEN
            DROP INDEX IF EXISTS ix_ecom_order_fulfillments_order_number;
            CREATE INDEX IF NOT EXISTS ix_ecom_order_fulfillments_order_number ON ecom_order_fulfillments (order_number);
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_ecom_order_fulfillments_order_number') THEN
                ALTER TABLE ecom_order_fulfillments ADD CONSTRAINT uq_ecom_order_fulfillments_order_number UNIQUE (tenant_id, order_number);
            END IF;
        END IF;
        IF to_regclass('public.wms_bin_locations') IS NOT NULL THEN
            DROP INDEX IF EXISTS ix_wms_bin_locations_bin_code;
            CREATE INDEX IF NOT EXISTS ix_wms_bin_locations_bin_code ON wms_bin_locations (bin_code);
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_wms_bin_locations_bin_code') THEN
                ALTER TABLE wms_bin_locations ADD CONSTRAINT uq_wms_bin_locations_bin_code UNIQUE (tenant_id, bin_code);
            END IF;
        END IF;
        IF to_regclass('public.wms_client_accounts') IS NOT NULL THEN
            DROP INDEX IF EXISTS ix_wms_client_accounts_client_code;
            CREATE INDEX IF NOT EXISTS ix_wms_client_accounts_client_code ON wms_client_accounts (client_code);
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_wms_client_accounts_client_code') THEN
                ALTER TABLE wms_client_accounts ADD CONSTRAINT uq_wms_client_accounts_client_code UNIQUE (tenant_id, client_code);
            END IF;
        END IF;
        IF to_regclass('public.wms_cross_dock_orders') IS NOT NULL THEN
            DROP INDEX IF EXISTS ix_wms_cross_dock_orders_cross_dock_code;
            CREATE INDEX IF NOT EXISTS ix_wms_cross_dock_orders_cross_dock_code ON wms_cross_dock_orders (cross_dock_code);
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_wms_cross_dock_orders_cross_dock_code') THEN
                ALTER TABLE wms_cross_dock_orders ADD CONSTRAINT uq_wms_cross_dock_orders_cross_dock_code UNIQUE (tenant_id, cross_dock_code);
            END IF;
        END IF;
        IF to_regclass('public.wms_picking_waves') IS NOT NULL THEN
            DROP INDEX IF EXISTS ix_wms_picking_waves_wave_number;
            CREATE INDEX IF NOT EXISTS ix_wms_picking_waves_wave_number ON wms_picking_waves (wave_number);
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_wms_picking_waves_wave_number') THEN
                ALTER TABLE wms_picking_waves ADD CONSTRAINT uq_wms_picking_waves_wave_number UNIQUE (tenant_id, wave_number);
            END IF;
        END IF;
        IF to_regclass('public.ecom_return_requests') IS NOT NULL THEN
            DROP INDEX IF EXISTS ix_ecom_return_requests_rma_number;
            CREATE INDEX IF NOT EXISTS ix_ecom_return_requests_rma_number ON ecom_return_requests (rma_number);
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_ecom_return_requests_rma_number') THEN
                ALTER TABLE ecom_return_requests ADD CONSTRAINT uq_ecom_return_requests_rma_number UNIQUE (tenant_id, rma_number);
            END IF;
        END IF;
        IF to_regclass('public.wms_billing_invoices') IS NOT NULL THEN
            DROP INDEX IF EXISTS ix_wms_billing_invoices_invoice_number;
            CREATE INDEX IF NOT EXISTS ix_wms_billing_invoices_invoice_number ON wms_billing_invoices (invoice_number);
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_wms_billing_invoices_invoice_number') THEN
                ALTER TABLE wms_billing_invoices ADD CONSTRAINT uq_wms_billing_invoices_invoice_number UNIQUE (tenant_id, invoice_number);
            END IF;
        END IF;
        IF to_regclass('public.logistics_consignments') IS NOT NULL THEN
            DROP INDEX IF EXISTS ix_logistics_consignments_tracking_number;
            CREATE INDEX IF NOT EXISTS ix_logistics_consignments_tracking_number ON logistics_consignments (tracking_number);
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_logistics_consignments_tracking_number') THEN
                ALTER TABLE logistics_consignments ADD CONSTRAINT uq_logistics_consignments_tracking_number UNIQUE (tenant_id, tracking_number);
            END IF;
        END IF;
        IF to_regclass('public.ecom_cod_reconciliations') IS NOT NULL THEN
            DROP INDEX IF EXISTS ix_ecom_cod_reconciliations_remittance_batch;
            CREATE INDEX IF NOT EXISTS ix_ecom_cod_reconciliations_remittance_batch ON ecom_cod_reconciliations (remittance_batch);
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_ecom_cod_reconciliations_remittance_batch') THEN
                ALTER TABLE ecom_cod_reconciliations ADD CONSTRAINT uq_ecom_cod_reconciliations_remittance_batch UNIQUE (tenant_id, remittance_batch);
            END IF;
        END IF;
        END $$;
    """),
    # A workspace's active modules lived in two places: the installed_modules setting (read
    # first by the ERP) and tenants.active_modules (written by the admin panel, read by
    # licences). The column is now the only one (ADR-006 phase 1); the setting wins, since
    # it is what the ERP has been enforcing.
    ("v50_active_modules_single_source", """
        UPDATE tenants t SET active_modules = m.mods
        FROM (
            SELECT tenant_id,
                   CASE WHEN value ~ '^\\s*\\[.*\\]\\s*$' THEN value::jsonb END AS mods
            FROM store_settings WHERE key = 'installed_modules'
        ) m
        WHERE m.tenant_id = t.id AND m.mods IS NOT NULL;
        DELETE FROM store_settings WHERE key = 'installed_modules';
    """),
    # Readable module ids (ADR-006 phase 1): prn → printing, agr → agriculture, …; the
    # manifest-only stubs (retail-pos, restaurant-pos, gym-pos, gym_fitness) map to the modules
    # they stood for. app/catalog/legacy_ids.json keeps the old ids working in code.
    ("v51_readable_module_ids", """
        UPDATE tenants t SET active_modules = (
            SELECT COALESCE(jsonb_agg(x.m ORDER BY x.pos), '[]'::jsonb)
            FROM (
                SELECT COALESCE(l.new_id, e.elem) AS m, MIN(e.ord) AS pos
                FROM jsonb_array_elements_text(t.active_modules) WITH ORDINALITY AS e(elem, ord)
                LEFT JOIN (VALUES
                ('agr', 'agriculture'),
                ('bnk', 'banking'),
                ('cst', 'construction'),
                ('eng', 'energy'),
                ('ent', 'events'),
                ('fod', 'food_manufacturing'),
                ('gov', 'government'),
                ('ins', 'insurance'),
                ('oil', 'oil_gas'),
                ('phm', 'pharma_manufacturing'),
                ('rec', 'real_estate'),
                ('prn', 'printing'),
                ('mfg', 'manufacturing'),
                ('retail-pos', 'pos'),
                ('restaurant-pos', 'restaurant'),
                ('gym-pos', 'gym'),
                ('gym_fitness', 'gym'),
                ('clinic', 'healthcare_clinic')
                ) AS l(old_id, new_id) ON l.old_id = e.elem
                GROUP BY 1
            ) x
        )
        WHERE t.active_modules ?| array['agr', 'bnk', 'cst', 'eng', 'ent', 'fod', 'gov', 'ins', 'oil', 'phm', 'rec', 'prn', 'mfg', 'retail-pos', 'restaurant-pos', 'gym-pos', 'gym_fitness', 'clinic'];
        UPDATE store_settings s SET key = 'mod_settings_' || l.new_id
        FROM (VALUES
                ('agr', 'agriculture'),
                ('bnk', 'banking'),
                ('cst', 'construction'),
                ('eng', 'energy'),
                ('ent', 'events'),
                ('fod', 'food_manufacturing'),
                ('gov', 'government'),
                ('ins', 'insurance'),
                ('oil', 'oil_gas'),
                ('phm', 'pharma_manufacturing'),
                ('rec', 'real_estate'),
                ('prn', 'printing'),
                ('mfg', 'manufacturing'),
                ('retail-pos', 'pos'),
                ('restaurant-pos', 'restaurant'),
                ('gym-pos', 'gym'),
                ('gym_fitness', 'gym'),
                ('clinic', 'healthcare_clinic')
        ) AS l(old_id, new_id)
        WHERE s.key = 'mod_settings_' || l.old_id
          AND NOT EXISTS (SELECT 1 FROM store_settings o WHERE o.tenant_id = s.tenant_id AND o.key = 'mod_settings_' || l.new_id);
    """),
    # Full names (ADR-006): one-word activity ids (discrete_mfg → manufacturing, oil_gas →
    # petroleum, …) and the hospital/hotel modules without hlt_/hot_ prefixes. Stored activities
    # (tenants.sector, business_type), module lists and module settings keys are rewritten;
    # app/catalog/legacy_ids.json keeps the old ids working in code.
    ("v52_full_activity_and_module_names", """
        UPDATE tenants t SET sector = l.new_id
        FROM (VALUES
                ('discrete_mfg', 'manufacturing'),
                ('food_mfg', 'food'),
                ('pharma_mfg', 'pharmaceuticals'),
                ('wms_3pl', 'warehousing'),
                ('law_firm', 'legal'),
                ('field_service', 'maintenance'),
                ('oil_gas', 'petroleum'),
                ('real_estate', 'property')
        ) AS l(old_id, new_id) WHERE t.sector = l.old_id;
        UPDATE tenants t SET business_type = l.new_id
        FROM (VALUES
                ('discrete_mfg', 'manufacturing'),
                ('food_mfg', 'food'),
                ('pharma_mfg', 'pharmaceuticals'),
                ('wms_3pl', 'warehousing'),
                ('law_firm', 'legal'),
                ('field_service', 'maintenance'),
                ('oil_gas', 'petroleum'),
                ('real_estate', 'property')
        ) AS l(old_id, new_id) WHERE t.business_type = l.old_id;
        UPDATE tenants t SET active_modules = (
            SELECT COALESCE(jsonb_agg(x.m ORDER BY x.pos), '[]'::jsonb)
            FROM (
                SELECT COALESCE(l.new_id, e.elem) AS m, MIN(e.ord) AS pos
                FROM jsonb_array_elements_text(t.active_modules) WITH ORDINALITY AS e(elem, ord)
                LEFT JOIN (VALUES
                ('hlt_accounting', 'medical_accounting'),
                ('hlt_admissions', 'admissions'),
                ('hlt_analytics', 'hospital_analytics'),
                ('hlt_appointments', 'appointments'),
                ('hlt_beds', 'beds'),
                ('hlt_billing', 'medical_billing'),
                ('hlt_consultation', 'consultation'),
                ('hlt_emergency', 'emergency'),
                ('hlt_emr', 'emr'),
                ('hlt_equipment_maintenance', 'equipment_maintenance'),
                ('hlt_facility_management', 'facility_management'),
                ('hlt_hr_workforce', 'medical_workforce'),
                ('hlt_insurance', 'health_insurance'),
                ('hlt_inventory_procurement', 'medical_supplies'),
                ('hlt_laboratory', 'laboratory'),
                ('hlt_medical_staff', 'medical_staff'),
                ('hlt_notifications', 'patient_notifications'),
                ('hlt_nursing', 'nursing'),
                ('hlt_patient_identity', 'patient_identity'),
                ('hlt_patient_portal', 'patient_portal'),
                ('hlt_pharmacy', 'hospital_pharmacy'),
                ('hlt_radiology', 'radiology'),
                ('hlt_surgery', 'surgery'),
                ('hlt_telemedicine', 'telemedicine'),
                ('hot_banquet_events', 'banquet_events'),
                ('hot_billing_folio', 'billing_folio'),
                ('hot_pms', 'hotel_pms'),
                ('hot_housekeeping', 'housekeeping'),
                ('hot_night_audit', 'night_audit')
                ) AS l(old_id, new_id) ON l.old_id = e.elem
                GROUP BY 1
            ) x
        )
        WHERE t.active_modules ?| array['hlt_accounting', 'hlt_admissions', 'hlt_analytics', 'hlt_appointments', 'hlt_beds', 'hlt_billing', 'hlt_consultation', 'hlt_emergency', 'hlt_emr', 'hlt_equipment_maintenance', 'hlt_facility_management', 'hlt_hr_workforce', 'hlt_insurance', 'hlt_inventory_procurement', 'hlt_laboratory', 'hlt_medical_staff', 'hlt_notifications', 'hlt_nursing', 'hlt_patient_identity', 'hlt_patient_portal', 'hlt_pharmacy', 'hlt_radiology', 'hlt_surgery', 'hlt_telemedicine', 'hot_banquet_events', 'hot_billing_folio', 'hot_pms', 'hot_housekeeping', 'hot_night_audit'];
        UPDATE store_settings s SET key = 'mod_settings_' || l.new_id
        FROM (VALUES
                ('hlt_accounting', 'medical_accounting'),
                ('hlt_admissions', 'admissions'),
                ('hlt_analytics', 'hospital_analytics'),
                ('hlt_appointments', 'appointments'),
                ('hlt_beds', 'beds'),
                ('hlt_billing', 'medical_billing'),
                ('hlt_consultation', 'consultation'),
                ('hlt_emergency', 'emergency'),
                ('hlt_emr', 'emr'),
                ('hlt_equipment_maintenance', 'equipment_maintenance'),
                ('hlt_facility_management', 'facility_management'),
                ('hlt_hr_workforce', 'medical_workforce'),
                ('hlt_insurance', 'health_insurance'),
                ('hlt_inventory_procurement', 'medical_supplies'),
                ('hlt_laboratory', 'laboratory'),
                ('hlt_medical_staff', 'medical_staff'),
                ('hlt_notifications', 'patient_notifications'),
                ('hlt_nursing', 'nursing'),
                ('hlt_patient_identity', 'patient_identity'),
                ('hlt_patient_portal', 'patient_portal'),
                ('hlt_pharmacy', 'hospital_pharmacy'),
                ('hlt_radiology', 'radiology'),
                ('hlt_surgery', 'surgery'),
                ('hlt_telemedicine', 'telemedicine'),
                ('hot_banquet_events', 'banquet_events'),
                ('hot_billing_folio', 'billing_folio'),
                ('hot_pms', 'hotel_pms'),
                ('hot_housekeeping', 'housekeeping'),
                ('hot_night_audit', 'night_audit')
        ) AS l(old_id, new_id)
        WHERE s.key = 'mod_settings_' || l.old_id
          AND NOT EXISTS (SELECT 1 FROM store_settings o WHERE o.tenant_id = s.tenant_id AND o.key = 'mod_settings_' || l.new_id);
    """),
    # One permission system (ADR-006 phase 3): roles hold their permissions (grants); a user acts
    # as one assigned role (active_role_id). Workspaces can read the platform's standard roles
    # (tenant_id NULL) but not change them.
    ("v53_roles_hold_permissions", """
        ALTER TABLE sys_roles ADD COLUMN IF NOT EXISTS grants jsonb NOT NULL DEFAULT '[]'::jsonb;
        ALTER TABLE users ADD COLUMN IF NOT EXISTS active_role_id uuid REFERENCES sys_roles(id) ON DELETE SET NULL;
        CREATE UNIQUE INDEX IF NOT EXISTS uq_sys_roles_platform_code ON sys_roles (code) WHERE tenant_id IS NULL;
        DROP POLICY IF EXISTS tenant_isolation ON sys_roles;
        DROP POLICY IF EXISTS tenant_read ON sys_roles;
        DROP POLICY IF EXISTS tenant_write ON sys_roles;
        CREATE POLICY tenant_read ON sys_roles FOR SELECT
            USING (tenant_id IS NULL OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
        CREATE POLICY tenant_write ON sys_roles FOR ALL
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
            WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    """),
    # Every user gets roles with exactly the access they had (Python: needs the permission catalogue).
    ("v54_users_get_roles", "python:app.platform.permissions.migrate:migrate_users"),
    # Production drift found by rehearsing on a production copy: columns the clinic audit
    # remediation added only through create_all (so every clinic screen using them failed in
    # production), and two codes still unique across all workspaces (a second pharmacy's demo
    # drugs, or closing a month another workspace had closed, failed with a 500).
    ("v55_production_drift", """
        ALTER TABLE clinic_appointments ADD COLUMN IF NOT EXISTS cancellation_reason VARCHAR(256);
        ALTER TABLE clinic_appointments ADD COLUMN IF NOT EXISTS created_by VARCHAR(128);
        ALTER TABLE clinic_appointments ADD COLUMN IF NOT EXISTS reschedule_count INTEGER DEFAULT 0 NOT NULL;
        ALTER TABLE clinic_appointments ADD COLUMN IF NOT EXISTS rescheduled_from VARCHAR(64);
        ALTER TABLE clinic_appointments ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;
        ALTER TABLE clinic_appointments ADD COLUMN IF NOT EXISTS updated_by VARCHAR(128);
        ALTER TABLE clinic_encounters ADD COLUMN IF NOT EXISTS created_by VARCHAR(128);
        ALTER TABLE clinic_encounters ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;
        ALTER TABLE clinic_encounters ADD COLUMN IF NOT EXISTS updated_by VARCHAR(128);
        ALTER TABLE clinic_inpatient_beds ADD COLUMN IF NOT EXISTS created_by VARCHAR(128);
        ALTER TABLE clinic_inpatient_beds ADD COLUMN IF NOT EXISTS current_patient_id VARCHAR(36);
        ALTER TABLE clinic_inpatient_beds ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;
        ALTER TABLE clinic_inpatient_beds ADD COLUMN IF NOT EXISTS updated_by VARCHAR(128);
        ALTER TABLE clinic_insurance_claims ADD COLUMN IF NOT EXISTS created_by VARCHAR(128);
        ALTER TABLE clinic_invoices ADD COLUMN IF NOT EXISTS created_by VARCHAR(128);
        ALTER TABLE clinic_invoices ADD COLUMN IF NOT EXISTS paid_by VARCHAR(128);
        ALTER TABLE clinic_lab_orders ADD COLUMN IF NOT EXISTS collected_at TIMESTAMP WITH TIME ZONE;
        ALTER TABLE clinic_lab_orders ADD COLUMN IF NOT EXISTS created_by VARCHAR(128);
        ALTER TABLE clinic_lab_orders ADD COLUMN IF NOT EXISTS is_critical BOOLEAN DEFAULT false NOT NULL;
        ALTER TABLE clinic_lab_orders ADD COLUMN IF NOT EXISTS numeric_value FLOAT;
        ALTER TABLE clinic_lab_orders ADD COLUMN IF NOT EXISTS signed_off_at TIMESTAMP WITH TIME ZONE;
        ALTER TABLE clinic_lab_orders ADD COLUMN IF NOT EXISTS signed_off_by VARCHAR(128);
        ALTER TABLE clinic_lab_orders ADD COLUMN IF NOT EXISTS test_fee FLOAT DEFAULT 150.0 NOT NULL;
        ALTER TABLE clinic_lab_orders ADD COLUMN IF NOT EXISTS unit VARCHAR(32) DEFAULT '' NOT NULL;
        ALTER TABLE clinic_lab_orders ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;
        ALTER TABLE clinic_lab_orders ADD COLUMN IF NOT EXISTS updated_by VARCHAR(128);
        ALTER TABLE clinic_patients ADD COLUMN IF NOT EXISTS created_by VARCHAR(128);
        ALTER TABLE clinic_patients ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;
        ALTER TABLE clinic_patients ADD COLUMN IF NOT EXISTS updated_by VARCHAR(128);
        ALTER TABLE clinic_prescriptions ADD COLUMN IF NOT EXISTS created_by VARCHAR(128);
        ALTER TABLE clinic_prescriptions ADD COLUMN IF NOT EXISTS dispensed_at TIMESTAMP WITH TIME ZONE;
        ALTER TABLE clinic_prescriptions ADD COLUMN IF NOT EXISTS dispensed_by VARCHAR(128);
        ALTER TABLE clinic_prescriptions ADD COLUMN IF NOT EXISTS quantity INTEGER DEFAULT 1 NOT NULL;
        ALTER TABLE clinic_prescriptions ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL;
        ALTER TABLE clinic_prescriptions ADD COLUMN IF NOT EXISTS updated_by VARCHAR(128);
        DO $$ BEGIN
        IF to_regclass('public.pharmacy_drugs') IS NOT NULL THEN
            DROP INDEX IF EXISTS ix_pharmacy_drugs_code;
            CREATE INDEX IF NOT EXISTS ix_pharmacy_drugs_code ON pharmacy_drugs (code);
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_pharmacy_drugs_tenant_code') THEN
                ALTER TABLE pharmacy_drugs ADD CONSTRAINT uq_pharmacy_drugs_tenant_code UNIQUE (tenant_id, code);
            END IF;
        END IF;
        IF to_regclass('public.accounting_periods') IS NOT NULL THEN
            DROP INDEX IF EXISTS ix_accounting_periods_month;
            CREATE INDEX IF NOT EXISTS ix_accounting_periods_month ON accounting_periods (month);
        END IF;
        END $$;
    """),
    # Real sign-out (#77): signed-out token ids are refused until they expire; a password change
    # or reset ends every session issued before it.
    ("v56_session_revocation", """
        CREATE TABLE IF NOT EXISTS revoked_tokens (
            jti varchar(64) PRIMARY KEY,
            expires_at timestamptz NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_revoked_tokens_expires_at ON revoked_tokens (expires_at);
        ALTER TABLE users ADD COLUMN IF NOT EXISTS tokens_valid_after timestamptz;
        ALTER TABLE owner_accounts ADD COLUMN IF NOT EXISTS tokens_valid_after timestamptz;
    """),
    # Paid periods end (#66): the end of the last paid period, from paid invoices.
    ("v57_tenants_paid_until", """
        ALTER TABLE tenants ADD COLUMN IF NOT EXISTS paid_until timestamptz;
        UPDATE tenants t SET paid_until = p.period_end
        FROM (SELECT tenant_id, max(period_end) AS period_end FROM tenant_billing_invoices
              WHERE status = 'paid' AND period_end IS NOT NULL GROUP BY tenant_id) p
        WHERE p.tenant_id = t.id AND t.plan <> 'trial' AND t.paid_until IS NULL;
    """),
    # Positions per activity (ADR-006 D4): standard positions have no workspace and belong to an
    # activity ('general' = every business); workspaces read them but only change their own.
    ("v58_standard_positions_readable", """
        ALTER TABLE org_positions ADD COLUMN IF NOT EXISTS activity varchar(48);
        -- The old catalogue (hospital titles shown to every workspace) is replaced by each
        -- activity's positions (app/activities/*/positions.json), synced by the app.
        DELETE FROM org_positions WHERE tenant_id IS NULL AND activity IS NULL;
        CREATE UNIQUE INDEX IF NOT EXISTS uq_org_positions_standard ON org_positions (activity, code) WHERE tenant_id IS NULL;
        DROP POLICY IF EXISTS tenant_isolation ON org_positions;
        DROP POLICY IF EXISTS tenant_read ON org_positions;
        DROP POLICY IF EXISTS tenant_write ON org_positions;
        CREATE POLICY tenant_read ON org_positions FOR SELECT
            USING (tenant_id IS NULL OR tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
        CREATE POLICY tenant_write ON org_positions FOR ALL
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
            WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    """),
    # Standard positions are unique per (activity, code): the same title (plant_manager) exists in
    # several activities. The old index made codes unique across all standard positions.
    ("v59_positions_unique_per_activity", """
        ALTER TABLE org_positions DROP CONSTRAINT IF EXISTS uq_position_code_tenant;
        DROP INDEX IF EXISTS uq_position_code_tenant;
        CREATE UNIQUE INDEX IF NOT EXISTS uq_org_positions_workspace ON org_positions (tenant_id, code) WHERE tenant_id IS NOT NULL;
    """),
    # Fields variants and workspaces add to shared records (ADR-006 phase 4): their values in an
    # `extra` JSON column; a workspace's own fields and its changes in workspace_fields.
    ("v60_record_fields", """
        ALTER TABLE products ADD COLUMN IF NOT EXISTS extra jsonb NOT NULL DEFAULT '{}'::jsonb;
        ALTER TABLE sales ADD COLUMN IF NOT EXISTS extra jsonb NOT NULL DEFAULT '{}'::jsonb;
        ALTER TABLE sale_items ADD COLUMN IF NOT EXISTS extra jsonb NOT NULL DEFAULT '{}'::jsonb;
        ALTER TABLE customers ADD COLUMN IF NOT EXISTS extra jsonb NOT NULL DEFAULT '{}'::jsonb;
        ALTER TABLE suppliers ADD COLUMN IF NOT EXISTS extra jsonb NOT NULL DEFAULT '{}'::jsonb;
        ALTER TABLE purchase_order_items ADD COLUMN IF NOT EXISTS extra jsonb NOT NULL DEFAULT '{}'::jsonb;
        CREATE TABLE IF NOT EXISTS workspace_fields (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
                DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
            record varchar(32) NOT NULL,
            key varchar(48) NOT NULL,
            definition jsonb NOT NULL DEFAULT '{}'::jsonb,
            position integer NOT NULL DEFAULT 0,
            hidden boolean NOT NULL DEFAULT false,
            created_at timestamptz DEFAULT now(),
            CONSTRAINT uq_workspace_fields_key UNIQUE (tenant_id, record, key)
        );
        CREATE INDEX IF NOT EXISTS ix_workspace_fields_tenant_id ON workspace_fields (tenant_id);
        ALTER TABLE workspace_fields ENABLE ROW LEVEL SECURITY;
        ALTER TABLE workspace_fields FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON workspace_fields;
        CREATE POLICY tenant_isolation ON workspace_fields
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
        CREATE INDEX IF NOT EXISTS ix_products_extra ON products USING gin (extra);
    """),
    # Batches and expiry (ADR-006 phase 4c): stock lots per product, branch and batch number, and
    # what each stock movement took from or put into each lot.
    ("v61_batches", """
        CREATE TABLE IF NOT EXISTS batches_lots (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
                DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
            product_id uuid NOT NULL REFERENCES products(id) ON DELETE CASCADE,
            warehouse_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE CASCADE,
            batch_number varchar(64) NOT NULL,
            expiry_date date,
            qty numeric(14, 3) NOT NULL DEFAULT 0,
            unit_cost numeric(14, 2),
            status varchar(16) NOT NULL DEFAULT 'active',
            received_at timestamptz DEFAULT now(),
            created_at timestamptz DEFAULT now(),
            CONSTRAINT uq_batches_lots_batch UNIQUE (tenant_id, product_id, warehouse_id, batch_number)
        );
        CREATE INDEX IF NOT EXISTS ix_batches_lots_fefo ON batches_lots (product_id, warehouse_id, expiry_date);
        CREATE INDEX IF NOT EXISTS ix_batches_lots_tenant_id ON batches_lots (tenant_id);
        CREATE TABLE IF NOT EXISTS batches_lot_movements (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
                DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
            lot_id uuid NOT NULL REFERENCES batches_lots(id) ON DELETE CASCADE,
            movement_id uuid NOT NULL REFERENCES stock_movements(id) ON DELETE CASCADE,
            qty numeric(14, 3) NOT NULL,
            created_at timestamptz DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS ix_batches_lot_movements_lot_id ON batches_lot_movements (lot_id);
        CREATE INDEX IF NOT EXISTS ix_batches_lot_movements_movement_id ON batches_lot_movements (movement_id);
        CREATE INDEX IF NOT EXISTS ix_batches_lot_movements_tenant_id ON batches_lot_movements (tenant_id);
        ALTER TABLE batches_lots ENABLE ROW LEVEL SECURITY;
        ALTER TABLE batches_lots FORCE ROW LEVEL SECURITY;
        ALTER TABLE batches_lot_movements ENABLE ROW LEVEL SECURITY;
        ALTER TABLE batches_lot_movements FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON batches_lots;
        CREATE POLICY tenant_isolation ON batches_lots
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
        DROP POLICY IF EXISTS tenant_isolation ON batches_lot_movements;
        CREATE POLICY tenant_isolation ON batches_lot_movements
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    """),
    # The POS pharmacy variant dispenses through sales (ADR-006 phase 4d): prescriptions and the
    # controlled-drug log point at the sale and the drug's product.
    ("v62_dispensing_through_sales", """
        ALTER TABLE pharmacy_prescriptions ADD COLUMN IF NOT EXISTS sale_id uuid REFERENCES sales(id) ON DELETE SET NULL;
        ALTER TABLE pharmacy_prescriptions ADD COLUMN IF NOT EXISTS patient_national_id varchar(32);
        CREATE INDEX IF NOT EXISTS ix_pharmacy_prescriptions_sale_id ON pharmacy_prescriptions (sale_id);
        ALTER TABLE pharmacy_controlled_logs ALTER COLUMN drug_id DROP NOT NULL;
        ALTER TABLE pharmacy_controlled_logs ADD COLUMN IF NOT EXISTS product_id uuid REFERENCES products(id) ON DELETE SET NULL;
        ALTER TABLE pharmacy_controlled_logs ADD COLUMN IF NOT EXISTS sale_id uuid REFERENCES sales(id) ON DELETE SET NULL;
        CREATE INDEX IF NOT EXISTS ix_pharmacy_controlled_logs_product_id ON pharmacy_controlled_logs (product_id);
        CREATE INDEX IF NOT EXISTS ix_pharmacy_controlled_logs_sale_id ON pharmacy_controlled_logs (sale_id);
    """),
    # The pharmacy's own drugs and batches join the ERP: products, stock and batches (ADR-006
    # phase 4e); see the module's migrate.py.
    ("v63_pharmacy_joins_the_erp", "python:app.activities.pharmacy.modules.pharmacy.migrate:migrate"),
    # Removing a module (ADR-006 D2): its data kept hidden 30 days, or deleted after an export.
    ("v64_module_retention", """
        CREATE TABLE IF NOT EXISTS module_retention (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
                DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
            module_id varchar(64) NOT NULL,
            mode varchar(16) NOT NULL,
            removed_at timestamptz DEFAULT now(),
            purge_after timestamptz,
            export bytea,
            removed_by uuid
        );
        CREATE INDEX IF NOT EXISTS ix_module_retention_module_id ON module_retention (module_id);
        CREATE INDEX IF NOT EXISTS ix_module_retention_tenant_id ON module_retention (tenant_id);
        ALTER TABLE module_retention ENABLE ROW LEVEL SECURITY;
        ALTER TABLE module_retention FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON module_retention;
        CREATE POLICY tenant_isolation ON module_retention
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    """),
    # Storage quota (ADR-006 D3): each workspace's last measurement, analysed by module.
    ("v65_storage_usage", """
        CREATE TABLE IF NOT EXISTS storage_usage (
            tenant_id uuid PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
            measured_at timestamptz DEFAULT now(),
            total_bytes bigint NOT NULL DEFAULT 0,
            by_module jsonb NOT NULL DEFAULT '{}'::jsonb
        );
        ALTER TABLE storage_usage ENABLE ROW LEVEL SECURITY;
        ALTER TABLE storage_usage FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON storage_usage;
        CREATE POLICY tenant_isolation ON storage_usage
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    """),
    # The screen builder's layouts (ADR-006 phase 5), per workspace: a role's home, menu and
    # dashboard (kind 'role', target = role id; standard roles are platform rows, shared by every
    # workspace) and a record's form (kind 'form', target = record).
    ("v66_workspace_layouts", """
        CREATE TABLE IF NOT EXISTS workspace_layouts (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
                DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
            kind varchar(16) NOT NULL,
            target varchar(64) NOT NULL,
            layout jsonb NOT NULL DEFAULT '{}'::jsonb,
            updated_by uuid,
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_workspace_layouts_target UNIQUE (tenant_id, kind, target)
        );
        CREATE INDEX IF NOT EXISTS ix_workspace_layouts_tenant_id ON workspace_layouts (tenant_id);
        ALTER TABLE workspace_layouts ENABLE ROW LEVEL SECURITY;
        ALTER TABLE workspace_layouts FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON workspace_layouts;
        CREATE POLICY tenant_isolation ON workspace_layouts
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    """),
    # Uploaded files (#114): where each is stored (Vercel Blob in the cloud, the disk on site), what
    # it belongs to and its size, so replaced files are deleted and the quota counts real bytes.
    ("v67_workspace_files", """
        CREATE TABLE IF NOT EXISTS workspace_files (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
                DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
            kind varchar(32) NOT NULL,
            owner_id varchar(64),
            url varchar(1024) NOT NULL,
            size bigint NOT NULL DEFAULT 0,
            content_type varchar(128),
            created_at timestamptz DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS ix_workspace_files_tenant_id ON workspace_files (tenant_id);
        CREATE INDEX IF NOT EXISTS ix_workspace_files_owner ON workspace_files (tenant_id, kind, owner_id);
        ALTER TABLE workspace_files ENABLE ROW LEVEL SECURITY;
        ALTER TABLE workspace_files FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON workspace_files;
        CREATE POLICY tenant_isolation ON workspace_files
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    """),
    # #92: a licence runs on one computer (a single-device install, or a LAN's server): the
    # first that checks in. Others using a copy are flagged and get no renewed key; the owner
    # can move the licence. Existing licences bind to their first-seen install.
    ("v68_licence_device", """
        ALTER TABLE licences ADD COLUMN IF NOT EXISTS bound_installation_id uuid;
        UPDATE licences l SET bound_installation_id = (
            SELECT i.id FROM installations i WHERE i.licence_id = l.id ORDER BY i.first_seen_at, i.id LIMIT 1
        ) WHERE l.bound_installation_id IS NULL;
    """),
    # ADR-007: community modules installed in a workspace, and their records.
    ("v69_community_modules", """
        CREATE TABLE IF NOT EXISTS community_modules (
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
                DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
            module_id varchar(80) NOT NULL,
            version varchar(32) NOT NULL,
            developer varchar(32) NOT NULL,
            manifest jsonb NOT NULL,
            entities jsonb NOT NULL DEFAULT '{}'::jsonb,
            scopes jsonb NOT NULL DEFAULT '[]'::jsonb,
            package_sha256 varchar(64),
            status varchar(16) NOT NULL DEFAULT 'active',
            installed_by uuid,
            installed_at timestamptz DEFAULT now(),
            updated_at timestamptz DEFAULT now(),
            PRIMARY KEY (tenant_id, module_id)
        );
        CREATE TABLE IF NOT EXISTS ext_records (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
                DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
            module_id varchar(80) NOT NULL,
            entity varchar(48) NOT NULL,
            data jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_by uuid,
            created_at timestamptz DEFAULT now(),
            updated_at timestamptz DEFAULT now(),
            deleted_at timestamptz
        );
        CREATE INDEX IF NOT EXISTS ix_ext_records_list ON ext_records (tenant_id, module_id, entity, created_at DESC);
        ALTER TABLE community_modules ENABLE ROW LEVEL SECURITY;
        ALTER TABLE community_modules FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON community_modules;
        CREATE POLICY tenant_isolation ON community_modules
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
        ALTER TABLE ext_records ENABLE ROW LEVEL SECURITY;
        ALTER TABLE ext_records FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON ext_records;
        CREATE POLICY tenant_isolation ON ext_records
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    """),
    # ADR-007 D4: the token a community module's server calls /ext/v1 with (stored hashed), and the
    # secret its webhooks are signed with.
    ("v70_community_tokens", """
        ALTER TABLE community_modules ADD COLUMN IF NOT EXISTS api_token_hash varchar(64);
        ALTER TABLE community_modules ADD COLUMN IF NOT EXISTS webhook_secret varchar(64);
        ALTER TABLE community_modules ADD COLUMN IF NOT EXISTS token_created_at timestamptz;
        -- Looked up across workspaces by the hash of a random 32-byte token (no collisions).
        CREATE INDEX IF NOT EXISTS ix_community_modules_token ON community_modules (api_token_hash)
            WHERE api_token_hash IS NOT NULL;
    """),
    # ADR-007 D4: webhooks to community modules' servers, kept until delivered or given up.
    ("v71_community_webhooks", """
        CREATE TABLE IF NOT EXISTS community_webhook_deliveries (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
                DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
            module_id varchar(80) NOT NULL,
            event varchar(48) NOT NULL,
            payload jsonb NOT NULL,
            status varchar(16) NOT NULL DEFAULT 'pending',
            attempts integer NOT NULL DEFAULT 0,
            next_attempt_at timestamptz DEFAULT now(),
            last_status_code integer,
            last_error text,
            created_at timestamptz DEFAULT now(),
            delivered_at timestamptz
        );
        CREATE INDEX IF NOT EXISTS ix_community_webhooks_due ON community_webhook_deliveries (next_attempt_at)
            WHERE status = 'pending';
        CREATE INDEX IF NOT EXISTS ix_community_webhooks_module ON community_webhook_deliveries (tenant_id, module_id, created_at DESC);
        ALTER TABLE community_webhook_deliveries ENABLE ROW LEVEL SECURITY;
        ALTER TABLE community_webhook_deliveries FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON community_webhook_deliveries;
        CREATE POLICY tenant_isolation ON community_webhook_deliveries
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    """),
    # ADR-007 D5: the developer portal. Developers (people, separate from owners), teams (a team's
    # handle is the <developer> part of its module ids), their signing keys and CLI tokens.
    ("v72_developer_portal", """
        CREATE TABLE IF NOT EXISTS developer_users (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            email varchar(254) NOT NULL UNIQUE,
            full_name varchar(128) NOT NULL,
            password_hash varchar(256) NOT NULL,
            is_active boolean NOT NULL DEFAULT true,
            tokens_valid_after timestamptz,
            last_login_at timestamptz,
            created_at timestamptz DEFAULT now()
        );
        CREATE TABLE IF NOT EXISTS developer_teams (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            handle varchar(32) NOT NULL UNIQUE,
            name varchar(128) NOT NULL,
            created_by uuid REFERENCES developer_users(id) ON DELETE SET NULL,
            created_at timestamptz DEFAULT now()
        );
        CREATE TABLE IF NOT EXISTS developer_team_members (
            team_id uuid NOT NULL REFERENCES developer_teams(id) ON DELETE CASCADE,
            user_id uuid NOT NULL REFERENCES developer_users(id) ON DELETE CASCADE,
            role varchar(16) NOT NULL DEFAULT 'member',
            created_at timestamptz DEFAULT now(),
            PRIMARY KEY (team_id, user_id)
        );
        CREATE TABLE IF NOT EXISTS developer_keys (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            team_id uuid NOT NULL REFERENCES developer_teams(id) ON DELETE CASCADE,
            key_id varchar(32) NOT NULL UNIQUE,
            name varchar(64) NOT NULL,
            public_key varchar(64) NOT NULL,
            certificate text NOT NULL,
            created_by uuid REFERENCES developer_users(id) ON DELETE SET NULL,
            created_at timestamptz DEFAULT now(),
            revoked_at timestamptz
        );
        CREATE TABLE IF NOT EXISTS developer_cli_tokens (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id uuid NOT NULL REFERENCES developer_users(id) ON DELETE CASCADE,
            name varchar(64) NOT NULL,
            token_hash varchar(64) NOT NULL UNIQUE,
            created_at timestamptz DEFAULT now(),
            last_used_at timestamptz,
            revoked_at timestamptz
        );
    """),
    # ADR-010 D3: theme packages installed in a workspace (Mizan's and activities' themes are files).
    ("v73_workspace_themes", """
        CREATE TABLE IF NOT EXISTS workspace_themes (
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
                DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
            theme_id varchar(80) NOT NULL,
            version varchar(32) NOT NULL,
            developer varchar(32) NOT NULL,
            theme jsonb NOT NULL,
            assets jsonb NOT NULL DEFAULT '{}'::jsonb,
            package_sha256 varchar(64),
            installed_by uuid,
            installed_at timestamptz DEFAULT now(),
            PRIMARY KEY (tenant_id, theme_id)
        );
        ALTER TABLE workspace_themes ENABLE ROW LEVEL SECURITY;
        ALTER TABLE workspace_themes FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON workspace_themes;
        CREATE POLICY tenant_isolation ON workspace_themes
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    """),
    # #107 (ADR-006 phase 9): an owner asks to change a workspace's activity; the Mizan team
    # approves or rejects it in the admin panel. Read across workspaces (owner and admin APIs, with
    # app.bypass), so written outside a bound workspace; RLS like every table with tenant_id.
    ("v74_activity_changes", """
        CREATE TABLE IF NOT EXISTS activity_changes (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            from_activity varchar(32) NOT NULL,
            to_activity varchar(64) NOT NULL,
            data_mode varchar(8) NOT NULL DEFAULT 'keep',
            status varchar(16) NOT NULL DEFAULT 'requested',
            note text,
            requested_by uuid REFERENCES owner_accounts(id) ON DELETE SET NULL,
            decided_by uuid,
            decision_note text,
            result jsonb,
            created_at timestamptz NOT NULL DEFAULT now(),
            decided_at timestamptz
        );
        CREATE INDEX IF NOT EXISTS ix_activity_changes_tenant ON activity_changes (tenant_id, created_at DESC);
        CREATE INDEX IF NOT EXISTS ix_activity_changes_status ON activity_changes (status);
        CREATE UNIQUE INDEX IF NOT EXISTS ux_activity_changes_one_open ON activity_changes (tenant_id) WHERE status = 'requested';
        ALTER TABLE activity_changes ENABLE ROW LEVEL SECURITY;
        ALTER TABLE activity_changes FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON activity_changes;
        CREATE POLICY tenant_isolation ON activity_changes
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    """),
    # The marketplace (ADR-007 milestone 2, #105): developers submit signed packages, the Mizan
    # team reviews and countersigns them, workspaces install listed ones. Platform tables.
    ("v75_marketplace", """
        CREATE TABLE IF NOT EXISTS marketplace_versions (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            item_id varchar(80) NOT NULL,
            version varchar(32) NOT NULL,
            kind varchar(16) NOT NULL,
            team_id uuid NOT NULL REFERENCES developer_teams(id) ON DELETE CASCADE,
            package bytea NOT NULL,
            sha256 varchar(64) NOT NULL,
            size integer NOT NULL,
            manifest jsonb NOT NULL,
            status varchar(16) NOT NULL DEFAULT 'in_review',
            submitted_by uuid REFERENCES developer_users(id) ON DELETE SET NULL,
            submitted_at timestamptz NOT NULL DEFAULT now(),
            reviewed_by uuid,
            reviewed_at timestamptz,
            review_note text,
            countersignature text,
            UNIQUE (item_id, version)
        );
        CREATE INDEX IF NOT EXISTS ix_marketplace_versions_status ON marketplace_versions (status, submitted_at);
        CREATE TABLE IF NOT EXISTS marketplace_items (
            id varchar(80) PRIMARY KEY,
            kind varchar(16) NOT NULL,
            team_id uuid NOT NULL REFERENCES developer_teams(id) ON DELETE CASCADE,
            name text NOT NULL,
            name_en text,
            description text,
            current_version varchar(32) NOT NULL,
            status varchar(16) NOT NULL DEFAULT 'listed',
            status_note text,
            installs integer NOT NULL DEFAULT 0,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        );
    """),
    # Developers' activities run in workspaces (ADR-012): activity ids are '<team>.<activity>'.
    ("v76_package_activity_ids", """
        ALTER TABLE tenants ALTER COLUMN sector TYPE varchar(80);
        ALTER TABLE tenants ALTER COLUMN business_type TYPE varchar(80);
        ALTER TABLE activity_changes ALTER COLUMN from_activity TYPE varchar(80);
        ALTER TABLE activity_changes ALTER COLUMN to_activity TYPE varchar(80);
        ALTER TABLE org_positions ALTER COLUMN activity TYPE varchar(80);
        ALTER TABLE org_positions ALTER COLUMN category TYPE varchar(80);
    """),
    # Owners' email (#71, #72): a verified address, one-time codes (verify the address, reset the
    # password) and a log of the emails Mizan sent, so reminders and receipts go out once.
    ("v77_owner_email", """
        ALTER TABLE owner_accounts ADD COLUMN IF NOT EXISTS email_verified_at timestamptz;
        CREATE TABLE IF NOT EXISTS owner_codes (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            owner_id uuid NOT NULL REFERENCES owner_accounts(id) ON DELETE CASCADE,
            purpose varchar(24) NOT NULL,
            email varchar(254) NOT NULL,
            code_hash varchar(64) NOT NULL,
            attempts integer NOT NULL DEFAULT 0,
            expires_at timestamptz NOT NULL,
            used_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS ix_owner_codes_owner ON owner_codes (owner_id, purpose, created_at);
        CREATE TABLE IF NOT EXISTS owner_email_log (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            owner_id uuid REFERENCES owner_accounts(id) ON DELETE CASCADE,
            kind varchar(32) NOT NULL,
            ref varchar(160) NOT NULL,
            email varchar(254) NOT NULL,
            ok boolean NOT NULL DEFAULT true,
            sent_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (kind, ref)
        );
    """),
    # A table made from the model before v77 ran (tests, fresh databases) lacked the unique key
    # owner_mail.send_once needs.
    ("v78_owner_email_log_unique", """
        CREATE UNIQUE INDEX IF NOT EXISTS owner_email_log_kind_ref_key ON owner_email_log (kind, ref);
    """),
    # Patient-level clinical access (#113): the clinicians on a patient's care team read the record,
    # others only through a logged, reviewed break-glass grant; every clinical read is logged.
    ("v79_clinic_patient_access", """
        ALTER TABLE clinic_appointments ADD COLUMN IF NOT EXISTS doctor_user_id uuid REFERENCES users(id) ON DELETE SET NULL;
        ALTER TABLE clinic_encounters ADD COLUMN IF NOT EXISTS doctor_user_id uuid REFERENCES users(id) ON DELETE SET NULL;
        ALTER TABLE clinic_prescriptions ADD COLUMN IF NOT EXISTS doctor_user_id uuid REFERENCES users(id) ON DELETE SET NULL;
        ALTER TABLE clinic_lab_orders ADD COLUMN IF NOT EXISTS doctor_user_id uuid REFERENCES users(id) ON DELETE SET NULL;
        CREATE INDEX IF NOT EXISTS ix_clinic_appointments_doctor_user_id ON clinic_appointments (doctor_user_id);
        CREATE INDEX IF NOT EXISTS ix_clinic_encounters_doctor_user_id ON clinic_encounters (doctor_user_id);
        CREATE INDEX IF NOT EXISTS ix_clinic_prescriptions_doctor_user_id ON clinic_prescriptions (doctor_user_id);
        CREATE INDEX IF NOT EXISTS ix_clinic_lab_orders_doctor_user_id ON clinic_lab_orders (doctor_user_id);
        CREATE TABLE IF NOT EXISTS clinic_care_team (
            id varchar(36) PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            patient_id varchar(36) NOT NULL REFERENCES clinic_patients(id) ON DELETE CASCADE,
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            role varchar(16) NOT NULL DEFAULT 'attending',
            added_by uuid,
            created_at timestamptz NOT NULL DEFAULT now(),
            ended_at timestamptz
        );
        CREATE INDEX IF NOT EXISTS ix_clinic_care_team_tenant_id ON clinic_care_team (tenant_id);
        CREATE INDEX IF NOT EXISTS ix_clinic_care_team_patient_id ON clinic_care_team (patient_id);
        CREATE INDEX IF NOT EXISTS ix_clinic_care_team_user_id ON clinic_care_team (user_id);
        CREATE UNIQUE INDEX IF NOT EXISTS ux_clinic_care_team_active ON clinic_care_team (tenant_id, patient_id, user_id) WHERE ended_at IS NULL;
        CREATE TABLE IF NOT EXISTS clinic_access_grants (
            id varchar(36) PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            patient_id varchar(36) NOT NULL REFERENCES clinic_patients(id) ON DELETE CASCADE,
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            reason text NOT NULL,
            starts_at timestamptz NOT NULL DEFAULT now(),
            expires_at timestamptz NOT NULL,
            revoked_at timestamptz,
            reviewed_by uuid,
            reviewed_at timestamptz,
            review_note text
        );
        CREATE INDEX IF NOT EXISTS ix_clinic_access_grants_tenant_id ON clinic_access_grants (tenant_id);
        CREATE INDEX IF NOT EXISTS ix_clinic_access_grants_patient_id ON clinic_access_grants (patient_id);
        CREATE INDEX IF NOT EXISTS ix_clinic_access_grants_user_id ON clinic_access_grants (user_id);
        CREATE TABLE IF NOT EXISTS clinic_access_log (
            id varchar(36) PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            user_id uuid,
            user_name varchar(128) NOT NULL DEFAULT '',
            patient_id varchar(36),
            resource varchar(16) NOT NULL,
            how varchar(16) NOT NULL,
            rows integer NOT NULL DEFAULT 0,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS ix_clinic_access_log_tenant_id ON clinic_access_log (tenant_id);
        CREATE INDEX IF NOT EXISTS ix_clinic_access_log_user_id ON clinic_access_log (user_id);
        CREATE INDEX IF NOT EXISTS ix_clinic_access_log_patient_id ON clinic_access_log (patient_id);
        CREATE INDEX IF NOT EXISTS ix_clinic_access_log_created_at ON clinic_access_log (created_at);
        ALTER TABLE clinic_care_team ENABLE ROW LEVEL SECURITY;
        ALTER TABLE clinic_care_team FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON clinic_care_team;
        CREATE POLICY tenant_isolation ON clinic_care_team
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
        ALTER TABLE clinic_access_grants ENABLE ROW LEVEL SECURITY;
        ALTER TABLE clinic_access_grants FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON clinic_access_grants;
        CREATE POLICY tenant_isolation ON clinic_access_grants
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
        ALTER TABLE clinic_access_log ENABLE ROW LEVEL SECURITY;
        ALTER TABLE clinic_access_log FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON clinic_access_log;
        CREATE POLICY tenant_isolation ON clinic_access_log
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    """),
    # Existing clinics keep access to their patients: records whose doctor_name is exactly an active
    # user's name in the workspace are linked to that user, who joins the patient's care team.
    ("v79b_clinic_care_team_backfill", "python:app.activities.healthcare.modules.healthcare_clinic.migrate:backfill_care_team"),
    # ADR-014 D4/D5 (sales, POS, inventory): returns are their own documents linked to the sale,
    # drawer rows are cancelled instead of deleted, and products keep a weighted average cost.
    # Existing partial returns (RET-…, linked only by "مرتجع جزئي من INV-…" in their notes) are
    # linked to their sale and get their real totals from their lines. Old full returns (the
    # original sale marked 'returned') are left as they are: history is not rewritten.
    ("v80_sales_returns_drawer_cancel_avg_cost", """
        ALTER TABLE sales ADD COLUMN IF NOT EXISTS return_of uuid REFERENCES sales(id);
        CREATE INDEX IF NOT EXISTS ix_sales_return_of ON sales (return_of) WHERE return_of IS NOT NULL;
        ALTER TABLE drawer_transactions ADD COLUMN IF NOT EXISTS cancelled_at timestamptz;
        ALTER TABLE drawer_transactions ADD COLUMN IF NOT EXISTS cancelled_by uuid REFERENCES users(id) ON DELETE SET NULL;
        ALTER TABLE drawer_transactions ADD COLUMN IF NOT EXISTS customer_payment_id uuid REFERENCES customer_payments(id) ON DELETE SET NULL;
        ALTER TABLE sale_payments ADD COLUMN IF NOT EXISTS safe_id uuid REFERENCES safes(id) ON DELETE SET NULL;
        ALTER TABLE products ADD COLUMN IF NOT EXISTS avg_cost numeric(14,4) NOT NULL DEFAULT 0;
        UPDATE products SET avg_cost = COALESCE(cost_price, 0) WHERE avg_cost = 0 AND COALESCE(cost_price, 0) <> 0;
        UPDATE sales r SET return_of = o.id
        FROM sales o
        WHERE r.return_of IS NULL AND r.status = 'returned' AND r.invoice_number LIKE 'RET-%'
          AND r.notes LIKE 'مرتجع جزئي من %' AND o.tenant_id = r.tenant_id AND o.id <> r.id
          AND o.invoice_number = btrim(substring(r.notes FROM 15));
        UPDATE sales r SET total = t.gross, net_total = t.gross - t.line_discounts, paid_amount = t.gross - t.line_discounts
        FROM (SELECT sale_id, SUM(qty * unit_price) AS gross, SUM(COALESCE(discount, 0)) AS line_discounts
              FROM sale_items GROUP BY sale_id) t
        WHERE t.sale_id = r.id AND r.return_of IS NOT NULL AND COALESCE(r.total, 0) = 0;
    """),
    # ADR-014 D4: every payment says where the money went, and money documents are cancelled or
    # deactivated instead of deleted.
    ("v81_money_flows_finance", """
        ALTER TABLE safes DROP CONSTRAINT IF EXISTS safes_safe_type_check;
        ALTER TABLE safes ADD CONSTRAINT safes_safe_type_check CHECK (safe_type IN ('permanent', 'temporary', 'bank'));
        ALTER TABLE safe_transactions ADD COLUMN IF NOT EXISTS ref_type text;
        ALTER TABLE safe_transactions ADD COLUMN IF NOT EXISTS ref_id uuid;
        CREATE INDEX IF NOT EXISTS idx_safe_transactions_ref ON safe_transactions (ref_type, ref_id);

        ALTER TABLE expenses ADD COLUMN IF NOT EXISTS cancelled_at timestamptz;
        ALTER TABLE expenses ADD COLUMN IF NOT EXISTS cancelled_by uuid REFERENCES users(id);
        ALTER TABLE expenses ADD COLUMN IF NOT EXISTS cancel_reason text;

        ALTER TABLE customers ADD COLUMN IF NOT EXISTS is_active boolean NOT NULL DEFAULT true;
        ALTER TABLE customer_payments ADD COLUMN IF NOT EXISTS method text;
        ALTER TABLE customer_payments ADD COLUMN IF NOT EXISTS safe_id uuid REFERENCES safes(id);
        ALTER TABLE customer_payments ADD COLUMN IF NOT EXISTS wallet_id uuid REFERENCES payment_wallets(id);
        ALTER TABLE customer_payments ADD COLUMN IF NOT EXISTS shift_id uuid REFERENCES shifts(id);
        ALTER TABLE customer_payments DROP CONSTRAINT IF EXISTS customer_payments_customer_id_fkey;
        ALTER TABLE customer_payments ADD CONSTRAINT customer_payments_customer_id_fkey FOREIGN KEY (customer_id) REFERENCES customers(id);
        CREATE TABLE IF NOT EXISTS customer_adjustments (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid
                REFERENCES tenants(id) ON DELETE CASCADE,
            customer_id uuid NOT NULL REFERENCES customers(id),
            kind text NOT NULL DEFAULT 'adjustment' CHECK (kind IN ('opening', 'adjustment')),
            amount numeric(14,2) NOT NULL,
            balance_before numeric(14,2) NOT NULL,
            balance_after numeric(14,2) NOT NULL,
            note text,
            created_by uuid REFERENCES users(id),
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS ix_customer_adjustments_tenant_id ON customer_adjustments (tenant_id);
        CREATE INDEX IF NOT EXISTS ix_customer_adjustments_customer_id ON customer_adjustments (customer_id);
        ALTER TABLE customer_adjustments ENABLE ROW LEVEL SECURITY;
        ALTER TABLE customer_adjustments FORCE ROW LEVEL SECURITY;
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = 'customer_adjustments' AND policyname = 'tenant_isolation') THEN
            CREATE POLICY tenant_isolation ON customer_adjustments
              USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
              WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
          END IF;
        END $$;

        ALTER TABLE supplier_transactions DROP COLUMN IF EXISTS tx_type;
        ALTER TABLE supplier_transactions ADD COLUMN IF NOT EXISTS method text;
        ALTER TABLE supplier_transactions ADD COLUMN IF NOT EXISTS safe_id uuid REFERENCES safes(id);
        ALTER TABLE supplier_transactions ADD COLUMN IF NOT EXISTS wallet_id uuid REFERENCES payment_wallets(id);
        ALTER TABLE supplier_transactions ADD COLUMN IF NOT EXISTS purchase_id uuid REFERENCES purchase_orders(id);
        ALTER TABLE supplier_transactions ADD COLUMN IF NOT EXISTS created_by uuid REFERENCES users(id);
        ALTER TABLE supplier_transactions DROP CONSTRAINT IF EXISTS supplier_transactions_supplier_id_fkey;
        ALTER TABLE supplier_transactions ADD CONSTRAINT supplier_transactions_supplier_id_fkey FOREIGN KEY (supplier_id) REFERENCES suppliers(id);
        ALTER TABLE purchase_orders ADD COLUMN IF NOT EXISTS safe_id uuid REFERENCES safes(id);
        ALTER TABLE purchase_orders ADD COLUMN IF NOT EXISTS wallet_id uuid REFERENCES payment_wallets(id);

        ALTER TABLE hr_advances ADD COLUMN IF NOT EXISTS safe_id uuid REFERENCES safes(id);
        ALTER TABLE hr_advances ADD COLUMN IF NOT EXISTS wallet_id uuid REFERENCES payment_wallets(id);
        ALTER TABLE hr_payroll_periods ADD COLUMN IF NOT EXISTS safe_id uuid REFERENCES safes(id);
        ALTER TABLE hr_payroll_periods ADD COLUMN IF NOT EXISTS wallet_id uuid REFERENCES payment_wallets(id);
        ALTER TABLE hr_payroll_periods ADD COLUMN IF NOT EXISTS expense_id uuid REFERENCES expenses(id);
        ALTER TABLE hr_payroll_periods ADD COLUMN IF NOT EXISTS paid_amount numeric(14,2);
    """),
    # ADR-014 D4 (clinic): a clinic invoice is one sale, made at its first payment; payments are
    # payment lines on it. Before, every payment made a new sale with the same invoice number.
    ("v82_clinic_invoice_sale", """
        ALTER TABLE clinic_invoices ADD COLUMN IF NOT EXISTS sale_id uuid REFERENCES sales(id) ON DELETE SET NULL;
        UPDATE clinic_invoices ci SET sale_id = s.id
        FROM (SELECT DISTINCT ON (tenant_id, invoice_number) id, tenant_id, invoice_number
              FROM sales ORDER BY tenant_id, invoice_number, created_at) s
        WHERE ci.sale_id IS NULL AND s.tenant_id = ci.tenant_id AND s.invoice_number = ci.invoice_ref;
    """),
    # #131: the clinical roles hold their own clinic permissions, not the umbrella "clinic". The
    # standard roles (tenant_id NULL) are re-synced from roles.py by ensure_standard_roles; this
    # strips "clinic" from the personal copies v54 made of them ("doctor-1a2b3c4d"), keeping
    # clinic:view. Workspaces' own roles ("ws-…") are left as their admins set them. Invoice lines
    # stop naming the medication or test (billing staff see invoices, not clinical data).
    ("v84_clinic_role_separation", """
        UPDATE sys_roles r SET grants = (
            SELECT COALESCE(jsonb_agg(DISTINCT g ORDER BY g), '[]'::jsonb)
            FROM jsonb_array_elements_text(r.grants || '["clinic:view"]'::jsonb) AS e(g)
            WHERE g <> 'clinic'
        ), updated_at = now()
        WHERE r.tenant_id IS NOT NULL
          AND r.code ~ '^(doctor|nurse|receptionist|lab_tech|pharmacist)-[0-9a-f]{8}$'
          AND r.grants ? 'clinic';
        UPDATE clinic_invoices ci SET charges = (
            SELECT jsonb_agg(CASE
                WHEN c->>'description' LIKE 'صرف دواء:%' THEN jsonb_set(c, '{description}', to_jsonb('صرف أدوية'::text))
                WHEN c->>'description' LIKE 'رسوم فحص مخبري:%'
                    THEN jsonb_set(c, '{description}', to_jsonb(('رسوم فحص مخبري — طلب ' || COALESCE(ci.encounter_ref, ''))::text))
                ELSE c END ORDER BY n)
            FROM jsonb_array_elements(ci.charges) WITH ORDINALITY AS x(c, n)
        )
        WHERE jsonb_typeof(ci.charges) = 'array'
          AND (ci.charges::text LIKE '%صرف دواء:%' OR ci.charges::text LIKE '%رسوم فحص مخبري:%');
    """),
    # #36: department master, examination rooms and doctors' weekly rosters; appointments name their
    # department and room. The department name stays in clinic_appointments.department for older
    # records and lists.
    ("v85_clinic_departments_rosters", """
        CREATE TABLE IF NOT EXISTS clinic_departments (
            id varchar(36) PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            code varchar(16) NOT NULL,
            name varchar(64) NOT NULL,
            specialty_code varchar(32) NOT NULL DEFAULT '',
            active boolean NOT NULL DEFAULT true,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS ix_clinic_departments_tenant_id ON clinic_departments (tenant_id);
        CREATE UNIQUE INDEX IF NOT EXISTS ux_clinic_departments_code ON clinic_departments (tenant_id, code);
        CREATE TABLE IF NOT EXISTS clinic_rooms (
            id varchar(36) PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            name varchar(64) NOT NULL,
            department_id varchar(36) REFERENCES clinic_departments(id) ON DELETE SET NULL,
            active boolean NOT NULL DEFAULT true,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS ix_clinic_rooms_tenant_id ON clinic_rooms (tenant_id);
        CREATE INDEX IF NOT EXISTS ix_clinic_rooms_department_id ON clinic_rooms (department_id);
        CREATE TABLE IF NOT EXISTS clinic_doctor_schedules (
            id varchar(36) PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            doctor_user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            department_id varchar(36) NOT NULL REFERENCES clinic_departments(id) ON DELETE CASCADE,
            room_id varchar(36) REFERENCES clinic_rooms(id) ON DELETE SET NULL,
            weekday integer NOT NULL CHECK (weekday BETWEEN 0 AND 6),
            start_time varchar(5) NOT NULL,
            end_time varchar(5) NOT NULL,
            slot_minutes integer NOT NULL DEFAULT 15,
            active boolean NOT NULL DEFAULT true,
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS ix_clinic_doctor_schedules_tenant_id ON clinic_doctor_schedules (tenant_id);
        CREATE INDEX IF NOT EXISTS ix_clinic_doctor_schedules_doctor_user_id ON clinic_doctor_schedules (doctor_user_id);
        CREATE INDEX IF NOT EXISTS ix_clinic_doctor_schedules_department_id ON clinic_doctor_schedules (department_id);
        CREATE INDEX IF NOT EXISTS ix_clinic_doctor_schedules_room_id ON clinic_doctor_schedules (room_id);
        ALTER TABLE clinic_appointments ADD COLUMN IF NOT EXISTS department_id varchar(36) REFERENCES clinic_departments(id) ON DELETE SET NULL;
        ALTER TABLE clinic_appointments ADD COLUMN IF NOT EXISTS room_id varchar(36) REFERENCES clinic_rooms(id) ON DELETE SET NULL;
        CREATE INDEX IF NOT EXISTS ix_clinic_appointments_department_id ON clinic_appointments (department_id);
        CREATE INDEX IF NOT EXISTS ix_clinic_appointments_room_id ON clinic_appointments (room_id);
        ALTER TABLE clinic_departments ENABLE ROW LEVEL SECURITY;
        ALTER TABLE clinic_departments FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON clinic_departments;
        CREATE POLICY tenant_isolation ON clinic_departments
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
        ALTER TABLE clinic_rooms ENABLE ROW LEVEL SECURITY;
        ALTER TABLE clinic_rooms FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON clinic_rooms;
        CREATE POLICY tenant_isolation ON clinic_rooms
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
        ALTER TABLE clinic_doctor_schedules ENABLE ROW LEVEL SECURITY;
        ALTER TABLE clinic_doctor_schedules FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON clinic_doctor_schedules;
        CREATE POLICY tenant_isolation ON clinic_doctor_schedules
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    """),
    # #45: referrals between departments and doctors; accepting one puts the receiving doctor on
    # the patient's care team.
    ("v86_clinic_referrals", """
        CREATE TABLE IF NOT EXISTS clinic_referrals (
            id varchar(36) PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            referral_ref varchar(32) NOT NULL,
            patient_id varchar(36) NOT NULL REFERENCES clinic_patients(id) ON DELETE CASCADE,
            from_doctor_user_id uuid REFERENCES users(id) ON DELETE SET NULL,
            from_doctor_name varchar(128) NOT NULL DEFAULT '',
            to_department_id varchar(36) NOT NULL REFERENCES clinic_departments(id) ON DELETE RESTRICT,
            to_doctor_user_id uuid REFERENCES users(id) ON DELETE SET NULL,
            priority varchar(16) NOT NULL DEFAULT 'routine' CHECK (priority IN ('routine', 'urgent', 'emergency')),
            reason text NOT NULL,
            triage_notes text NOT NULL DEFAULT '',
            status varchar(16) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'declined', 'completed')),
            encounter_id varchar(36) REFERENCES clinic_encounters(id) ON DELETE SET NULL,
            responded_by uuid,
            responded_at timestamptz,
            response_note text NOT NULL DEFAULT '',
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS ix_clinic_referrals_tenant_id ON clinic_referrals (tenant_id);
        CREATE INDEX IF NOT EXISTS ix_clinic_referrals_referral_ref ON clinic_referrals (referral_ref);
        CREATE INDEX IF NOT EXISTS ix_clinic_referrals_patient_id ON clinic_referrals (patient_id);
        CREATE INDEX IF NOT EXISTS ix_clinic_referrals_from_doctor_user_id ON clinic_referrals (from_doctor_user_id);
        CREATE INDEX IF NOT EXISTS ix_clinic_referrals_to_department_id ON clinic_referrals (to_department_id);
        CREATE INDEX IF NOT EXISTS ix_clinic_referrals_to_doctor_user_id ON clinic_referrals (to_doctor_user_id);
        CREATE INDEX IF NOT EXISTS ix_clinic_referrals_status ON clinic_referrals (status);
        CREATE INDEX IF NOT EXISTS ix_clinic_referrals_created_at ON clinic_referrals (created_at);
        ALTER TABLE clinic_referrals ENABLE ROW LEVEL SECURITY;
        ALTER TABLE clinic_referrals FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON clinic_referrals;
        CREATE POLICY tenant_isolation ON clinic_referrals
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    """),
    # #42: encounters record blood glucose (mg/dL) next to the other vitals, for the trend charts.
    ("v87_clinic_encounter_glucose", """
        ALTER TABLE clinic_encounters ADD COLUMN IF NOT EXISTS blood_glucose double precision;
    """),
    # #43: signed consent forms; the signature PNG is in the private file store, not in the row.
    ("v88_clinic_consent_forms", """
        CREATE TABLE IF NOT EXISTS clinic_consent_forms (
            id varchar(36) PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            consent_ref varchar(32) NOT NULL,
            patient_id varchar(36) NOT NULL REFERENCES clinic_patients(id) ON DELETE CASCADE,
            encounter_id varchar(36) REFERENCES clinic_encounters(id) ON DELETE SET NULL,
            kind varchar(16) NOT NULL DEFAULT 'procedure' CHECK (kind IN ('procedure', 'surgery', 'data_sharing', 'other')),
            title varchar(200) NOT NULL,
            body text NOT NULL,
            signer_name varchar(128) NOT NULL,
            signer_relation varchar(16) NOT NULL DEFAULT 'self',
            signature_path varchar(1024) NOT NULL,
            signed_at timestamptz NOT NULL DEFAULT now(),
            witness_user_id uuid REFERENCES users(id) ON DELETE SET NULL,
            witness_name varchar(128) NOT NULL DEFAULT '',
            revoked_at timestamptz,
            revoked_by uuid,
            revoke_reason text NOT NULL DEFAULT '',
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS ix_clinic_consent_forms_tenant_id ON clinic_consent_forms (tenant_id);
        CREATE INDEX IF NOT EXISTS ix_clinic_consent_forms_consent_ref ON clinic_consent_forms (consent_ref);
        CREATE INDEX IF NOT EXISTS ix_clinic_consent_forms_patient_id ON clinic_consent_forms (patient_id);
        ALTER TABLE clinic_consent_forms ENABLE ROW LEVEL SECURITY;
        ALTER TABLE clinic_consent_forms FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON clinic_consent_forms;
        CREATE POLICY tenant_isolation ON clinic_consent_forms
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    """),
    # #44: medical images in the private file store, served only through short-lived signed links.
    ("v89_clinic_images", """
        CREATE TABLE IF NOT EXISTS clinic_images (
            id varchar(36) PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
            patient_id varchar(36) NOT NULL REFERENCES clinic_patients(id) ON DELETE CASCADE,
            encounter_id varchar(36) REFERENCES clinic_encounters(id) ON DELETE SET NULL,
            modality varchar(8) NOT NULL DEFAULT 'other' CHECK (modality IN ('XR', 'US', 'CT', 'MRI', 'other')),
            file_path varchar(1024) NOT NULL,
            content_type varchar(64) NOT NULL,
            size integer NOT NULL,
            original_name varchar(255) NOT NULL DEFAULT '',
            notes text NOT NULL DEFAULT '',
            uploaded_by uuid REFERENCES users(id) ON DELETE SET NULL,
            uploaded_by_name varchar(128) NOT NULL DEFAULT '',
            created_at timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS ix_clinic_images_tenant_id ON clinic_images (tenant_id);
        CREATE INDEX IF NOT EXISTS ix_clinic_images_patient_id ON clinic_images (patient_id);
        CREATE INDEX IF NOT EXISTS ix_clinic_images_encounter_id ON clinic_images (encounter_id);
        CREATE INDEX IF NOT EXISTS ix_clinic_images_created_at ON clinic_images (created_at);
        ALTER TABLE clinic_images ENABLE ROW LEVEL SECURITY;
        ALTER TABLE clinic_images FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON clinic_images;
        CREATE POLICY tenant_isolation ON clinic_images
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    """),
    # ADR-014 D1/D2/D7 (step 2): the ledger. The chart of accounts, journal entries and their
    # lines, the ledger account of each safe, wallet and branch drawer, and each financial
    # category's account. An entry is never updated, and must balance when its transaction
    # commits (a deferred constraint trigger). Reopening a closed month keeps its reason.
    ("v90_accounting_ledger", """
        CREATE TABLE IF NOT EXISTS acc_accounts (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid
                REFERENCES tenants(id) ON DELETE CASCADE,
            code varchar(32) NOT NULL,
            name text NOT NULL,
            name_en text,
            type varchar(16) NOT NULL CHECK (type IN ('asset', 'liability', 'equity', 'income', 'expense')),
            parent_id uuid REFERENCES acc_accounts(id),
            is_group boolean NOT NULL DEFAULT false,
            role varchar(48),
            active boolean NOT NULL DEFAULT true,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_acc_accounts_code UNIQUE (tenant_id, code)
        );
        CREATE INDEX IF NOT EXISTS ix_acc_accounts_tenant_id ON acc_accounts (tenant_id);
        CREATE INDEX IF NOT EXISTS ix_acc_accounts_parent_id ON acc_accounts (parent_id);
        CREATE UNIQUE INDEX IF NOT EXISTS ux_acc_accounts_role ON acc_accounts (tenant_id, role) WHERE role IS NOT NULL;

        CREATE TABLE IF NOT EXISTS acc_entries (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid
                REFERENCES tenants(id) ON DELETE CASCADE,
            number varchar(32) NOT NULL,
            date date NOT NULL,
            source_type varchar(48) NOT NULL,
            source_id uuid NOT NULL,
            event varchar(48) NOT NULL,
            memo text,
            warehouse_id uuid,
            created_by uuid,
            reverses_id uuid REFERENCES acc_entries(id),
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_acc_entries_source UNIQUE (tenant_id, source_type, source_id, event),
            CONSTRAINT uq_acc_entries_number UNIQUE (tenant_id, number)
        );
        CREATE INDEX IF NOT EXISTS ix_acc_entries_tenant_id ON acc_entries (tenant_id);
        CREATE INDEX IF NOT EXISTS ix_acc_entries_date ON acc_entries (tenant_id, date);
        CREATE INDEX IF NOT EXISTS ix_acc_entries_reverses_id ON acc_entries (reverses_id) WHERE reverses_id IS NOT NULL;

        CREATE TABLE IF NOT EXISTS acc_lines (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid
                REFERENCES tenants(id) ON DELETE CASCADE,
            entry_id uuid NOT NULL REFERENCES acc_entries(id) ON DELETE CASCADE,
            account_id uuid NOT NULL REFERENCES acc_accounts(id),
            debit numeric(14,2) NOT NULL DEFAULT 0 CHECK (debit >= 0),
            credit numeric(14,2) NOT NULL DEFAULT 0 CHECK (credit >= 0),
            party_type varchar(16) CHECK (party_type IN ('customer', 'supplier', 'employee')),
            party_id uuid,
            warehouse_id uuid,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT acc_lines_one_side CHECK ((debit > 0 AND credit = 0) OR (credit > 0 AND debit = 0))
        );
        CREATE INDEX IF NOT EXISTS ix_acc_lines_tenant_id ON acc_lines (tenant_id);
        CREATE INDEX IF NOT EXISTS ix_acc_lines_entry_id ON acc_lines (entry_id);
        CREATE INDEX IF NOT EXISTS ix_acc_lines_account_id ON acc_lines (account_id);
        CREATE INDEX IF NOT EXISTS ix_acc_lines_party ON acc_lines (party_type, party_id) WHERE party_id IS NOT NULL;

        CREATE TABLE IF NOT EXISTS acc_money_accounts (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid
                REFERENCES tenants(id) ON DELETE CASCADE,
            kind varchar(16) NOT NULL CHECK (kind IN ('safe', 'wallet', 'drawer', 'default_bank')),
            ref_id uuid NOT NULL,
            account_id uuid NOT NULL REFERENCES acc_accounts(id),
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_acc_money_accounts_ref UNIQUE (tenant_id, kind, ref_id)
        );
        CREATE INDEX IF NOT EXISTS ix_acc_money_accounts_tenant_id ON acc_money_accounts (tenant_id);

        CREATE OR REPLACE FUNCTION acc_check_entry_balanced() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            eid uuid;
            d numeric;
            c numeric;
        BEGIN
            IF TG_TABLE_NAME = 'acc_entries' THEN
                eid := NEW.id;
            ELSIF TG_OP = 'DELETE' THEN
                eid := OLD.entry_id;
            ELSE
                eid := NEW.entry_id;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM acc_entries WHERE id = eid) THEN
                RETURN NULL;
            END IF;
            SELECT COALESCE(SUM(debit), 0), COALESCE(SUM(credit), 0) INTO d, c FROM acc_lines WHERE entry_id = eid;
            IF d <> c OR d <= 0 THEN
                RAISE EXCEPTION 'acc_entry_unbalanced: entry % has debit % and credit %', eid, d, c
                    USING ERRCODE = '23514';
            END IF;
            RETURN NULL;
        END $$;
        DROP TRIGGER IF EXISTS acc_lines_balanced ON acc_lines;
        CREATE CONSTRAINT TRIGGER acc_lines_balanced AFTER INSERT OR UPDATE OR DELETE ON acc_lines
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION acc_check_entry_balanced();
        DROP TRIGGER IF EXISTS acc_entries_balanced ON acc_entries;
        CREATE CONSTRAINT TRIGGER acc_entries_balanced AFTER INSERT ON acc_entries
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION acc_check_entry_balanced();

        CREATE OR REPLACE FUNCTION acc_refuse_update() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'acc_posted_immutable: posted journal entries are never changed; reverse them instead'
                USING ERRCODE = '23514';
        END $$;
        DROP TRIGGER IF EXISTS acc_entries_immutable ON acc_entries;
        CREATE TRIGGER acc_entries_immutable BEFORE UPDATE ON acc_entries
            FOR EACH ROW EXECUTE FUNCTION acc_refuse_update();
        DROP TRIGGER IF EXISTS acc_lines_immutable ON acc_lines;
        CREATE TRIGGER acc_lines_immutable BEFORE UPDATE ON acc_lines
            FOR EACH ROW EXECUTE FUNCTION acc_refuse_update();

        ALTER TABLE acc_accounts ENABLE ROW LEVEL SECURITY;
        ALTER TABLE acc_accounts FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON acc_accounts;
        CREATE POLICY tenant_isolation ON acc_accounts
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
            WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
        ALTER TABLE acc_entries ENABLE ROW LEVEL SECURITY;
        ALTER TABLE acc_entries FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON acc_entries;
        CREATE POLICY tenant_isolation ON acc_entries
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
            WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
        ALTER TABLE acc_lines ENABLE ROW LEVEL SECURITY;
        ALTER TABLE acc_lines FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON acc_lines;
        CREATE POLICY tenant_isolation ON acc_lines
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
            WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
        ALTER TABLE acc_money_accounts ENABLE ROW LEVEL SECURITY;
        ALTER TABLE acc_money_accounts FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON acc_money_accounts;
        CREATE POLICY tenant_isolation ON acc_money_accounts
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
            WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');

        ALTER TABLE financial_categories ADD COLUMN IF NOT EXISTS account_id uuid REFERENCES acc_accounts(id) ON DELETE SET NULL;
        ALTER TABLE accounting_periods ADD COLUMN IF NOT EXISTS reopened_by uuid REFERENCES users(id);
        ALTER TABLE accounting_periods ADD COLUMN IF NOT EXISTS reopened_at timestamptz;
        ALTER TABLE accounting_periods ADD COLUMN IF NOT EXISTS reopen_reason text;
    """),

    # ADR-014 D3 (step 3): purchase returns, goods sent back to a supplier from a received purchase
    # order. The stock leaves with a new movement type, return_out (ADD VALUE IF NOT EXISTS, so
    # running it twice, or on a database made from the models, does nothing).
    ("v91_purchase_returns", """
        ALTER TYPE movement_type_enum ADD VALUE IF NOT EXISTS 'return_out';

        CREATE TABLE IF NOT EXISTS purchase_returns (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid
                REFERENCES tenants(id) ON DELETE CASCADE,
            return_number varchar(32) NOT NULL,
            po_id uuid NOT NULL REFERENCES purchase_orders(id),
            supplier_id uuid REFERENCES suppliers(id) ON DELETE SET NULL,
            warehouse_id uuid NOT NULL REFERENCES warehouses(id),
            total numeric(14,2) NOT NULL DEFAULT 0,
            refund_amount numeric(14,2) NOT NULL DEFAULT 0,
            safe_id uuid REFERENCES safes(id),
            wallet_id uuid REFERENCES payment_wallets(id),
            notes text,
            created_by uuid REFERENCES users(id) ON DELETE SET NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_purchase_returns_number UNIQUE (tenant_id, return_number)
        );
        CREATE INDEX IF NOT EXISTS ix_purchase_returns_tenant_id ON purchase_returns (tenant_id);
        CREATE INDEX IF NOT EXISTS ix_purchase_returns_return_number ON purchase_returns (return_number);
        CREATE INDEX IF NOT EXISTS ix_purchase_returns_po_id ON purchase_returns (po_id);

        CREATE TABLE IF NOT EXISTS purchase_return_items (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid
                REFERENCES tenants(id) ON DELETE CASCADE,
            return_id uuid NOT NULL REFERENCES purchase_returns(id) ON DELETE CASCADE,
            product_id uuid NOT NULL REFERENCES products(id),
            qty numeric(12,3) NOT NULL,
            unit_cost numeric(12,2) NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_purchase_return_items_tenant_id ON purchase_return_items (tenant_id);
        CREATE INDEX IF NOT EXISTS ix_purchase_return_items_return_id ON purchase_return_items (return_id);

        ALTER TABLE purchase_returns ENABLE ROW LEVEL SECURITY;
        ALTER TABLE purchase_returns FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON purchase_returns;
        CREATE POLICY tenant_isolation ON purchase_returns
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
            WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
        ALTER TABLE purchase_return_items ENABLE ROW LEVEL SECURITY;
        ALTER TABLE purchase_return_items FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON purchase_return_items;
        CREATE POLICY tenant_isolation ON purchase_return_items
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
            WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    """),
    ("v92_accounting_settings", """
        CREATE TABLE IF NOT EXISTS acc_settings (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid
                REFERENCES tenants(id) ON DELETE CASCADE,
            fiscal_year_start integer NOT NULL DEFAULT 1,
            start_date date,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_acc_settings_tenant UNIQUE (tenant_id),
            CONSTRAINT ck_acc_settings_fy_start CHECK (fiscal_year_start BETWEEN 1 AND 12)
        );
        CREATE INDEX IF NOT EXISTS ix_acc_settings_tenant_id ON acc_settings (tenant_id);
        ALTER TABLE acc_settings ENABLE ROW LEVEL SECURITY;
        ALTER TABLE acc_settings FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON acc_settings;
        CREATE POLICY tenant_isolation ON acc_settings
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
            WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    """),

    # ADR-014 D9 (step 5): manual journal entries being written. Kept apart from acc_entries (never
    # updated, balanced at commit): a draft is edited and may be unbalanced until it is posted.
    ("v93_accounting_journal_drafts", """
        CREATE TABLE IF NOT EXISTS acc_drafts (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid
                REFERENCES tenants(id) ON DELETE CASCADE,
            date date NOT NULL,
            memo text,
            warehouse_id uuid,
            status varchar(16) NOT NULL DEFAULT 'draft',
            entry_id uuid REFERENCES acc_entries(id),
            created_by uuid,
            updated_by uuid,
            posted_by uuid,
            posted_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT ck_acc_drafts_status CHECK (status IN ('draft', 'posted'))
        );
        CREATE INDEX IF NOT EXISTS ix_acc_drafts_tenant_id ON acc_drafts (tenant_id);
        CREATE INDEX IF NOT EXISTS ix_acc_drafts_status ON acc_drafts (tenant_id, status, date);

        CREATE TABLE IF NOT EXISTS acc_draft_lines (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid
                REFERENCES tenants(id) ON DELETE CASCADE,
            draft_id uuid NOT NULL REFERENCES acc_drafts(id) ON DELETE CASCADE,
            position integer NOT NULL DEFAULT 0,
            account_id uuid NOT NULL REFERENCES acc_accounts(id),
            debit numeric(14,2) NOT NULL DEFAULT 0,
            credit numeric(14,2) NOT NULL DEFAULT 0,
            party_type varchar(16),
            party_id uuid,
            warehouse_id uuid,
            CONSTRAINT ck_acc_draft_lines_amounts CHECK (debit >= 0 AND credit >= 0),
            CONSTRAINT ck_acc_draft_lines_party CHECK (party_type IS NULL OR party_type IN ('customer', 'supplier', 'employee'))
        );
        CREATE INDEX IF NOT EXISTS ix_acc_draft_lines_tenant_id ON acc_draft_lines (tenant_id);
        CREATE INDEX IF NOT EXISTS ix_acc_draft_lines_draft_id ON acc_draft_lines (draft_id);

        ALTER TABLE acc_drafts ENABLE ROW LEVEL SECURITY;
        ALTER TABLE acc_drafts FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON acc_drafts;
        CREATE POLICY tenant_isolation ON acc_drafts
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
            WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
        ALTER TABLE acc_draft_lines ENABLE ROW LEVEL SECURITY;
        ALTER TABLE acc_draft_lines FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON acc_draft_lines;
        CREATE POLICY tenant_isolation ON acc_draft_lines
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
            WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    """),

    # ADR-014 D6 (step 6): VAT stored on documents. Products get a tax code (every existing product is
    # 'standard'); each document line stores its code, rate, tax and net value at the time of the
    # document, and each document its tax total. Existing rows keep tax 0 and a NULL line code/net
    # ("recorded before VAT data"); history is not rewritten. No new tables.
    ("v94_vat", """
        ALTER TABLE products ADD COLUMN IF NOT EXISTS tax_code varchar(16) NOT NULL DEFAULT 'standard';
        ALTER TABLE products DROP CONSTRAINT IF EXISTS ck_products_tax_code;
        ALTER TABLE products ADD CONSTRAINT ck_products_tax_code CHECK (tax_code IN ('standard', 'zero', 'exempt'));

        ALTER TABLE sales ADD COLUMN IF NOT EXISTS tax_amount numeric(12,2) NOT NULL DEFAULT 0;
        ALTER TABLE sale_items ADD COLUMN IF NOT EXISTS tax_code varchar(16);
        ALTER TABLE sale_items ADD COLUMN IF NOT EXISTS tax_rate numeric(5,2) NOT NULL DEFAULT 0;
        ALTER TABLE sale_items ADD COLUMN IF NOT EXISTS tax_amount numeric(12,2) NOT NULL DEFAULT 0;
        ALTER TABLE sale_items ADD COLUMN IF NOT EXISTS net_amount numeric(12,2);

        ALTER TABLE purchase_orders ADD COLUMN IF NOT EXISTS tax_amount numeric(12,2) NOT NULL DEFAULT 0;
        ALTER TABLE purchase_orders ADD COLUMN IF NOT EXISTS prices_include_vat boolean;
        ALTER TABLE purchase_order_items ADD COLUMN IF NOT EXISTS tax_code varchar(16);
        ALTER TABLE purchase_order_items ADD COLUMN IF NOT EXISTS tax_rate numeric(5,2) NOT NULL DEFAULT 0;
        ALTER TABLE purchase_order_items ADD COLUMN IF NOT EXISTS tax_amount numeric(12,2) NOT NULL DEFAULT 0;
        ALTER TABLE purchase_order_items ADD COLUMN IF NOT EXISTS net_amount numeric(12,2);

        ALTER TABLE purchase_returns ADD COLUMN IF NOT EXISTS tax_amount numeric(14,2) NOT NULL DEFAULT 0;
        ALTER TABLE purchase_return_items ADD COLUMN IF NOT EXISTS tax_code varchar(16);
        ALTER TABLE purchase_return_items ADD COLUMN IF NOT EXISTS tax_rate numeric(5,2) NOT NULL DEFAULT 0;
        ALTER TABLE purchase_return_items ADD COLUMN IF NOT EXISTS tax_amount numeric(14,2) NOT NULL DEFAULT 0;
        ALTER TABLE purchase_return_items ADD COLUMN IF NOT EXISTS net_amount numeric(14,2);

        ALTER TABLE expenses ADD COLUMN IF NOT EXISTS tax_amount numeric(14,2) NOT NULL DEFAULT 0;
    """),

    # Sales and POS ready for production (Phase A). Document numbers per workspace (PLAT-6/SAL-4):
    # each workspace's counters start after the highest number it already used from the global
    # sequence. The POS's own id for a sale (SAL-2). One open shift per cashier and branch (POS-3):
    # older duplicates (the POS only ever used the newest) are closed first. Personal copies of the
    # manager and cashier roles keep cancelling and returning (SAL-7). Indexes of PLAT-9.
    ("v95_ready_sales_pos", """
        CREATE TABLE IF NOT EXISTS doc_counters (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid
                REFERENCES tenants(id) ON DELETE CASCADE,
            doc_type varchar(16) NOT NULL,
            last_value bigint NOT NULL DEFAULT 0,
            updated_at timestamptz DEFAULT now(),
            CONSTRAINT uq_doc_counters_tenant_type UNIQUE (tenant_id, doc_type)
        );
        CREATE INDEX IF NOT EXISTS ix_doc_counters_tenant_id ON doc_counters (tenant_id);
        ALTER TABLE doc_counters ENABLE ROW LEVEL SECURITY;
        ALTER TABLE doc_counters FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON doc_counters;
        CREATE POLICY tenant_isolation ON doc_counters
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
            WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
        INSERT INTO doc_counters (tenant_id, doc_type, last_value)
        SELECT tenant_id, split_part(num, '-', 1), MAX(split_part(num, '-', 2)::bigint)
        FROM (
            SELECT tenant_id, invoice_number AS num FROM sales
             WHERE invoice_number ~ '^(INV|RET|QUO|DRF)-[0-9]{1,18}$'
            UNION ALL
            SELECT tenant_id, doc_number FROM archived_documents
             WHERE doc_number ~ '^(INV|RET|QUO|DRF|DEP)-[0-9]{1,18}$'
            UNION ALL
            SELECT tenant_id, doc_number FROM safe_deposits
             WHERE doc_number ~ '^DEP-[0-9]{1,18}$'
        ) given
        WHERE tenant_id IS NOT NULL
        GROUP BY tenant_id, split_part(num, '-', 1)
        ON CONFLICT (tenant_id, doc_type) DO UPDATE SET last_value = GREATEST(doc_counters.last_value, EXCLUDED.last_value);

        ALTER TABLE sales ADD COLUMN IF NOT EXISTS local_id uuid;
        CREATE UNIQUE INDEX IF NOT EXISTS uq_sales_local_id ON sales (tenant_id, cashier_id, local_id) WHERE local_id IS NOT NULL;
        CREATE INDEX IF NOT EXISTS ix_sales_warehouse_id ON sales (warehouse_id);
        CREATE INDEX IF NOT EXISTS ix_sales_status ON sales (status);
        CREATE INDEX IF NOT EXISTS ix_shifts_cashier_id ON shifts (cashier_id);

        UPDATE shifts s
           SET status = 'closed', closed_at = now(),
               notes = COALESCE(s.notes || ' — ', '') || 'أُغلقت تلقائياً: وردية مفتوحة مكررة لنفس الكاشير والفرع'
          FROM (SELECT id, row_number() OVER (PARTITION BY tenant_id, cashier_id, warehouse_id
                                             ORDER BY started_at DESC, id DESC) AS rn
                  FROM shifts
                 WHERE status = 'open' AND cashier_id IS NOT NULL AND warehouse_id IS NOT NULL) d
         WHERE s.id = d.id AND d.rn > 1;
        CREATE UNIQUE INDEX IF NOT EXISTS uq_shifts_open_cashier_warehouse ON shifts (tenant_id, cashier_id, warehouse_id)
            WHERE status = 'open';

        UPDATE sys_roles
           SET grants = (SELECT jsonb_agg(DISTINCT g ORDER BY g)
                           FROM jsonb_array_elements_text(grants || '["sales:cancel", "sales:return"]'::jsonb) g)
         WHERE tenant_id IS NOT NULL AND code LIKE 'manager-%' AND grants @> '["sales"]'::jsonb;
        UPDATE sys_roles
           SET grants = (SELECT jsonb_agg(DISTINCT g ORDER BY g)
                           FROM jsonb_array_elements_text(grants || '["sales:return"]'::jsonb) g)
         WHERE tenant_id IS NOT NULL AND code LIKE 'cashier-%' AND grants @> '["sales"]'::jsonb;
        -- A workspace's own roles could cancel and return with `sales` alone: they keep both (their
        -- admin can take them away), as the other readiness migrations keep what roles could do.
        UPDATE sys_roles
           SET grants = (SELECT jsonb_agg(DISTINCT g ORDER BY g)
                           FROM jsonb_array_elements_text(grants || '["sales:cancel", "sales:return"]'::jsonb) g)
         WHERE tenant_id IS NOT NULL AND code LIKE 'ws-%' AND grants @> '["sales"]'::jsonb;
    """),

    # Stock and purchases made production-ready (PRODUCTION_READINESS INV-2, PUR-1). Purchase orders,
    # receipts, returns and suppliers move from `inventory` to `purchases`, and supplier payments and
    # charges to `finance`; opening stock gets its own `inventory:opening`. The standard roles are
    # re-synced from roles.py by ensure_standard_roles; this keeps the workspaces' own roles (and the
    # personal copies v54 made) able to do what they did: a role holding `inventory` gets `purchases`
    # (not `finance`: paying suppliers is no longer a storekeeper's), and one holding `inventory` and
    # `settings` (a manager's) gets `inventory:opening`.
    ("v96_ready_stock_ops", """
        UPDATE sys_roles r SET grants = (
            SELECT COALESCE(jsonb_agg(DISTINCT g ORDER BY g), '[]'::jsonb)
            FROM jsonb_array_elements_text(r.grants || '["purchases"]'::jsonb) AS e(g)
        ), updated_at = now()
        WHERE r.tenant_id IS NOT NULL AND r.grants ? 'inventory' AND NOT r.grants ? 'purchases';
        UPDATE sys_roles r SET grants = (
            SELECT COALESCE(jsonb_agg(DISTINCT g ORDER BY g), '[]'::jsonb)
            FROM jsonb_array_elements_text(r.grants || '["inventory:opening"]'::jsonb) AS e(g)
        ), updated_at = now()
        WHERE r.tenant_id IS NOT NULL AND r.grants ? 'inventory' AND r.grants ? 'settings'
          AND NOT r.grants ? 'inventory:opening';
    """),

    # HR production readiness: an entry keeps the engine's prorated base (edits start from it), a
    # period its approved total (paying pays exactly it), advances can be cancelled; the defaults
    # the models declare (tables made by create_all lacked them).
    ("v97_ready_hr", """
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS base_pay numeric(12,2);
        ALTER TABLE hr_payroll_entries ALTER COLUMN bonuses SET DEFAULT 0;
        ALTER TABLE hr_payroll_entries ALTER COLUMN status SET DEFAULT 'draft';
        ALTER TABLE hr_payroll_periods ALTER COLUMN status SET DEFAULT 'draft';
        ALTER TABLE hr_payroll_periods ADD COLUMN IF NOT EXISTS approved_amount numeric(14,2);
        UPDATE hr_payroll_periods p
           SET approved_amount = COALESCE(p.paid_amount, (SELECT e.amount FROM expenses e WHERE e.id = p.expense_id), 0)
         WHERE p.status IN ('approved', 'paid') AND p.approved_amount IS NULL;
        ALTER TABLE hr_advances ADD COLUMN IF NOT EXISTS status varchar(16) NOT NULL DEFAULT 'active';
        ALTER TABLE hr_advances ADD COLUMN IF NOT EXISTS cancelled_at timestamptz;
        ALTER TABLE hr_advances ADD COLUMN IF NOT EXISTS cancelled_by uuid REFERENCES users(id);
        ALTER TABLE hr_advances ADD COLUMN IF NOT EXISTS cancel_reason text;
        ALTER TABLE hr_advances ALTER COLUMN date SET DEFAULT CURRENT_DATE;
        -- Approving and paying a month are permissions of their own now (payroll:approve,
        -- payroll:pay): a workspace's own roles that could do both keep them. (The ids are
        -- concatenated so no ':name' reads as a bind parameter.)
        UPDATE sys_roles
           SET grants = grants || jsonb_build_array('payroll:' || 'approve', 'payroll:' || 'pay')
         WHERE tenant_id IS NOT NULL AND grants @> '["payroll"]'::jsonb
           AND NOT grants @> jsonb_build_array('payroll:' || 'approve');
    """),

    # Production readiness, reporting (REP-1): profit, cost, debts and cash flow need the new
    # `reports:finance` (the standard manager and accountant roles hold it, admin holds everything).
    # A workspace's own roles that could already read those reports and are trusted with money
    # (`reports` together with `finance` or `admin`) keep them; `reports` alone no longer opens them.
    ("v98_ready_reporting", """
        UPDATE sys_roles SET grants = grants || '["reports:finance"]'::jsonb
        WHERE tenant_id IS NOT NULL AND grants @> '["reports"]'::jsonb
          AND (grants @> '["finance"]'::jsonb OR grants @> '["admin"]'::jsonb)
          AND NOT grants @> '["reports:finance"]'::jsonb;
    """),

    # Finance and contacts production readiness: idempotent money writes (a retry returns the first
    # answer), customer receipts that can be reversed (the reversal points to the receipt, once), and
    # the indexes the finance lists filter on.
    ("v99_ready_finance_contacts", """
        CREATE TABLE IF NOT EXISTS idempotency_keys (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid
                REFERENCES tenants(id) ON DELETE CASCADE,
            scope varchar(64) NOT NULL,
            key varchar(128) NOT NULL,
            request_hash varchar(64) NOT NULL,
            response jsonb,
            created_by uuid,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_idempotency_keys_scope_key UNIQUE (tenant_id, scope, key)
        );
        CREATE INDEX IF NOT EXISTS ix_idempotency_keys_tenant_id ON idempotency_keys (tenant_id);
        ALTER TABLE idempotency_keys ENABLE ROW LEVEL SECURITY;
        ALTER TABLE idempotency_keys FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON idempotency_keys;
        CREATE POLICY tenant_isolation ON idempotency_keys
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
            WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');

        ALTER TABLE customer_payments ADD COLUMN IF NOT EXISTS reverses_id uuid REFERENCES customer_payments(id);
        CREATE UNIQUE INDEX IF NOT EXISTS uq_customer_payments_reverses_id ON customer_payments (tenant_id, reverses_id)
            WHERE reverses_id IS NOT NULL;

        CREATE INDEX IF NOT EXISTS ix_safe_transactions_safe_id ON safe_transactions (safe_id, created_at);
        CREATE INDEX IF NOT EXISTS ix_wallet_transactions_wallet_id ON wallet_transactions (wallet_id, created_at);
        CREATE INDEX IF NOT EXISTS ix_expenses_tenant_date ON expenses (tenant_id, date);
        CREATE INDEX IF NOT EXISTS ix_customer_payments_sale_id ON customer_payments (sale_id) WHERE sale_id IS NOT NULL;
    """),

    # Phase B, inventory and purchases (INV-4, PUR-6). A barcode belongs to one active product of a
    # workspace and a subcategory name to one subcategory of its category: the unique indexes are made
    # only where the existing data allows (a workspace with duplicates keeps them, the service refuses
    # new ones and says which product holds the barcode). The purchases indexes exist in databases
    # built from the baseline and v19; made here too, by the same names, for any that lack them.
    ("v101_b_stock_pur", """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM products WHERE is_active AND barcode IS NOT NULL AND barcode <> ''
                           GROUP BY tenant_id, barcode HAVING COUNT(*) > 1) THEN
                CREATE UNIQUE INDEX IF NOT EXISTS uq_products_tenant_barcode_active ON products (tenant_id, barcode)
                    WHERE is_active AND barcode IS NOT NULL AND barcode <> '';
            ELSE
                RAISE NOTICE 'v101: active products share a barcode; uq_products_tenant_barcode_active not made';
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_subcategories_category_name') THEN
                IF NOT EXISTS (SELECT 1 FROM subcategories GROUP BY tenant_id, category_id, name HAVING COUNT(*) > 1) THEN
                    ALTER TABLE subcategories ADD CONSTRAINT uq_subcategories_category_name UNIQUE (tenant_id, category_id, name);
                ELSE
                    RAISE NOTICE 'v101: subcategories share a name in one category; uq_subcategories_category_name not made';
                END IF;
            END IF;
        END $$;
        CREATE INDEX IF NOT EXISTS idx_purchase_order_items_po_id ON purchase_order_items (po_id);
        CREATE INDEX IF NOT EXISTS idx_purchase_order_items_product_id ON purchase_order_items (product_id);
        CREATE INDEX IF NOT EXISTS idx_sup_tx_supplier ON supplier_transactions (supplier_id);
        CREATE INDEX IF NOT EXISTS idx_pph_product ON purchase_price_history (product_id);
        CREATE INDEX IF NOT EXISTS idx_purchase_orders_supplier_id ON purchase_orders (supplier_id);
        -- Collections are inserted with raw SQL: the defaults v4 declared (tables made by create_all lacked them).
        ALTER TABLE product_collections ALTER COLUMN is_active SET DEFAULT true;
        ALTER TABLE product_collections ALTER COLUMN retail_price SET DEFAULT 0;
        ALTER TABLE product_collections ALTER COLUMN wholesale_price SET DEFAULT 0;
        ALTER TABLE collection_items ALTER COLUMN qty SET DEFAULT 1;
    """),

    # Phase B, platform (CON-7): customer search (`name ILIKE '%…%'`, the POS and every picker) by a
    # trigram index when the server offers pg_trgm (PostgreSQL's contrib, a trusted extension the
    # database owner may create); without it, a btree on lower(name) for prefix searches and ordering.
    # Both guarded: the migration never fails on a server without the extension. And hr_settings
    # kept the baseline's PRIMARY KEY (key) (v54 adds one on id only where none exists): two
    # workspaces couldn't both save a setting of the same name. Its key becomes the model's (id),
    # with (tenant_id, key) still unique.
    ("v102_b_platform", """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_available_extensions WHERE name = 'pg_trgm') THEN
                BEGIN
                    CREATE EXTENSION IF NOT EXISTS pg_trgm;
                EXCEPTION WHEN insufficient_privilege THEN
                    RAISE NOTICE 'pg_trgm not created: %', SQLERRM;
                END;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm') THEN
                CREATE INDEX IF NOT EXISTS ix_customers_name_trgm ON customers USING gin (name gin_trgm_ops);
                CREATE INDEX IF NOT EXISTS ix_customers_phone_trgm ON customers USING gin (phone gin_trgm_ops);
            ELSE
                CREATE INDEX IF NOT EXISTS ix_customers_name_lower ON customers (tenant_id, lower(name));
            END IF;
        END $$;

        DO $$
        DECLARE pk text;
        BEGIN
            SELECT c.conname INTO pk FROM pg_constraint c
            WHERE c.conrelid = 'public.hr_settings'::regclass AND c.contype = 'p'
              AND pg_get_constraintdef(c.oid) = 'PRIMARY KEY (key)';
            IF pk IS NOT NULL THEN
                UPDATE hr_settings SET id = gen_random_uuid() WHERE id IS NULL;
                EXECUTE format('ALTER TABLE hr_settings DROP CONSTRAINT %I', pk);
                ALTER TABLE hr_settings ADD PRIMARY KEY (id);
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.hr_settings'::regclass
                           AND pg_get_constraintdef(oid) = 'UNIQUE (tenant_id, key)') THEN
                ALTER TABLE hr_settings ADD CONSTRAINT uq_hr_settings_key UNIQUE (tenant_id, key);
            END IF;
        END $$;
    """),

    # Phase C, stock and purchases (PUR-4): an order is received in one or more goods receipts. Each
    # receipt is its own document (GRN-000001), with what arrived per line (quantity, cost, batch,
    # expiry, VAT), what was paid with it and from where; it posts its own `purchase.received`.
    # Orders received before keep their single receipt in the order's lines.
    ("v104_c_stock_pur", """
        CREATE TABLE IF NOT EXISTS purchase_receipts (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid
                REFERENCES tenants(id) ON DELETE CASCADE,
            receipt_number varchar(32) NOT NULL,
            po_id uuid NOT NULL REFERENCES purchase_orders(id),
            seq integer NOT NULL DEFAULT 1,
            warehouse_id uuid NOT NULL REFERENCES warehouses(id),
            supplier_id uuid REFERENCES suppliers(id) ON DELETE SET NULL,
            total numeric(14,2) NOT NULL DEFAULT 0,
            tax_amount numeric(14,2) NOT NULL DEFAULT 0,
            amount_paid numeric(14,2) NOT NULL DEFAULT 0,
            safe_id uuid REFERENCES safes(id),
            wallet_id uuid REFERENCES payment_wallets(id),
            prices_include_vat boolean,
            notes text,
            created_by uuid REFERENCES users(id) ON DELETE SET NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT uq_purchase_receipts_number UNIQUE (tenant_id, receipt_number),
            CONSTRAINT uq_purchase_receipts_seq UNIQUE (tenant_id, po_id, seq)
        );
        CREATE INDEX IF NOT EXISTS ix_purchase_receipts_tenant_id ON purchase_receipts (tenant_id);
        CREATE INDEX IF NOT EXISTS ix_purchase_receipts_po_id ON purchase_receipts (po_id);

        CREATE TABLE IF NOT EXISTS purchase_receipt_items (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid
                REFERENCES tenants(id) ON DELETE CASCADE,
            receipt_id uuid NOT NULL REFERENCES purchase_receipts(id) ON DELETE CASCADE,
            po_item_id uuid REFERENCES purchase_order_items(id) ON DELETE SET NULL,
            product_id uuid NOT NULL REFERENCES products(id),
            qty numeric(12,3) NOT NULL,
            unit_cost numeric(12,2) NOT NULL,
            batch_number varchar(64),
            expiry_date date,
            tax_code varchar(16),
            tax_rate numeric(5,2) NOT NULL DEFAULT 0,
            tax_amount numeric(12,2) NOT NULL DEFAULT 0,
            net_amount numeric(12,2)
        );
        CREATE INDEX IF NOT EXISTS ix_purchase_receipt_items_tenant_id ON purchase_receipt_items (tenant_id);
        CREATE INDEX IF NOT EXISTS ix_purchase_receipt_items_receipt_id ON purchase_receipt_items (receipt_id);

        ALTER TABLE purchase_receipts ENABLE ROW LEVEL SECURITY;
        ALTER TABLE purchase_receipts FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON purchase_receipts;
        CREATE POLICY tenant_isolation ON purchase_receipts
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
            WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
        ALTER TABLE purchase_receipt_items ENABLE ROW LEVEL SECURITY;
        ALTER TABLE purchase_receipt_items FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON purchase_receipt_items;
        CREATE POLICY tenant_isolation ON purchase_receipt_items
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
            WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    """),

    # Phase C, finance, HR and reporting. FIN-9: a recurring expense's occurrence records when its
    # successor was made (the nightly job claims it under a row lock, so it is made once) and the
    # occurrence a generated draft follows. HR-9: what a month's pay couldn't deduct of the
    # advances is kept on the entry and carried to the next month as an open advance linked to the
    # period (one per employee and period while active). HR-15: the attendance and advances lists
    # are paged by date.
    ("v105_c_fin_hr_rep", """
        ALTER TABLE expenses ADD COLUMN IF NOT EXISTS recurred_at timestamptz;
        ALTER TABLE expenses ADD COLUMN IF NOT EXISTS recurred_from uuid REFERENCES expenses(id) ON DELETE SET NULL;
        CREATE INDEX IF NOT EXISTS ix_expenses_recurring_open ON expenses (tenant_id, date)
            WHERE is_recurring AND recurred_at IS NULL;
        ALTER TABLE hr_payroll_entries ADD COLUMN IF NOT EXISTS advances_carried numeric(12,2) NOT NULL DEFAULT 0;
        ALTER TABLE hr_advances ADD COLUMN IF NOT EXISTS carried_from_period_id uuid REFERENCES hr_payroll_periods(id);
        CREATE UNIQUE INDEX IF NOT EXISTS uq_hr_advances_carried ON hr_advances (tenant_id, carried_from_period_id, employee_id)
            WHERE carried_from_period_id IS NOT NULL AND status <> 'cancelled';
        CREATE INDEX IF NOT EXISTS ix_hr_attendance_tenant_date ON hr_attendance (tenant_id, work_date);
        CREATE INDEX IF NOT EXISTS ix_hr_advances_tenant_date ON hr_advances (tenant_id, date);
    """),

    # Phase D fixes. ACC-1: journal entry numbers come from each workspace's `JE` row of doc_counters
    # (UPDATE … RETURNING) instead of a MAX(number) scan on every post; the rows start at the
    # highest number each workspace already used. PLAT-9 rest: an order's line of a product. HR-13:
    # the paged employees list; HR-14: the paged audit log. The nightly clean-up of idempotency keys.
    ("v107_d_fixes", """
        INSERT INTO doc_counters (tenant_id, doc_type, last_value)
        SELECT tenant_id, 'JE', MAX(substring(number FROM 4)::bigint)
        FROM acc_entries
        WHERE number ~ '^JE-[0-9]{1,18}$' AND tenant_id IS NOT NULL
        GROUP BY tenant_id
        ON CONFLICT (tenant_id, doc_type) DO UPDATE SET last_value = GREATEST(doc_counters.last_value, EXCLUDED.last_value);
        CREATE INDEX IF NOT EXISTS ix_purchase_order_items_po_product ON purchase_order_items (po_id, product_id);
        CREATE INDEX IF NOT EXISTS ix_hr_employees_list ON hr_employees (tenant_id, is_active, name);
        CREATE INDEX IF NOT EXISTS ix_hr_audit_log_tenant_created ON hr_audit_log (tenant_id, created_at);
        CREATE INDEX IF NOT EXISTS ix_idempotency_keys_created_at ON idempotency_keys (created_at);
    """),
    # ADR-015 S2: the site builder's pages and publish revisions (page-engine.md). Drafts are
    # studio-only; the published tree is what the public renderer serves.
    ("v108_site_pages", """
        CREATE TABLE IF NOT EXISTS site_pages (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
                DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
            slug varchar(80) NOT NULL,
            titles jsonb NOT NULL DEFAULT '{}'::jsonb,
            status varchar(16) NOT NULL DEFAULT 'draft',
            draft_tree jsonb,
            published_tree jsonb,
            created_at timestamptz DEFAULT now(),
            updated_at timestamptz
        );
        CREATE UNIQUE INDEX IF NOT EXISTS uq_site_pages_slug ON site_pages (tenant_id, slug);
        CREATE INDEX IF NOT EXISTS ix_site_pages_tenant ON site_pages (tenant_id, status);
        ALTER TABLE site_pages ENABLE ROW LEVEL SECURITY;
        ALTER TABLE site_pages FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON site_pages;
        CREATE POLICY tenant_isolation ON site_pages
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
        CREATE TABLE IF NOT EXISTS site_page_revisions (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
                DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
            page_id uuid NOT NULL REFERENCES site_pages(id) ON DELETE CASCADE,
            number integer NOT NULL,
            tree jsonb NOT NULL,
            titles jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_by uuid,
            created_at timestamptz DEFAULT now()
        );
        CREATE UNIQUE INDEX IF NOT EXISTS uq_site_page_revisions_number ON site_page_revisions (page_id, number);
        CREATE INDEX IF NOT EXISTS ix_site_page_revisions_page ON site_page_revisions (page_id, number DESC);
        ALTER TABLE site_page_revisions ENABLE ROW LEVEL SECURITY;
        ALTER TABLE site_page_revisions FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON site_page_revisions;
        CREATE POLICY tenant_isolation ON site_page_revisions
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    """),
    ("v109_site_settings", """
        CREATE TABLE IF NOT EXISTS site_settings (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
                DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
            value jsonb NOT NULL DEFAULT '{}'::jsonb,
            created_at timestamptz DEFAULT now(),
            updated_at timestamptz
        );
        CREATE UNIQUE INDEX IF NOT EXISTS uq_site_settings_tenant ON site_settings (tenant_id);
        ALTER TABLE site_settings ENABLE ROW LEVEL SECURITY;
        ALTER TABLE site_settings FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON site_settings;
        CREATE POLICY tenant_isolation ON site_settings
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    """),
    ("v112_site_activation", """
        -- Visitor runtime V1: explicit owner-controlled public activation per
        -- exact (host, slug, page_path). Default disabled, existence alone grants
        -- no anonymous access. One row per publishable page, so an unrelated
        -- published page in the same site can never be served without its own row.
        -- allow_connected_data=false refuses trees that read connected business
        -- data (product cards / collection repeats): the synthetic-content scope.
        -- Private-preview consent (inventory_website_cards_v0) is NOT consulted
        -- here and never authorizes public-audience data.
        CREATE TABLE IF NOT EXISTS site_activation (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
                DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
            host varchar(255) NOT NULL,
            slug varchar(80) NOT NULL,
            page_path varchar(80) NOT NULL,
            enabled boolean NOT NULL DEFAULT false,
            allow_connected_data boolean NOT NULL DEFAULT false,
            -- Synthetic-scope chrome: served INSTEAD of the tenant's shared
            -- site_settings so no business profile field can leak through the theme.
            theme jsonb,
            audience_policy_version varchar(40),
            activated_by uuid,
            created_at timestamptz DEFAULT now(),
            updated_at timestamptz
        );
        CREATE UNIQUE INDEX IF NOT EXISTS uq_site_activation_host_slug_page ON site_activation (host, slug, page_path);
        ALTER TABLE site_activation ENABLE ROW LEVEL SECURITY;
        ALTER TABLE site_activation FORCE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_isolation ON site_activation;
        CREATE POLICY tenant_isolation ON site_activation
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    """),
    # The public website's cookieless visit counters (ADR-016, app/platform/site_analytics): counts only.
    ("v108_site_analytics", """
        CREATE TABLE IF NOT EXISTS site_analytics_daily (
            day date NOT NULL,
            kind varchar(16) NOT NULL,
            name varchar(32) NOT NULL,
            path varchar(160) NOT NULL,
            lang varchar(2) NOT NULL,
            ref_host varchar(100) NOT NULL DEFAULT '',
            count integer NOT NULL DEFAULT 0,
            PRIMARY KEY (day, kind, name, path, lang, ref_host)
        );
    """),
]

# mizan_app's rights (#112), granted again after every migrate. Default privileges only cover tables
# made by the role that set them, so after the move from Neon (ADR-011) tables the new login role
# made had no grants and workspace requests got "permission denied" on them.
APP_ROLE_GRANTS = """
    GRANT USAGE ON SCHEMA public TO mizan_app;
    GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES ON ALL TABLES IN SCHEMA public TO mizan_app;
    GRANT USAGE, SELECT, UPDATE ON ALL SEQUENCES IN SCHEMA public TO mizan_app;
    GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO mizan_app;
    ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES ON TABLES TO mizan_app;
    ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT, UPDATE ON SEQUENCES TO mizan_app;
    ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT EXECUTE ON FUNCTIONS TO mizan_app;
"""


# Additive atomic Help Desk step, errors propagate through the Python migration path.
MIGRATIONS.append(("v113_site_activation_app_grants", """
    -- v112 created site_activation after the ALL TABLES grant ran, so the
    -- request-scoped role mizan_app has no privileges on it. RLS (FORCE, tenant
    -- match) still governs every row, and this only lets the role attempt them.
    GRANT SELECT, INSERT, UPDATE, DELETE ON site_activation TO mizan_app;
"""))
MIGRATIONS.append(("v114_workspace_files_name", """
    -- Original upload filename for display (media library), additive, nullable.
    ALTER TABLE workspace_files ADD COLUMN IF NOT EXISTS name varchar(256);
"""))
MIGRATIONS.append(("v115_site_media_runner_reconciliation", """
    -- Forward reconciliation for runner-path installs where comment semicolons
    -- split v112, v113 or v114 and their statements were skipped while recorded.
    -- Every statement is idempotent, so healthy databases pass through unchanged.
    CREATE TABLE IF NOT EXISTS site_activation (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
            DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        host varchar(255) NOT NULL,
        slug varchar(80) NOT NULL,
        page_path varchar(80) NOT NULL,
        enabled boolean NOT NULL DEFAULT false,
        allow_connected_data boolean NOT NULL DEFAULT false,
        theme jsonb,
        audience_policy_version varchar(40),
        activated_by uuid,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz
    );
    CREATE UNIQUE INDEX IF NOT EXISTS uq_site_activation_host_slug_page ON site_activation (host, slug, page_path);
    ALTER TABLE site_activation ENABLE ROW LEVEL SECURITY;
    ALTER TABLE site_activation FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON site_activation;
    CREATE POLICY tenant_isolation ON site_activation
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    GRANT SELECT, INSERT, UPDATE, DELETE ON site_activation TO mizan_app;
    ALTER TABLE workspace_files ADD COLUMN IF NOT EXISTS name varchar(256);
"""))
MIGRATIONS.append(("v110_helpdesk_offerings", "python:app.activities.general.modules.helpdesk.migrate:migrate"))
MIGRATIONS.append(("v111_helpdesk_execution_actuals", "python:app.activities.general.modules.helpdesk.migrate_actuals:migrate"))
MIGRATIONS.append(("v116_owner_branding_profiles", """
    -- Named branding profiles an owner saves once and reuses across their workspaces,
    -- plus each workspace's automatic profile synced from theme edits. Owner-scoped
    -- like owner_accounts (no tenant RLS), reached only under the owner session.
    -- Superseded by v117 (profiles are workspace-scoped so desktop and LAN installs
    -- behave identically); the table is retained until existing rows have a grounded
    -- per-workspace mapping, never dropped unconditionally.
    CREATE TABLE IF NOT EXISTS owner_branding_profiles (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        owner_account_id uuid NOT NULL REFERENCES owner_accounts(id) ON DELETE CASCADE,
        name varchar(80) NOT NULL,
        theme_id varchar(80) NOT NULL,
        palette_id varchar(80),
        fonts jsonb,
        created_at timestamptz DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS ix_owner_branding_profiles_owner_account_id ON owner_branding_profiles (owner_account_id);
    CREATE UNIQUE INDEX IF NOT EXISTS uq_owner_branding_name ON owner_branding_profiles (owner_account_id, name);
"""))
MIGRATIONS.append(("v117_workspace_branding_profiles", """
    -- Branding profiles live inside the workspace itself (each workspace's automatic
    -- profile synced from theme edits, plus named saves), so the same behavior holds
    -- on cloud, desktop and LAN installs without an owner-account dependency. Tenant
    -- scoped with RLS like site_activation. Additive: the superseded owner-level
    -- table stays until existing rows have a grounded per-workspace mapping.
    CREATE TABLE IF NOT EXISTS workspace_branding_profiles (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
            DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        name varchar(80) NOT NULL,
        theme_id varchar(80) NOT NULL,
        palette_id varchar(80),
        fonts jsonb,
        created_at timestamptz DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS ix_workspace_branding_profiles_tenant_id ON workspace_branding_profiles (tenant_id);
    CREATE UNIQUE INDEX IF NOT EXISTS uq_workspace_branding_name ON workspace_branding_profiles (tenant_id, name);
    ALTER TABLE workspace_branding_profiles ENABLE ROW LEVEL SECURITY;
    ALTER TABLE workspace_branding_profiles FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON workspace_branding_profiles;
    CREATE POLICY tenant_isolation ON workspace_branding_profiles
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    GRANT SELECT, INSERT, UPDATE, DELETE ON workspace_branding_profiles TO mizan_app;
"""))
MIGRATIONS.append(("v118_site_activation_approved_sources", """
    -- Connected-data activation pins the exact set of module.source pairs the
    -- owner approved for anonymous visitors at approval time. Publishing a new
    -- bound tree under an enabled connected activation must stay within this
    -- approved set. Widening needs a fresh explicit approval. Empty on synthetic rows.
    ALTER TABLE site_activation ADD COLUMN IF NOT EXISTS approved_sources jsonb NOT NULL DEFAULT '[]';
"""))
MIGRATIONS.append(("v119_audit_log_canonical_shape", """
    -- v26 added the canonical action_type/details/reason columns and the audit
    -- service writes only those, but baseline-created databases still carry the
    -- legacy audit_log.action NOT NULL (+ changes/note), so every audit write
    -- failed with 23502 there. Backfill the canonical columns from the legacy
    -- ones and relax the legacy NOT NULL; legacy columns and data are kept.
    -- Guarded per column: model-provisioned databases have no legacy columns.
    DO $$
    BEGIN
      IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name='audit_log' AND column_name='action') THEN
        UPDATE audit_log SET action_type = action WHERE action_type IS NULL AND action IS NOT NULL;
        ALTER TABLE audit_log ALTER COLUMN action DROP NOT NULL;
      END IF;
      IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name='audit_log' AND column_name='changes') THEN
        UPDATE audit_log SET details = changes::text WHERE details IS NULL AND changes IS NOT NULL;
      END IF;
      IF EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema='public' AND table_name='audit_log' AND column_name='note') THEN
        UPDATE audit_log SET reason = note WHERE reason IS NULL AND note IS NOT NULL;
      END IF;
    END $$;
"""))
MIGRATIONS.append(("v121_site_pages_published_titles", """
    -- Draft-vs-published title separation: the public language offering comes from
    -- published_titles (stamped at publish), while titles stays the draft value an
    -- author can edit at any time. Backfill keeps every already-published page's
    -- live offering byte-identical.
    ALTER TABLE site_pages ADD COLUMN IF NOT EXISTS published_titles jsonb;
    UPDATE site_pages SET published_titles = titles
    WHERE published_tree IS NOT NULL AND published_titles IS NULL;
"""))

MIGRATIONS.append(("v120_site_form_submissions", """
    -- Contact-form block V1: one row per visitor submission of a published
    -- form block. Written only by the public form endpoint after the
    -- activation gate, rate limit, honeypot and exact-key payload validation;
    -- read by the owning workspace. tenant_id defaults from the request GUC
    -- and RLS matches the site_activation shape (same trust boundary).
    CREATE TABLE IF NOT EXISTS site_form_submissions (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
            DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        page_id uuid NOT NULL REFERENCES site_pages(id) ON DELETE CASCADE,
        block_id varchar(40) NOT NULL,
        payload jsonb NOT NULL DEFAULT '{}',
        created_at timestamptz DEFAULT now(),
        read_at timestamptz,
        read_by uuid
    );
    CREATE INDEX IF NOT EXISTS ix_site_form_submissions_tenant_page ON site_form_submissions (tenant_id, page_id);
    ALTER TABLE site_form_submissions ENABLE ROW LEVEL SECURITY;
    ALTER TABLE site_form_submissions FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON site_form_submissions;
    CREATE POLICY tenant_isolation ON site_form_submissions
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
"""))

MIGRATIONS.append(("v122_workspace_file_blobs", """
    -- File bytes in the database (#114): on hosts without a file-store token
    -- (a Vercel deployment without BLOB_READ_WRITE_TOKEN) uploads were refused
    -- because the function disk is thrown away. The database the platform
    -- already has keeps the bytes instead, so a workspace's images survive
    -- redeploys with no extra service to provision. workspace_files keeps the
    -- metadata (kind, owner, size, content type); this table keeps the bytes,
    -- with the same tenant default, RLS and bypass shape as workspace_files.
    CREATE TABLE IF NOT EXISTS workspace_file_blobs (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
            DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        url varchar(1024) NOT NULL UNIQUE,
        data bytea NOT NULL,
        created_at timestamptz DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS ix_workspace_file_blobs_tenant ON workspace_file_blobs (tenant_id);
    ALTER TABLE workspace_file_blobs ENABLE ROW LEVEL SECURITY;
    ALTER TABLE workspace_file_blobs FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON workspace_file_blobs;
    CREATE POLICY tenant_isolation ON workspace_file_blobs
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    -- Usable by the app role even when applied outside apply_migrations (console): default
    -- privileges only cover tables the granting role makes (see APP_ROLE_GRANTS, ADR-011).
    DO $$
    BEGIN
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mizan_app') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON workspace_file_blobs TO mizan_app;
        END IF;
    END $$;
"""))

MIGRATIONS.append(("v123_workspace_file_blobs_tenant_unique", """
    -- A file URL is unique inside its workspace (the tenant id is part of every URL), never across
    -- workspaces: like every other workspace table, the unique key carries tenant_id.
    ALTER TABLE workspace_file_blobs DROP CONSTRAINT IF EXISTS workspace_file_blobs_url_key;
    CREATE UNIQUE INDEX IF NOT EXISTS uq_workspace_file_blobs_tenant_url ON workspace_file_blobs (tenant_id, url);
"""))

MIGRATIONS.append(("v124_developer_terms", """
    -- Publishing needs the developer's yes to the current terms (step 11b). Additive: existing
    -- developers have NULL and accept once before their next publish.
    ALTER TABLE developer_users ADD COLUMN IF NOT EXISTS terms_version varchar(16);
    ALTER TABLE developer_users ADD COLUMN IF NOT EXISTS terms_accepted_at timestamptz;
"""))
MIGRATIONS.append(("v125_platform_layout_overrides", """
    -- Admin layout studio (step 7): draft and published menu/home/dashboard overrides per
    -- (activity, role). Platform-scoped, superadmin-only API; no tenant rows.
    CREATE TABLE IF NOT EXISTS platform_layout_overrides (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        activity_id varchar(64) NOT NULL,
        role_code varchar(64) NOT NULL DEFAULT '',
        draft jsonb,
        published jsonb,
        updated_by uuid,
        updated_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT uq_platform_layout_overrides UNIQUE (activity_id, role_code)
    );
"""))
MIGRATIONS.append(("v126_wasm_reviews_and_failures", """
    -- WASM sandbox step 3: review records bound to package hashes (platform table), and the
    -- per-workspace failure counter that suspends a module after 5 failures in 10 minutes.
    -- (v125 is the layout studio's table on its own branch; whichever merges second rebases.)
    CREATE TABLE IF NOT EXISTS module_reviews (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        module_id varchar(80) NOT NULL,
        version varchar(32) NOT NULL,
        package_sha256 varchar(64) NOT NULL UNIQUE,
        decision varchar(16) NOT NULL DEFAULT 'approved',
        reviewer varchar(64) NOT NULL,
        note text,
        created_at timestamptz NOT NULL DEFAULT now()
    );
    ALTER TABLE community_modules ADD COLUMN IF NOT EXISTS fail_count integer NOT NULL DEFAULT 0;
    ALTER TABLE community_modules ADD COLUMN IF NOT EXISTS fail_window_start timestamptz;
"""))

MIGRATIONS.append(("v127_site_carts", """
    -- Visitor cart (store commerce slice, Functions block family): one row per
    -- anonymous visitor cart, keyed by the SHA-256 hash of the opaque cookie
    -- token - the raw token never reaches the database. items holds
    -- [{"p": product_id, "q": quantity}] with ids and quantities only; prices
    -- are re-read from Inventory at render and checkout. status moves
    -- open -> converted at checkout, with order_number pinning the created
    -- order so a repeated submit cannot duplicate it. tenant_id defaults from
    -- the request GUC and RLS matches the site_activation shape (same trust
    -- boundary as site_form_submissions).
    CREATE TABLE IF NOT EXISTS site_carts (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
            DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        token_hash varchar(64) NOT NULL,
        items jsonb NOT NULL DEFAULT '[]',
        status varchar(16) NOT NULL DEFAULT 'open',
        order_number varchar(32),
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now()
    );
    CREATE UNIQUE INDEX IF NOT EXISTS ux_site_carts_tenant_token ON site_carts (tenant_id, token_hash);
    CREATE INDEX IF NOT EXISTS ix_site_carts_tenant_updated ON site_carts (tenant_id, updated_at);
    ALTER TABLE site_carts ENABLE ROW LEVEL SECURITY;
    ALTER TABLE site_carts FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON site_carts;
    CREATE POLICY tenant_isolation ON site_carts
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
"""))

MIGRATIONS.append(("v128_storefront_order_items_unit_cost", """
    -- Store commerce D5: the average cost each website-order line left stock at on
    -- merchant confirm; a cancel restores the line at exactly this cost.
    ALTER TABLE storefront_order_items ADD COLUMN IF NOT EXISTS unit_cost double precision;
"""))

MIGRATIONS.append(("v129_site_maintenance_requests", """
    -- Maintenance tracking (docs/studio-maintenance-tracking-design.md): website-side
    -- repair records with an unguessable tracking code; RLS like site_carts.
    CREATE TABLE IF NOT EXISTS site_maintenance_requests (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
            DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        tracking_code varchar(16) NOT NULL,
        customer_name varchar(128) NOT NULL,
        customer_phone varchar(32) NOT NULL,
        device_label varchar(255) NOT NULL,
        fault text NOT NULL DEFAULT '',
        step smallint NOT NULL DEFAULT 0,
        public_note text,
        internal_note text,
        cancelled_at timestamptz,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now()
    );
    CREATE UNIQUE INDEX IF NOT EXISTS ux_site_maintenance_tenant_code ON site_maintenance_requests (tenant_id, tracking_code);
    CREATE INDEX IF NOT EXISTS ix_site_maintenance_tenant_updated ON site_maintenance_requests (tenant_id, updated_at);
    ALTER TABLE site_maintenance_requests ENABLE ROW LEVEL SECURITY;
    ALTER TABLE site_maintenance_requests FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON site_maintenance_requests;
    CREATE POLICY tenant_isolation ON site_maintenance_requests
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
"""))

MIGRATIONS.append(("v130_site_maintenance_lookups", """
    -- Maintenance tracking D4: one-time, five-minute visitor result tokens (only the
    -- SHA-256 is stored); RLS like site_carts.
    CREATE TABLE IF NOT EXISTS site_maintenance_lookups (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
            DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        token_hash varchar(64) NOT NULL,
        request_id uuid NOT NULL REFERENCES site_maintenance_requests(id) ON DELETE CASCADE,
        expires_at timestamptz NOT NULL,
        used_at timestamptz,
        created_at timestamptz DEFAULT now()
    );
    CREATE UNIQUE INDEX IF NOT EXISTS ux_site_maintenance_lookups_hash ON site_maintenance_lookups (tenant_id, token_hash);
    ALTER TABLE site_maintenance_lookups ENABLE ROW LEVEL SECURITY;
    ALTER TABLE site_maintenance_lookups FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON site_maintenance_lookups;
    CREATE POLICY tenant_isolation ON site_maintenance_lookups
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
"""))

MIGRATIONS.append(("v131_site_customer_accounts", """
    -- Storefront accounts (docs/storefront-accounts-design.md): one visitor
    -- account per phone per merchant site, plus the one-time sign-in codes.
    -- The phone in E.164 is the identity; there is no password column.
    -- code_hash is a salted SHA-256 and is what verification reads; code_plain
    -- exists only for the merchant-visible sender, which has to show the code
    -- to the merchant, and is cleared on use, on expiry and on replacement.
    -- RLS matches the site_carts shape (same trust boundary).
    CREATE TABLE IF NOT EXISTS site_customers (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
            DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        phone_e164 varchar(32) NOT NULL,
        name varchar(128),
        verified_at timestamptz,
        last_seen_at timestamptz,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz DEFAULT now()
    );
    CREATE UNIQUE INDEX IF NOT EXISTS ux_site_customers_tenant_phone ON site_customers (tenant_id, phone_e164);
    ALTER TABLE site_customers ENABLE ROW LEVEL SECURITY;
    ALTER TABLE site_customers FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON site_customers;
    CREATE POLICY tenant_isolation ON site_customers
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');

    CREATE TABLE IF NOT EXISTS site_customer_codes (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
            DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        phone_e164 varchar(32) NOT NULL,
        code_hash varchar(64) NOT NULL,
        code_salt varchar(32) NOT NULL,
        code_plain varchar(8),
        attempts smallint NOT NULL DEFAULT 0,
        sent_via varchar(24) NOT NULL DEFAULT 'merchant_visible',
        expires_at timestamptz NOT NULL,
        used_at timestamptz,
        created_at timestamptz DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS ix_site_customer_codes_tenant_phone_created
        ON site_customer_codes (tenant_id, phone_e164, created_at DESC);
    CREATE INDEX IF NOT EXISTS ix_site_customer_codes_pending
        ON site_customer_codes (tenant_id, expires_at) WHERE used_at IS NULL;
    ALTER TABLE site_customer_codes ENABLE ROW LEVEL SECURITY;
    ALTER TABLE site_customer_codes FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON site_customer_codes;
    CREATE POLICY tenant_isolation ON site_customer_codes
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
"""))

MIGRATIONS.append(("v134_site_customer_wishlist", """
    -- Storefront account wishlist (docs/storefront-accounts-design.md D9): a list
    -- of product references and nothing more. Unique per (workspace, customer,
    -- product) so a second add is a no-op; the row stays when a product stops
    -- being exposable and the view simply stops showing it. RLS matches the other
    -- site tables.
    CREATE TABLE IF NOT EXISTS site_customer_wishlist_items (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
            DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        customer_id uuid NOT NULL REFERENCES site_customers(id) ON DELETE CASCADE,
        product_id uuid NOT NULL REFERENCES products(id) ON DELETE CASCADE,
        created_at timestamptz DEFAULT now()
    );
    CREATE UNIQUE INDEX IF NOT EXISTS ux_site_customer_wishlist_unique
        ON site_customer_wishlist_items (tenant_id, customer_id, product_id);
    CREATE INDEX IF NOT EXISTS ix_site_customer_wishlist_customer
        ON site_customer_wishlist_items (tenant_id, customer_id);
    ALTER TABLE site_customer_wishlist_items ENABLE ROW LEVEL SECURITY;
    ALTER TABLE site_customer_wishlist_items FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON site_customer_wishlist_items;
    CREATE POLICY tenant_isolation ON site_customer_wishlist_items
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
"""))

MIGRATIONS.append(("v135_storefront_order_customer", """
    -- Storefront accounts (docs/storefront-accounts-design.md D7): an order
    -- belongs to an account when a signed-in checkout placed it, or when a
    -- sign-in claimed it by matching the verified phone. A guest order keeps
    -- NULL, and there is deliberately no foreign key: archiving a customer keeps
    -- their orders, and an order must never change when a customer row is
    -- removed.
    ALTER TABLE storefront_orders ADD COLUMN IF NOT EXISTS customer_id uuid;
    CREATE INDEX IF NOT EXISTS ix_storefront_orders_customer_id
        ON storefront_orders (customer_id);
"""))

MIGRATIONS.append(("v133_site_customer_addresses", """
    -- Storefront account addresses (docs/storefront-accounts-design.md D8): up to
    -- ten per customer, one default, each with a label, a recipient name, a phone
    -- and the address text. Orders keep their own copy of what was posted, so an
    -- order never changes when an address is edited or deleted later.
    -- RLS matches site_customers and site_carts (same trust boundary).
    CREATE TABLE IF NOT EXISTS site_customer_addresses (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
            DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        customer_id uuid NOT NULL REFERENCES site_customers(id) ON DELETE CASCADE,
        label varchar(40) NOT NULL DEFAULT '',
        recipient_name varchar(120) NOT NULL,
        phone_e164 varchar(32) NOT NULL,
        address_text varchar(500) NOT NULL,
        is_default boolean NOT NULL DEFAULT false,
        created_at timestamptz DEFAULT now(),
        updated_at timestamptz
    );
    CREATE INDEX IF NOT EXISTS ix_site_customer_addresses_customer
        ON site_customer_addresses (tenant_id, customer_id);
    -- One default address per customer. tenant_id is part of the index because a
    -- unique index on a workspace table must carry it (test_tenant_unique_codes).
    CREATE UNIQUE INDEX IF NOT EXISTS ux_site_customer_addresses_default
        ON site_customer_addresses (tenant_id, customer_id) WHERE is_default;
    ALTER TABLE site_customer_addresses ENABLE ROW LEVEL SECURITY;
    ALTER TABLE site_customer_addresses FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON site_customer_addresses;
    CREATE POLICY tenant_isolation ON site_customer_addresses
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
"""))

MIGRATIONS.append(("v132_site_customer_sessions", """
    -- Storefront sessions (docs/storefront-accounts-design.md D4): the browser
    -- holds a 256-bit token in an HttpOnly cookie and this table keeps only its
    -- SHA-256 hash. Thirty-day sliding expiry, the row is deleted on sign-out,
    -- and a phone change revokes every session for that customer.
    -- RLS matches site_customers and site_carts (same trust boundary).
    CREATE TABLE IF NOT EXISTS site_customer_sessions (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
            DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        customer_id uuid NOT NULL REFERENCES site_customers(id) ON DELETE CASCADE,
        token_hash varchar(64) NOT NULL,
        created_at timestamptz DEFAULT now(),
        last_seen_at timestamptz DEFAULT now(),
        expires_at timestamptz NOT NULL
    );
    DROP INDEX IF EXISTS ux_site_customer_sessions_token;
    CREATE INDEX IF NOT EXISTS ix_site_customer_sessions_token
        ON site_customer_sessions (token_hash);
    CREATE INDEX IF NOT EXISTS ix_site_customer_sessions_customer
        ON site_customer_sessions (tenant_id, customer_id);
    ALTER TABLE site_customer_sessions ENABLE ROW LEVEL SECURITY;
    ALTER TABLE site_customer_sessions FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON site_customer_sessions;
    CREATE POLICY tenant_isolation ON site_customer_sessions
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
"""))

MIGRATIONS.append(("v136_helpdesk_enquiries", """
    -- Website enquiries (slice: the visitor request path). A request from a
    -- published site is Help Desk work intake: who asked, how to reach them,
    -- which published service they picked and what they want. No price, no line
    -- items, no payment and no order row; the offering's starting amount stays a
    -- presentation floor on the site.
    -- offering_id has no foreign key on purpose: archiving an offering must never
    -- change or remove the enquiries it received, and service_name is the
    -- snapshot of what the visitor picked.
    -- phone_tail is the single site-wide matching rule (digits, last ten), so a
    -- dedupe lookup never depends on how the number was typed.
    CREATE TABLE IF NOT EXISTS helpdesk_enquiries (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
            DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        reference varchar(32) NOT NULL,
        name varchar(120) NOT NULL,
        phone varchar(40) NOT NULL,
        phone_tail varchar(10) NOT NULL,
        offering_id uuid,
        service_name varchar(256) NOT NULL DEFAULT '',
        note text NOT NULL DEFAULT '',
        status varchar(16) NOT NULL DEFAULT 'new',
        source varchar(16) NOT NULL DEFAULT 'website',
        page_id uuid,
        block_id varchar(64),
        created_at timestamptz DEFAULT now(),
        CONSTRAINT helpdesk_enquiry_status_check CHECK (status IN ('new','contacted','closed')),
        CONSTRAINT helpdesk_enquiry_phone_tail_check CHECK (char_length(phone_tail) = 10)
    );
    CREATE INDEX IF NOT EXISTS ix_helpdesk_enquiries_tenant_created
        ON helpdesk_enquiries (tenant_id, created_at);
    CREATE INDEX IF NOT EXISTS ix_helpdesk_enquiries_dedupe
        ON helpdesk_enquiries (tenant_id, phone_tail, created_at);
    CREATE INDEX IF NOT EXISTS ix_helpdesk_enquiries_reference
        ON helpdesk_enquiries (tenant_id, reference);
    ALTER TABLE helpdesk_enquiries ENABLE ROW LEVEL SECURITY;
    ALTER TABLE helpdesk_enquiries FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON helpdesk_enquiries;
    CREATE POLICY tenant_isolation ON helpdesk_enquiries
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
"""))

MIGRATIONS.append(("v137_helpdesk_enquiry_work_link", """
    -- An enquiry can be turned into work through the existing Help Desk work
    -- intake (a property request with status open). The link is three nullable
    -- columns on the enquiry: which source module holds the work, its id and its
    -- reference. Nothing else changes: no price, invoice, booking or dispatch.
    ALTER TABLE helpdesk_enquiries ADD COLUMN IF NOT EXISTS work_source varchar(32);
    ALTER TABLE helpdesk_enquiries ADD COLUMN IF NOT EXISTS work_id varchar(36);
    ALTER TABLE helpdesk_enquiries ADD COLUMN IF NOT EXISTS work_reference varchar(32);
    ALTER TABLE helpdesk_enquiries DROP CONSTRAINT IF EXISTS helpdesk_enquiry_work_link_check;
    ALTER TABLE helpdesk_enquiries ADD CONSTRAINT helpdesk_enquiry_work_link_check
        CHECK ((work_source IS NULL) = (work_id IS NULL) AND (work_id IS NULL) = (work_reference IS NULL));
"""))

MIGRATIONS.append(("v138_site_rate_hits", """
    -- Shared anonymous rate-limit counters for the public website routes. Platform
    -- level on purpose: a visitor has no workspace when the limit is applied, so there
    -- is no tenant column and no row-level security. The bucket is a hash, never a raw
    -- address. Rows are pruned by the website API after two of their own windows
    -- (website_api/ratelimit.py), which caps the table.
    CREATE TABLE IF NOT EXISTS site_rate_hits (
        bucket varchar(80) NOT NULL,
        window_start bigint NOT NULL,
        hits integer NOT NULL DEFAULT 0,
        PRIMARY KEY (bucket, window_start)
    );
    CREATE INDEX IF NOT EXISTS ix_site_rate_hits_window ON site_rate_hits (window_start);
    DO $$
    BEGIN
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mizan_app') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON site_rate_hits TO mizan_app;
        END IF;
    END $$;
"""))

# Public product addresses (/product/<slug>): optional, unique per workspace
# case-insensitively, so two products can never answer the same public URL.
MIGRATIONS.append(("v139_products_slug", """
    ALTER TABLE products ADD COLUMN IF NOT EXISTS slug character varying(120);
    UPDATE products p SET slug = s.slug
      FROM (SELECT id, btrim(regexp_replace(lower(name), '[^0-9a-z\u0621-\u064a]+', '-', 'g'), '-') AS slug
              FROM products) s
     WHERE p.id = s.id AND p.slug IS NULL AND s.slug <> ''
       AND (SELECT count(*) FROM products q
             WHERE q.tenant_id = p.tenant_id
               AND btrim(regexp_replace(lower(q.name), '[^0-9a-z\u0621-\u064a]+', '-', 'g'), '-') = s.slug) = 1;
    CREATE UNIQUE INDEX IF NOT EXISTS uq_products_tenant_slug
        ON products (tenant_id, lower(slug)) WHERE slug IS NOT NULL;
"""))

# Draft history: a snapshot of the draft on every save, so a bad edit or an
# accidental delete is recoverable tomorrow or from another machine, not only
# from this session's undo stack. Capped per page; the oldest rows are pruned on
# write (service.DRAFT_SNAPSHOT_CAP), so a long editing session cannot grow it
# without bound.
MIGRATIONS.append(("v140_site_page_draft_snapshots", """
    CREATE TABLE IF NOT EXISTS site_page_draft_snapshots (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
            DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        page_id uuid NOT NULL REFERENCES site_pages(id) ON DELETE CASCADE,
        tree jsonb NOT NULL,
        titles jsonb NOT NULL DEFAULT '{}'::jsonb,
        created_by uuid,
        created_at timestamptz DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS ix_site_page_draft_snapshots_page
        ON site_page_draft_snapshots (page_id, created_at DESC);
    ALTER TABLE site_page_draft_snapshots ENABLE ROW LEVEL SECURITY;
    ALTER TABLE site_page_draft_snapshots FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON site_page_draft_snapshots;
    CREATE POLICY tenant_isolation ON site_page_draft_snapshots
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
"""))

# One home page per workspace: the page a visitor reaches at the site root. The
# partial unique index is the rule - marking a new home cannot leave two, and the
# previous home simply stops being home while keeping its own address.
MIGRATIONS.append(("v141_site_page_home", """
    ALTER TABLE site_pages ADD COLUMN IF NOT EXISTS is_home boolean NOT NULL DEFAULT false;
    CREATE UNIQUE INDEX IF NOT EXISTS uq_site_pages_home
        ON site_pages (tenant_id) WHERE is_home;
"""))


# products.name_en for bilingual storefronts. The column was first written into
# v26_model_column_backfill, which every existing database had already applied, so the
# statement never ran there and the release refused to migrate ("columns the code
# expects but the database lacks"). A new migration is the only way to reach a database
# that is already past v26; v26 keeps its line so a fresh database still gets the column.
MIGRATIONS.append(("v142_products_name_en", """
    ALTER TABLE products ADD COLUMN IF NOT EXISTS name_en varchar(256);
"""))

# helpdesk_offerings.name_en for bilingual sites. Same shape and same reason as
# v142_products_name_en: an offering carried one name column, so a bilingual site showed
# Arabic service names on its English page. Additive and idempotent; the model expects the
# column, so a database already past v142 needs this line to pass the migrate-time check.
MIGRATIONS.append(("v143_helpdesk_offerings_name_en", """
    ALTER TABLE helpdesk_offerings ADD COLUMN IF NOT EXISTS name_en varchar(256);
"""))


# The storefront stock guard's per-product backorder setting. It used to be read
# from the product's `extra` JSON, which only accepts keys a variant or the
# workspace declares as fields - so on every shop whose activity declares no such
# field the setting could not be saved at all (the product form's save was
# refused with "unknown field"). A real column next to stock_status: every
# workspace has it, whatever activity variant it runs. Additive and idempotent;
# existing rows default to false, and any value an earlier build managed to store
# in extra is carried over.
MIGRATIONS.append(("v144_products_allow_backorder", """
    ALTER TABLE products ADD COLUMN IF NOT EXISTS allow_backorder boolean NOT NULL DEFAULT false;
    UPDATE products SET allow_backorder = true
     WHERE allow_backorder = false
       AND extra IS NOT NULL
       AND lower(COALESCE(extra->>'allow_backorder', '')) IN ('true', 't', '1');
"""))


# A product's category. Until now a product could only be filed under a subcategory, and its
# category was whatever that subcategory belonged to - so a workspace whose catalogue is plain
# categories (six categories, no children: the common first shape, and the shape the rebuild proof
# hit) had no way to file a product at all: the product form's picker was empty and the storefront's
# category filter could never populate. products.category_id makes the category the filing and the
# subcategory a refinement of it. Additive and idempotent; existing rows are backfilled from their
# subcategory, which is exactly what every read already derived, so nothing changes for them.
MIGRATIONS.append(("v145_products_category_id", """
    ALTER TABLE products ADD COLUMN IF NOT EXISTS category_id uuid
        REFERENCES categories(id) ON DELETE SET NULL;
    UPDATE products p SET category_id = s.category_id
      FROM subcategories s
     WHERE s.id = p.subcategory_id AND p.category_id IS NULL;
    CREATE INDEX IF NOT EXISTS ix_products_category_id ON products (category_id);
"""))


# The addresses a product's website page used to answer on (/product/<old>), newest first, so a
# link already out there redirects to the product's current address instead of answering 404
# once the owner sets or changes its address. Additive and idempotent; existing rows start empty.
MIGRATIONS.append(("v146_products_previous_slugs", """
    ALTER TABLE products ADD COLUMN IF NOT EXISTS previous_slugs jsonb NOT NULL DEFAULT '[]'::jsonb;
"""))


# A customer's and a supplier's email and tax registration number: kept by every business moving
# from paper or another system, and read by the Excel import (ADR-019). Additive and idempotent;
# existing rows start empty.
MIGRATIONS.append(("v147_parties_email_tax_id", """
    ALTER TABLE customers ADD COLUMN IF NOT EXISTS email varchar(254);
    ALTER TABLE customers ADD COLUMN IF NOT EXISTS tax_id varchar(64);
    ALTER TABLE suppliers ADD COLUMN IF NOT EXISTS email varchar(254);
    ALTER TABLE suppliers ADD COLUMN IF NOT EXISTS tax_id varchar(64);
"""))


# Each finished Excel import, with what undoing it needs (ADR-019, «تراجع عن الاستيراد»). Additive;
# RLS like every workspace table.
MIGRATIONS.append(("v148_import_batches", """
    CREATE TABLE IF NOT EXISTS import_batches (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
            DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        entity varchar(32) NOT NULL,
        file_name varchar(255),
        mode varchar(8),
        counts jsonb NOT NULL DEFAULT '{}'::jsonb,
        record jsonb NOT NULL DEFAULT '{}'::jsonb,
        status varchar(16) NOT NULL DEFAULT 'done',
        created_by uuid,
        created_by_name varchar(128),
        created_at timestamptz DEFAULT now(),
        undone_at timestamptz,
        undone_by uuid,
        undone_by_name varchar(128)
    );
    ALTER TABLE import_batches ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
    CREATE INDEX IF NOT EXISTS ix_import_batches_tenant_entity ON import_batches (tenant_id, entity, created_at DESC);
    ALTER TABLE import_batches ENABLE ROW LEVEL SECURITY;
    ALTER TABLE import_batches FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON import_batches;
    CREATE POLICY tenant_isolation ON import_batches
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
"""))


# The shop's catalogue for selling online (ADR-020 P2-D1): brands, the product's brand and its own
# previous price, the specs the shop describes products by and each product's values. Additive;
# RLS like every workspace table. product_images already exists and is used from now on.
MIGRATIONS.append(("v149_inventory_brands_specs", """
    CREATE TABLE IF NOT EXISTS brands (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
            DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        name varchar(128) NOT NULL,
        name_en varchar(128),
        created_at timestamptz DEFAULT now()
    );
    CREATE UNIQUE INDEX IF NOT EXISTS uq_brands_tenant_name ON brands (tenant_id, lower(name));
    CREATE TABLE IF NOT EXISTS attribute_defs (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
            DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        key varchar(40) NOT NULL,
        name varchar(64) NOT NULL,
        name_en varchar(64),
        unit varchar(16),
        on_card boolean NOT NULL DEFAULT false,
        position integer NOT NULL DEFAULT 0,
        created_at timestamptz DEFAULT now(),
        CONSTRAINT uq_attribute_defs_key UNIQUE (tenant_id, key)
    );
    CREATE TABLE IF NOT EXISTS product_attributes (
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
            DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        product_id uuid NOT NULL REFERENCES products(id) ON DELETE CASCADE,
        attribute_id uuid NOT NULL REFERENCES attribute_defs(id) ON DELETE CASCADE,
        value varchar(120) NOT NULL,
        value_en varchar(120),
        PRIMARY KEY (product_id, attribute_id)
    );
    CREATE INDEX IF NOT EXISTS ix_product_attributes_attribute_id ON product_attributes (attribute_id);
    CREATE INDEX IF NOT EXISTS ix_product_attributes_tenant_id ON product_attributes (tenant_id);
    ALTER TABLE products ADD COLUMN IF NOT EXISTS brand_id uuid REFERENCES brands(id) ON DELETE SET NULL;
    ALTER TABLE products ADD COLUMN IF NOT EXISTS compare_at_price numeric(12,2);
    CREATE INDEX IF NOT EXISTS ix_products_brand_id ON products (brand_id);
    DO $$ DECLARE t text; BEGIN
      FOREACH t IN ARRAY ARRAY['brands', 'attribute_defs', 'product_attributes'] LOOP
        EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
        EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
        EXECUTE format($p$CREATE POLICY tenant_isolation ON %I
            USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')$p$, t);
      END LOOP;
    END $$;
"""))


# Delivery zones and their fees (ADR-020 P2-D4): what the checkout offers and charges, and the zone
# an order was placed for. Additive; a workspace with no zone keeps its checkout as it was.
MIGRATIONS.append(("v150_site_delivery_zones", """
    CREATE TABLE IF NOT EXISTS site_delivery_zones (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
            DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        name varchar(128) NOT NULL,
        name_en varchar(128),
        fee numeric(12,2) NOT NULL DEFAULT 0 CHECK (fee >= 0),
        free_above numeric(12,2) CHECK (free_above IS NULL OR free_above > 0),
        active boolean NOT NULL DEFAULT true,
        position integer NOT NULL DEFAULT 0,
        created_at timestamptz DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS ix_site_delivery_zones_tenant ON site_delivery_zones (tenant_id, position);
    ALTER TABLE site_delivery_zones ENABLE ROW LEVEL SECURITY;
    ALTER TABLE site_delivery_zones FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON site_delivery_zones;
    CREATE POLICY tenant_isolation ON site_delivery_zones
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    ALTER TABLE storefront_orders ADD COLUMN IF NOT EXISTS zone_id uuid;
    ALTER TABLE storefront_orders ADD COLUMN IF NOT EXISTS zone_name varchar(128);
"""))


# Delivery time per zone and the zone's English name on the order (sf2 trial): how many days a
# delivery to the zone takes (both empty: not said), and the zone's English name as it was when the
# order was placed, so an English confirmation and «اللي وصلك» name it in English. Additive.
MIGRATIONS.append(("v151_site_delivery_days", """
    ALTER TABLE site_delivery_zones ADD COLUMN IF NOT EXISTS days_min smallint
        CHECK (days_min IS NULL OR days_min BETWEEN 0 AND 60);
    ALTER TABLE site_delivery_zones ADD COLUMN IF NOT EXISTS days_max smallint
        CHECK (days_max IS NULL OR days_max BETWEEN 0 AND 60);
    ALTER TABLE storefront_orders ADD COLUMN IF NOT EXISTS zone_name_en varchar(128);
"""))

# A product's own warranty line on its website page (sf2 trial gap c), over the shop's line.
MIGRATIONS.append(("v152_product_warranty", """
    ALTER TABLE products ADD COLUMN IF NOT EXISTS warranty varchar(160);
    ALTER TABLE products ADD COLUMN IF NOT EXISTS warranty_en varchar(160);
"""))


# One typed field system (ERP-GAPS G4, PLAN E1-04): the records the site and service modules keep
# get an `extra` column for their fields, and every field a variant marks searchable gets an
# expression index named ix_<table>_extra_<key> (tests/test_record_fields.py checks each one).
# Additive; pg_trgm (v102) gives the scientific name's contains-search an index when present.
MIGRATIONS.append(("v153_record_fields", """
    ALTER TABLE site_maintenance_requests ADD COLUMN IF NOT EXISTS extra jsonb NOT NULL DEFAULT '{}'::jsonb;
    ALTER TABLE helpdesk_enquiries ADD COLUMN IF NOT EXISTS extra jsonb NOT NULL DEFAULT '{}'::jsonb;
    ALTER TABLE storefront_orders ADD COLUMN IF NOT EXISTS extra jsonb NOT NULL DEFAULT '{}'::jsonb;
    ALTER TABLE site_customers ADD COLUMN IF NOT EXISTS extra jsonb NOT NULL DEFAULT '{}'::jsonb;
    CREATE INDEX IF NOT EXISTS ix_products_extra_scale_code ON products (tenant_id, (extra ->> 'scale_code'));
    CREATE INDEX IF NOT EXISTS ix_products_extra_scientific_name ON products (tenant_id, lower(extra ->> 'scientific_name'));
    DO $$
    BEGIN
        IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm') THEN
            CREATE INDEX IF NOT EXISTS ix_products_extra_scientific_name_trgm
                ON products USING gin ((extra ->> 'scientific_name') gin_trgm_ops);
        END IF;
    END $$;
"""))


# Schema-2 site documents (ADR-021 D2, D6): a site_pages row is a page, a template (the page of one
# system route) or a group (header, phone, footer, overlays). Templates and groups have no address,
# so the slug is only a page's; one template and one group of each name per workspace. Existing
# rows are pages. Additive.
MIGRATIONS.append(("v154_site_document_kinds", """
    ALTER TABLE site_pages ADD COLUMN IF NOT EXISTS kind varchar(16) NOT NULL DEFAULT 'page';
    ALTER TABLE site_pages ADD COLUMN IF NOT EXISTS template varchar(32);
    ALTER TABLE site_pages ALTER COLUMN slug DROP NOT NULL;
    ALTER TABLE site_pages DROP CONSTRAINT IF EXISTS ck_site_pages_kind;
    ALTER TABLE site_pages ADD CONSTRAINT ck_site_pages_kind CHECK (
        (kind = 'page' AND template IS NULL AND slug IS NOT NULL)
        OR (kind IN ('template', 'group') AND template IS NOT NULL AND slug IS NULL AND NOT is_home));
    CREATE UNIQUE INDEX IF NOT EXISTS uq_site_pages_template
        ON site_pages (tenant_id, kind, template) WHERE kind <> 'page';
"""))

# The site document (ADR-021 D7): theme, identity, languages, analytics ids, shell defaults and
# menus, drafted and published like the pages as one site_pages row of kind 'site' per workspace,
# so it shares their revisions, draft snapshots and the one-transaction publish. Additive.
MIGRATIONS.append(("v155_site_document", """
    ALTER TABLE site_pages DROP CONSTRAINT IF EXISTS ck_site_pages_kind;
    ALTER TABLE site_pages ADD CONSTRAINT ck_site_pages_kind CHECK (
        (kind = 'page' AND template IS NULL AND slug IS NOT NULL)
        OR (kind IN ('template', 'group') AND template IS NOT NULL AND slug IS NULL AND NOT is_home)
        OR (kind = 'site' AND template IS NULL AND slug IS NULL AND NOT is_home));
    CREATE UNIQUE INDEX IF NOT EXISTS uq_site_pages_site ON site_pages (tenant_id) WHERE kind = 'site';
"""))

# Website orders, exact and tenant-safe (E1-01; ERP-GAPS G2, SYSTEM-REVIEW R8).
# - Money from double precision to numeric(14,2) and quantities to numeric(12,3): a float holds about
#   15 significant digits, so x::numeric keeps those and round() drops the binary noise below the
#   cent (0.30000000000000004 -> 0.30); no stored amount changes by a cent or more.
# - Lines get their order's workspace and both tables RLS like every workspace table.
# - A code is unique in its workspace. Random codes repeated before this: the first order (by time)
#   keeps its code, later ones get "-2", "-3"… (the ERP shows the new code; journal memos keep the old).
# - Every order gets a 128-bit token for its public links; rows inserted without one get it from
#   the column default. payment_status takes four values (anything else was never written by the
#   live checkout and becomes 'unpaid').
# Idempotent: it also runs on tables create_all made from the new models (CI, local stacks).
MIGRATIONS.append(("v156_site_orders_exact", """
    ALTER TABLE storefront_orders
        ALTER COLUMN subtotal TYPE numeric(14,2) USING round(subtotal::numeric, 2),
        ALTER COLUMN delivery_fee TYPE numeric(14,2) USING round(delivery_fee::numeric, 2),
        ALTER COLUMN discount_amount TYPE numeric(14,2) USING round(discount_amount::numeric, 2),
        ALTER COLUMN total_amount TYPE numeric(14,2) USING round(total_amount::numeric, 2),
        ALTER COLUMN subtotal SET DEFAULT 0,
        ALTER COLUMN delivery_fee SET DEFAULT 0,
        ALTER COLUMN discount_amount SET DEFAULT 0,
        ALTER COLUMN total_amount SET DEFAULT 0;
    ALTER TABLE storefront_order_items
        ALTER COLUMN unit_price TYPE numeric(14,2) USING round(unit_price::numeric, 2),
        ALTER COLUMN unit_cost TYPE numeric(14,2) USING round(unit_cost::numeric, 2),
        ALTER COLUMN total_price TYPE numeric(14,2) USING round(total_price::numeric, 2),
        ALTER COLUMN quantity TYPE numeric(12,3) USING round(quantity::numeric, 3);
    ALTER TABLE IF EXISTS storefront_configs
        ALTER COLUMN delivery_fee TYPE numeric(14,2) USING round(delivery_fee::numeric, 2),
        ALTER COLUMN free_delivery_above TYPE numeric(14,2) USING round(free_delivery_above::numeric, 2),
        ALTER COLUMN min_order_amount TYPE numeric(14,2) USING round(min_order_amount::numeric, 2);
    ALTER TABLE IF EXISTS storefront_coupons
        ALTER COLUMN discount_percent TYPE numeric(5,2) USING round(discount_percent::numeric, 2),
        ALTER COLUMN discount_amount TYPE numeric(14,2) USING round(discount_amount::numeric, 2),
        ALTER COLUMN min_order_amount TYPE numeric(14,2) USING round(min_order_amount::numeric, 2);

    ALTER TABLE storefront_order_items ADD COLUMN IF NOT EXISTS tenant_id uuid REFERENCES tenants(id) ON DELETE CASCADE;
    UPDATE storefront_order_items i SET tenant_id = o.tenant_id FROM storefront_orders o
        WHERE o.id = i.order_id AND i.tenant_id IS DISTINCT FROM o.tenant_id;
    ALTER TABLE storefront_order_items
        ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        ALTER COLUMN tenant_id SET NOT NULL;
    CREATE INDEX IF NOT EXISTS ix_storefront_order_items_tenant_id ON storefront_order_items (tenant_id);
    ALTER TABLE storefront_orders
        ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
    ALTER TABLE storefront_orders ENABLE ROW LEVEL SECURITY;
    ALTER TABLE storefront_orders FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON storefront_orders;
    CREATE POLICY tenant_isolation ON storefront_orders
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    ALTER TABLE storefront_order_items ENABLE ROW LEVEL SECURITY;
    ALTER TABLE storefront_order_items FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON storefront_order_items;
    CREATE POLICY tenant_isolation ON storefront_order_items
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');

    WITH repeated AS (
        SELECT id, row_number() OVER (PARTITION BY tenant_id, order_number ORDER BY created_at, id) AS n
        FROM storefront_orders
    )
    UPDATE storefront_orders o SET order_number = o.order_number || '-' || r.n
        FROM repeated r WHERE r.id = o.id AND r.n > 1;
    -- A converted cart names its order by code, and the cart cookie opens that order's confirmation.
    -- Where a code repeated, the cart follows the order it became: the checkout converts the cart and
    -- inserts the order in one transaction, so the cart's updated_at is that order's created_at. A
    -- cart no single order matches forgets the code, so it never opens another visitor's order.
    WITH followed AS (
        SELECT c.id, (
            SELECT CASE WHEN count(*) = 1 THEN min(o.order_number) END FROM storefront_orders o
            WHERE o.tenant_id = c.tenant_id AND o.created_at = c.updated_at
              AND (o.order_number = c.order_number
                   OR (left(o.order_number, length(c.order_number) + 1) = c.order_number || '-'
                       AND substring(o.order_number from length(c.order_number) + 2) ~ '^[0-9]+$'))
        ) AS code
        FROM site_carts c
        WHERE c.order_number IS NOT NULL AND EXISTS (
            SELECT 1 FROM storefront_orders r
            WHERE r.tenant_id = c.tenant_id
              AND left(r.order_number, length(c.order_number) + 1) = c.order_number || '-'
              AND substring(r.order_number from length(c.order_number) + 2) ~ '^[0-9]+$')
    )
    UPDATE site_carts c SET order_number = f.code FROM followed f
        WHERE f.id = c.id AND c.order_number IS DISTINCT FROM f.code;
    CREATE UNIQUE INDEX IF NOT EXISTS uq_storefront_orders_tenant_code ON storefront_orders (tenant_id, order_number);

    ALTER TABLE storefront_orders ADD COLUMN IF NOT EXISTS access_token varchar(64);
    UPDATE storefront_orders SET access_token = md5(gen_random_uuid()::text || gen_random_uuid()::text)
        WHERE access_token IS NULL;
    ALTER TABLE storefront_orders
        ALTER COLUMN access_token SET DEFAULT md5(gen_random_uuid()::text || gen_random_uuid()::text),
        ALTER COLUMN access_token SET NOT NULL;

    UPDATE storefront_orders SET payment_status = 'unpaid'
        WHERE payment_status IS NULL OR payment_status NOT IN ('unpaid', 'awaiting_payment', 'paid', 'refunded');
    ALTER TABLE storefront_orders
        ALTER COLUMN payment_status SET DEFAULT 'unpaid',
        ALTER COLUMN payment_status SET NOT NULL;
    DO $$ BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'storefront_orders'::regclass
                       AND conname = 'ck_storefront_orders_payment_status') THEN
            ALTER TABLE storefront_orders ADD CONSTRAINT ck_storefront_orders_payment_status
                CHECK (payment_status IN ('unpaid', 'awaiting_payment', 'paid', 'refunded'));
        END IF;
    END $$;
"""))

MIGRATIONS.append(("v160_product_lead_days", """
    -- How long a product sold without stock takes to get ready, in days (from-to): the shop's
    -- delivery window for it is this plus the zone's days. Both NULL: not said, so the shop
    -- promises no day for it and confirms by phone.
    ALTER TABLE products ADD COLUMN IF NOT EXISTS lead_days_min smallint
        CHECK (lead_days_min IS NULL OR lead_days_min BETWEEN 0 AND 90);
    ALTER TABLE products ADD COLUMN IF NOT EXISTS lead_days_max smallint
        CHECK (lead_days_max IS NULL OR lead_days_max BETWEEN 0 AND 90);
"""))

# Shared notifications are read and removed per user: a notification with no user_id is the whole
# workspace's, and its read flag lived on that one row, so one user's "read", "read all" or delete
# changed it for everyone. Each user's state of a shared notification is a row here (read, hidden).
# The row's old is_read stays as "read by everyone before this change". Matches the model
# (NotificationUserState): no tenant_id default, the same indexes.
MIGRATIONS.append(("v161_notification_user_states", """
    CREATE TABLE IF NOT EXISTS notification_user_states (
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        notification_id uuid NOT NULL REFERENCES notifications(id) ON DELETE CASCADE,
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        read_at timestamptz,
        hidden_at timestamptz,
        PRIMARY KEY (notification_id, user_id)
    );
    CREATE INDEX IF NOT EXISTS ix_notification_user_states_tenant_id ON notification_user_states (tenant_id);
    CREATE INDEX IF NOT EXISTS ix_notification_user_states_user_id ON notification_user_states (user_id);
    ALTER TABLE notification_user_states ENABLE ROW LEVEL SECURITY;
    ALTER TABLE notification_user_states FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON notification_user_states;
    CREATE POLICY tenant_isolation ON notification_user_states
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
"""))

# The workspace's country (E1-03, ADR-021 D14, ERP-GAPS G1): every workspace is in Egypt until it
# says otherwise; its profile is app/platform/settings/countries/<country>.json. A delivery zone may
# be one of the country's regions (Egypt's governorates) by the profile's id. Additive.
MIGRATIONS.append(("v157_workspace_country", """
    ALTER TABLE tenants ADD COLUMN IF NOT EXISTS country varchar(2) NOT NULL DEFAULT 'eg';
    DO $$ BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'tenants'::regclass
                       AND conname = 'ck_tenants_country') THEN
            ALTER TABLE tenants ADD CONSTRAINT ck_tenants_country CHECK (country ~ '^[a-z]{2}$');
        END IF;
    END $$;
    ALTER TABLE site_delivery_zones ADD COLUMN IF NOT EXISTS region varchar(16);
"""))

# Stages (ERP-GAPS G3, app/framework/stages.py): a workspace's changes to its activity's stages
# (renamed, hidden, seen by customers) and every move of a record between stages, with who, when
# and the notes. Additive; RLS like every workspace table. Website orders keep their status ids.
# One shape however the tables were made (M0-03): a new install, a local stack and CI make them from
# the models first, so the CREATE TABLE below is skipped there; the ALTERs and indexes after each
# table give those the same defaults (raw SQL inserts rely on tenant_id's) and the models' indexes.
MIGRATIONS.append(("v158_record_stages", """
    CREATE TABLE IF NOT EXISTS workspace_stages (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
            DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        record varchar(32) NOT NULL,
        stage_id varchar(32) NOT NULL,
        name varchar(64),
        name_en varchar(64),
        hidden boolean NOT NULL DEFAULT false,
        customer_sees boolean,
        updated_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT uq_workspace_stages_stage UNIQUE (tenant_id, record, stage_id)
    );
    ALTER TABLE workspace_stages ALTER COLUMN id SET DEFAULT gen_random_uuid();
    ALTER TABLE workspace_stages ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
    CREATE INDEX IF NOT EXISTS ix_workspace_stages_tenant_id ON workspace_stages (tenant_id);
    ALTER TABLE workspace_stages ENABLE ROW LEVEL SECURITY;
    ALTER TABLE workspace_stages FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON workspace_stages;
    CREATE POLICY tenant_isolation ON workspace_stages
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    CREATE TABLE IF NOT EXISTS record_stage_events (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
            DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        record varchar(32) NOT NULL,
        record_id uuid NOT NULL,
        from_stage varchar(32),
        to_stage varchar(32) NOT NULL,
        user_id uuid,
        user_name varchar(128),
        public_note text,
        internal_note text,
        created_at timestamptz NOT NULL DEFAULT now()
    );
    ALTER TABLE record_stage_events ALTER COLUMN id SET DEFAULT gen_random_uuid();
    ALTER TABLE record_stage_events ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
    CREATE INDEX IF NOT EXISTS ix_record_stage_events_tenant_id ON record_stage_events (tenant_id);
    CREATE INDEX IF NOT EXISTS ix_record_stage_events_record ON record_stage_events (tenant_id, record, record_id, created_at);
    ALTER TABLE record_stage_events ENABLE ROW LEVEL SECURITY;
    ALTER TABLE record_stage_events FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON record_stage_events;
    CREATE POLICY tenant_isolation ON record_stage_events
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
"""))

# Website permissions by area (ERP-GAPS G6, PLAN E1-02): `site.manage` is split into site.design,
# site.orders, site.customers, site.messages and site.settings. Every role (and legacy user list)
# that held it holds all five, so nobody loses access; the owner then narrows a role in Roles.
MIGRATIONS.append(("v159_site_permissions", """
    UPDATE sys_roles
       SET grants = (SELECT jsonb_agg(DISTINCT g ORDER BY g)
                       FROM jsonb_array_elements_text((grants - 'site.manage')
                            || '["site.design", "site.orders", "site.customers", "site.messages", "site.settings"]'::jsonb) g)
     WHERE grants @> '["site.manage"]'::jsonb;
    UPDATE users
       SET permissions = (SELECT jsonb_agg(DISTINCT g ORDER BY g)
                            FROM jsonb_array_elements_text((permissions - 'site.manage')
                                 || '["site.design", "site.orders", "site.customers", "site.messages", "site.settings"]'::jsonb) g)
     WHERE jsonb_typeof(permissions) = 'array' AND permissions @> '["site.manage"]'::jsonb;
"""))

# Changing an owner's email (security, 2026-12-25): the new address is pending until its code
# proves it, and the verified address it replaces can undo the change once (owner_mail). Matches
# the model (OwnerEmailChange): the same defaults, NOT NULLs and owner_id index.
MIGRATIONS.append(("v166_owner_email_changes", """
    CREATE TABLE IF NOT EXISTS owner_email_changes (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        owner_id uuid NOT NULL REFERENCES owner_accounts(id) ON DELETE CASCADE,
        old_email varchar(254),
        new_email varchar(254) NOT NULL,
        requested_at timestamptz NOT NULL DEFAULT now(),
        verified_at timestamptz,
        cancelled_at timestamptz,
        undone_at timestamptz
    );
    CREATE INDEX IF NOT EXISTS ix_owner_email_changes_owner_id ON owner_email_changes (owner_id);
"""))

# English fields on the records sites show (E1-06, ERP-GAPS G5): categories and subcategories get an
# English name, products an English description (both descriptions hold plain text or sanitized
# HTML, app/framework/rich_text.py), and Help Desk services an English description. Empty means the
# English page shows the Arabic (ADR-021 D11). A site order's line keeps the product's English name
# beside its name, as the order keeps its zone's (zone_name_en). Additive.
MIGRATIONS.append(("v158_english_fields", """
    ALTER TABLE categories ADD COLUMN IF NOT EXISTS name_en varchar(128);
    ALTER TABLE subcategories ADD COLUMN IF NOT EXISTS name_en varchar(128);
    ALTER TABLE products ADD COLUMN IF NOT EXISTS description_en text;
    ALTER TABLE helpdesk_offerings ADD COLUMN IF NOT EXISTS description_en text NOT NULL DEFAULT '';
    ALTER TABLE storefront_order_items ADD COLUMN IF NOT EXISTS product_name_en varchar(255);
"""))

MIGRATIONS.append(("v168_site_cart_checkout_draft", """
    -- What the visitor last typed into the checkout when the order was refused (a phone the
    -- country profile does not take, no address, a zone that went away), so the form comes back
    -- filled: name, phone, address, notes and the delivery choice, nothing else (sf7 trial). It is
    -- personal data, so it lives briefly (app/platform/site/checkout_draft.py): read once by the
    -- browser holding the cart's cookie and cleared as it is read, cleared when the order is
    -- placed, never shown after 30 minutes, and cleared by the nightly job after that.
    -- Out of order against v162-v164 (held by batch B): the runner applies by id in list order.
    ALTER TABLE site_carts ADD COLUMN IF NOT EXISTS checkout_draft jsonb;
    ALTER TABLE site_carts ADD COLUMN IF NOT EXISTS checkout_draft_at timestamptz;
"""))

# The shop's visitor tables as their migrations (v127 site_carts, v131-v134 site_customer_*) and
# models together describe them, on every database (M0-03). A new install, a local stack or CI made
# them from the models before those migrations ran, so they had no default for id, tenant_id and the
# rest, and the raw SQL that relies on them failed there: adding to the cart and a visitor's sign-in
# code (found by E1-A). The server got the migrations' tables, without the models' NOT NULL on
# created_at and their indexes. Each statement is a no-op where the database already has it; a busy
# table fails the release within 3 s instead of queueing the shop's requests.
MIGRATIONS.append(("v162_site_visitor_tables", """
    SET LOCAL lock_timeout = '3s';
    ALTER TABLE site_carts ALTER COLUMN id SET DEFAULT gen_random_uuid(),
        ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        ALTER COLUMN status SET DEFAULT 'open',
        ALTER COLUMN updated_at SET DEFAULT now(),
        ALTER COLUMN created_at SET DEFAULT now();
    UPDATE site_carts SET created_at = COALESCE(updated_at, now()) WHERE created_at IS NULL;
    ALTER TABLE site_carts ALTER COLUMN created_at SET NOT NULL;
    CREATE INDEX IF NOT EXISTS ix_site_carts_tenant_id ON site_carts (tenant_id);
    CREATE INDEX IF NOT EXISTS ix_site_carts_token_hash ON site_carts (token_hash);
    ALTER TABLE site_customers ALTER COLUMN id SET DEFAULT gen_random_uuid(),
        ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        ALTER COLUMN updated_at SET DEFAULT now(),
        ALTER COLUMN created_at SET DEFAULT now();
    UPDATE site_customers SET created_at = COALESCE(updated_at, now()) WHERE created_at IS NULL;
    ALTER TABLE site_customers ALTER COLUMN created_at SET NOT NULL;
    CREATE INDEX IF NOT EXISTS ix_site_customers_tenant_id ON site_customers (tenant_id);
    CREATE INDEX IF NOT EXISTS ix_site_customers_phone_e164 ON site_customers (phone_e164);
    ALTER TABLE site_customer_codes ALTER COLUMN id SET DEFAULT gen_random_uuid(),
        ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        ALTER COLUMN attempts SET DEFAULT 0,
        ALTER COLUMN sent_via SET DEFAULT 'merchant_visible',
        ALTER COLUMN created_at SET DEFAULT now();
    UPDATE site_customer_codes SET created_at = now() WHERE created_at IS NULL;
    ALTER TABLE site_customer_codes ALTER COLUMN created_at SET NOT NULL;
    CREATE INDEX IF NOT EXISTS ix_site_customer_codes_tenant_id ON site_customer_codes (tenant_id);
    CREATE INDEX IF NOT EXISTS ix_site_customer_codes_phone_e164 ON site_customer_codes (phone_e164);
    ALTER TABLE site_customer_sessions ALTER COLUMN id SET DEFAULT gen_random_uuid(),
        ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        ALTER COLUMN created_at SET DEFAULT now();
    UPDATE site_customer_sessions SET created_at = now() WHERE created_at IS NULL;
    ALTER TABLE site_customer_sessions ALTER COLUMN created_at SET NOT NULL;
    CREATE INDEX IF NOT EXISTS ix_site_customer_sessions_tenant_id ON site_customer_sessions (tenant_id);
    CREATE INDEX IF NOT EXISTS ix_site_customer_sessions_customer_id ON site_customer_sessions (customer_id);
    ALTER TABLE site_customer_addresses ALTER COLUMN id SET DEFAULT gen_random_uuid(),
        ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        ALTER COLUMN label SET DEFAULT '',
        ALTER COLUMN is_default SET DEFAULT false,
        ALTER COLUMN created_at SET DEFAULT now();
    UPDATE site_customer_addresses SET created_at = now() WHERE created_at IS NULL;
    ALTER TABLE site_customer_addresses ALTER COLUMN created_at SET NOT NULL;
    CREATE INDEX IF NOT EXISTS ix_site_customer_addresses_tenant_id ON site_customer_addresses (tenant_id);
    CREATE INDEX IF NOT EXISTS ix_site_customer_addresses_customer_id ON site_customer_addresses (customer_id);
    ALTER TABLE site_customer_wishlist_items ALTER COLUMN id SET DEFAULT gen_random_uuid(),
        ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        ALTER COLUMN created_at SET DEFAULT now();
    UPDATE site_customer_wishlist_items SET created_at = now() WHERE created_at IS NULL;
    ALTER TABLE site_customer_wishlist_items ALTER COLUMN created_at SET NOT NULL;
    CREATE INDEX IF NOT EXISTS ix_site_customer_wishlist_items_tenant_id ON site_customer_wishlist_items (tenant_id);
    CREATE INDEX IF NOT EXISTS ix_site_customer_wishlist_items_customer_id ON site_customer_wishlist_items (customer_id);
"""))

# Every database ends with the same schema, however its tables were made (M0-03). A new install, a
# local stack and CI create the tables from the models before the migrations run, so there a
# migration's CREATE TABLE IF NOT EXISTS is skipped; the server migrates before it boots, so there
# the table is the migration's. The two shapes differed on about 600 points (app.db.schema_diff,
# run by scripts/check_migrations.py). This brings either shape to one:
#   - defaults: the migrations'. Types: timestamptz, text, jsonb (the migrations'), and
#     sale_payments.amount numeric(14,2) (the model's: wider, so no rewrite).
#   - A NOT NULL only the models declared is dropped: the server never had it, and adding it there
#     could fail on existing rows (docs/DATABASE_DESIGN.md, follow-up).
#   - The models' indexes are created where missing; the hlt_* indexes on id (a copy of the primary
#     key, now gone from the models) are dropped.
#   - Checks and foreign keys are added where missing: NOT VALID first, validated only when no
#     existing row breaks them, so old data never fails a release (the constraint still holds for
#     new rows). wallet_transactions.wallet_id keeps the server's rule: no cascade.
# Every step acts only where the database differs, so a table already in shape is not locked, and a
# lock that does not come within 3 s fails the release instead of queueing requests behind it.
MIGRATIONS.append(("v163_schema_convergence", """
    SET LOCAL lock_timeout = '3s';
    SET LOCAL TimeZone = 'UTC';  -- timestamp -> timestamptz reads the values as UTC, with no rewrite
    CREATE OR REPLACE FUNCTION pg_temp.attr(tc text) RETURNS pg_attribute LANGUAGE sql AS $f$
        SELECT a.* FROM pg_attribute a WHERE a.attrelid = to_regclass(format('public.%I', split_part(tc, '.', 1)))
            AND a.attname = split_part(tc, '.', 2) AND a.attnum > 0 AND NOT a.attisdropped
    $f$;
    CREATE OR REPLACE FUNCTION pg_temp.add_column(tc text, def text) RETURNS void LANGUAGE plpgsql AS $f$
    BEGIN
        IF (pg_temp.attr(tc)).attrelid IS NULL AND to_regclass(format('public.%I', split_part(tc, '.', 1))) IS NOT NULL THEN
            EXECUTE format('ALTER TABLE public.%I ADD COLUMN %I %s', split_part(tc, '.', 1), split_part(tc, '.', 2), def);
        END IF;
    END $f$;
    CREATE OR REPLACE FUNCTION pg_temp.retype(typ text, cols text[]) RETURNS void LANGUAGE plpgsql AS $f$
    DECLARE tc text; a pg_attribute;
    BEGIN
        FOREACH tc IN ARRAY cols LOOP
            a := pg_temp.attr(tc);
            CONTINUE WHEN a.attrelid IS NULL OR format_type(a.atttypid, a.atttypmod) = typ;
            EXECUTE format('ALTER TABLE %s ALTER COLUMN %I TYPE %s USING %I::%s', a.attrelid::regclass, a.attname, typ, a.attname, typ);
        END LOOP;
    END $f$;
    CREATE OR REPLACE FUNCTION pg_temp.set_default(d text, cols text[]) RETURNS void LANGUAGE plpgsql AS $f$
    DECLARE tc text; a pg_attribute;
    BEGIN
        FOREACH tc IN ARRAY cols LOOP
            a := pg_temp.attr(tc);
            CONTINUE WHEN a.attrelid IS NULL OR d IS NOT DISTINCT FROM
                (SELECT pg_get_expr(adbin, adrelid) FROM pg_attrdef WHERE adrelid = a.attrelid AND adnum = a.attnum);
            EXECUTE format('ALTER TABLE %s ALTER COLUMN %I SET DEFAULT %s', a.attrelid::regclass, a.attname, d);
        END LOOP;
    END $f$;
    CREATE OR REPLACE FUNCTION pg_temp.drop_not_null(cols text[]) RETURNS void LANGUAGE plpgsql AS $f$
    DECLARE tc text; a pg_attribute;
    BEGIN
        FOREACH tc IN ARRAY cols LOOP
            a := pg_temp.attr(tc);
            CONTINUE WHEN a.attrelid IS NULL OR NOT a.attnotnull;
            EXECUTE format('ALTER TABLE %s ALTER COLUMN %I DROP NOT NULL', a.attrelid::regclass, a.attname);
        END LOOP;
    END $f$;
    CREATE OR REPLACE FUNCTION pg_temp.add_index(name text, def text) RETURNS void LANGUAGE plpgsql AS $f$
    DECLARE rel regclass := to_regclass(substring(def from ' ON (public\\.\\w+) '));
    BEGIN  -- unless the table has an index with this definition, under any name
        IF rel IS NOT NULL AND to_regclass(format('public.%I', name)) IS NULL AND NOT EXISTS (
                SELECT 1 FROM pg_index WHERE indrelid = rel AND regexp_replace(pg_get_indexdef(indexrelid),
                    ' INDEX \\S+ ON ', ' INDEX ON ') = regexp_replace(def, ' INDEX \\S+ ON ', ' INDEX ON ')) THEN
            EXECUTE def;
        END IF;
    END $f$;
    CREATE OR REPLACE FUNCTION pg_temp.index_columns(cols text[]) RETURNS void LANGUAGE plpgsql AS $f$
    DECLARE tc text;
    BEGIN
        FOREACH tc IN ARRAY cols LOOP  -- 'table.column' -> ix_table_column, as the models name it
            PERFORM pg_temp.add_index('ix_' || replace(tc, '.', '_'), format('CREATE INDEX %I ON public.%I USING btree (%I)',
                'ix_' || replace(tc, '.', '_'), split_part(tc, '.', 1), split_part(tc, '.', 2)));
        END LOOP;
    END $f$;
    CREATE OR REPLACE FUNCTION pg_temp.add_constraint(t text, n text, d text) RETURNS void LANGUAGE plpgsql AS $f$
    DECLARE rel regclass := to_regclass(format('public.%I', t)); fk text[]; dirty boolean;
    BEGIN
        IF rel IS NULL OR EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = rel
                                  AND (conname = n OR pg_get_constraintdef(oid) IN (d, d || ' NOT VALID'))) THEN
            RETURN;
        END IF;
        IF d LIKE 'UNIQUE %' THEN
            EXECUTE format('ALTER TABLE %s ADD CONSTRAINT %I %s', rel, n, d);
            RETURN;
        END IF;
        EXECUTE format('ALTER TABLE %s ADD CONSTRAINT %I %s NOT VALID', rel, n, d);
        IF d LIKE 'CHECK %' THEN
            EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s WHERE NOT %s)', rel, substr(d, 7)) INTO dirty;
        ELSE
            fk := regexp_match(d, '^FOREIGN KEY \\((\\w+)\\) REFERENCES (\\w+)\\((\\w+)\\)');
            EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s c WHERE c.%I IS NOT NULL AND NOT EXISTS '
                           '(SELECT 1 FROM public.%I r WHERE r.%I = c.%I))', rel, fk[1], fk[2], fk[3], fk[1]) INTO dirty;
        END IF;
        IF dirty THEN
            RAISE NOTICE '% on %: existing rows break it, so it stays NOT VALID (new rows must keep it)', n, t;
        ELSE
            EXECUTE format('ALTER TABLE %s VALIDATE CONSTRAINT %I', rel, n);
        END IF;
    END $f$;
    CREATE OR REPLACE FUNCTION pg_temp.drop_constraint(t text, d text) RETURNS void LANGUAGE plpgsql AS $f$
    DECLARE k record;
    BEGIN
        FOR k IN SELECT conname FROM pg_constraint
                 WHERE conrelid = to_regclass(format('public.%I', t)) AND pg_get_constraintdef(oid) = d LOOP
            EXECUTE format('ALTER TABLE public.%I DROP CONSTRAINT %I', t, k.conname);
        END LOOP;
    END $f$;

    SELECT pg_temp.add_column('collection_items.created_at', 'timestamptz NOT NULL DEFAULT now()');
    SELECT pg_temp.add_column('product_collections.updated_at', 'timestamptz NOT NULL DEFAULT now()');
    SELECT pg_temp.add_column('sale_payments.created_at', 'timestamptz NOT NULL DEFAULT now()');
    SELECT pg_temp.retype('jsonb', ARRAY[
        'hlt_facilities.operating_hours']);
    SELECT pg_temp.retype('numeric(14,2)', ARRAY[
        'sale_payments.amount']);
    SELECT pg_temp.retype('text', ARRAY[
        'hr_payroll_periods.month', 'hr_payroll_periods.status', 'product_barcodes.barcode',
        'sale_payments.method', 'subscriptions.contact_phone', 'subscriptions.plan',
        'subscriptions.status', 'supplier_prices.currency', 'supplier_prices.notes',
        'tenants.plan', 'tenants.scale', 'tenants.storefront_slug', 'wallet_transactions.note',
        'wallet_transactions.tx_type']);
    SELECT pg_temp.retype('timestamp with time zone', ARRAY[
        'hlt_alerts.created_at', 'hlt_appointments.created_at',
        'hlt_clinical_encounters.created_at', 'hlt_clinical_encounters.signed_at',
        'hlt_daily_metrics.created_at', 'hlt_departments.created_at',
        'hlt_emergency_admissions.arrived_at', 'hlt_facilities.created_at',
        'hlt_facilities.updated_at', 'hlt_inpatient_admissions.admission_date',
        'hlt_inpatient_admissions.discharge_date', 'hlt_insurance_claims.created_at',
        'hlt_lab_specimens.completed_at', 'hlt_lab_specimens.created_at',
        'hlt_mar_records.administered_at', 'hlt_medical_staff.created_at',
        'hlt_patient_invoices.created_at', 'hlt_patient_vitals.recorded_at',
        'hlt_patients.created_at', 'hlt_patients.updated_at', 'hlt_portal_requests.created_at',
        'hlt_prescription_dispense.dispensed_at', 'hlt_radiology_orders.created_at',
        'hlt_surgical_cases.created_at', 'hlt_teleconsultations.created_at',
        'hlt_teleconsultations.scheduled_at']);
    SELECT pg_temp.set_default($d$gen_random_uuid()$d$, ARRAY[
        'acc_accounts.id', 'acc_draft_lines.id', 'acc_drafts.id', 'acc_entries.id', 'acc_lines.id',
        'acc_money_accounts.id', 'acc_settings.id', 'attribute_defs.id', 'batches_lot_movements.id',
        'batches_lots.id', 'brands.id', 'import_batches.id', 'licences.id', 'module_retention.id',
        'module_reviews.id', 'org_positions.id', 'owner_accounts.id',
        'patient_access_assignments.id', 'payment_transactions.id', 'platform_layout_overrides.id',
        'purchase_receipt_items.id', 'purchase_receipts.id', 'purchase_return_items.id',
        'purchase_returns.id', 'site_delivery_zones.id', 'site_form_submissions.id',
        'site_maintenance_lookups.id', 'site_maintenance_requests.id',
        'site_page_draft_snapshots.id', 'site_page_revisions.id', 'site_pages.id',
        'site_settings.id', 'sys_permissions.id', 'sys_role_permissions.id', 'sys_roles.id',
        'temporary_access_grants.id', 'user_access_audits.id', 'user_facility_assignments.id',
        'user_permission_overrides.id', 'user_positions.id', 'user_role_assignments.id',
        'workspace_branding_profiles.id', 'workspace_fields.id', 'workspace_file_blobs.id',
        'workspace_files.id', 'workspace_layouts.id']);
    SELECT pg_temp.set_default($d$(NULLIF(current_setting('app.tenant_id'::text, true), ''::text))::uuid$d$, ARRAY[
        'acc_accounts.tenant_id', 'acc_draft_lines.tenant_id', 'acc_drafts.tenant_id',
        'acc_entries.tenant_id', 'acc_lines.tenant_id', 'acc_money_accounts.tenant_id',
        'acc_settings.tenant_id', 'attribute_defs.tenant_id', 'batches_lot_movements.tenant_id',
        'batches_lots.tenant_id', 'brands.tenant_id', 'community_modules.tenant_id',
        'community_webhook_deliveries.tenant_id', 'customer_adjustments.tenant_id',
        'doc_counters.tenant_id', 'ext_records.tenant_id', 'helpdesk_enquiries.tenant_id',
        'idempotency_keys.tenant_id', 'module_retention.tenant_id', 'product_attributes.tenant_id',
        'purchase_receipt_items.tenant_id', 'purchase_receipts.tenant_id',
        'purchase_return_items.tenant_id', 'purchase_returns.tenant_id',
        'site_delivery_zones.tenant_id', 'site_form_submissions.tenant_id',
        'site_maintenance_lookups.tenant_id', 'site_maintenance_requests.tenant_id',
        'site_page_draft_snapshots.tenant_id', 'site_page_revisions.tenant_id',
        'site_pages.tenant_id', 'site_settings.tenant_id', 'workspace_branding_profiles.tenant_id',
        'workspace_fields.tenant_id', 'workspace_file_blobs.tenant_id', 'workspace_files.tenant_id',
        'workspace_layouts.tenant_id', 'workspace_themes.tenant_id']);
    SELECT pg_temp.set_default($d$0$d$, ARRAY[
        'acc_lines.credit', 'acc_lines.debit', 'clinic_insurance_claims.approved_amount',
        'clinic_insurance_claims.claimed_amount', 'clinic_insurance_claims.copay_percent',
        'clinic_invoices.copay_percent', 'clinic_invoices.insurance_amount',
        'clinic_invoices.paid_amount', 'clinic_invoices.patient_amount', 'clinic_invoices.total',
        'hlt_daily_metrics.admissions_count', 'hlt_daily_metrics.average_wait_minutes',
        'hlt_daily_metrics.discharges_count', 'hlt_daily_metrics.total_visits',
        'hlt_medical_items.stock_qty', 'hlt_pharmacy_formulary.stock_qty',
        'payment_transactions.amount_cents', 'purchase_returns.refund_amount',
        'purchase_returns.total', 'site_delivery_zones.fee', 'site_maintenance_requests.step',
        'stock_balances.qty', 'storage_usage.total_bytes', 'workspace_fields.position',
        'workspace_files.size']);
    SELECT pg_temp.set_default($d$now()$d$, ARRAY[
        'hlt_alerts.created_at', 'hlt_appointments.created_at',
        'hlt_clinical_encounters.created_at', 'hlt_daily_metrics.created_at',
        'hlt_departments.created_at', 'hlt_emergency_admissions.arrived_at',
        'hlt_facilities.created_at', 'hlt_facilities.updated_at',
        'hlt_inpatient_admissions.admission_date', 'hlt_insurance_claims.created_at',
        'hlt_lab_specimens.created_at', 'hlt_mar_records.administered_at',
        'hlt_medical_staff.created_at', 'hlt_patient_invoices.created_at',
        'hlt_patient_vitals.recorded_at', 'hlt_patients.created_at', 'hlt_patients.updated_at',
        'hlt_portal_requests.created_at', 'hlt_prescription_dispense.dispensed_at',
        'hlt_radiology_orders.created_at', 'hlt_surgical_cases.created_at',
        'hlt_teleconsultations.created_at', 'site_maintenance_requests.updated_at',
        'temporary_access_grants.starts_at']);
    SELECT pg_temp.set_default($d$0.0$d$, ARRAY[
        'hlt_cost_centers.actual_spent', 'hlt_cost_centers.budget',
        'hlt_daily_metrics.bed_occupancy_rate', 'hlt_hospital_beds.daily_rate',
        'hlt_insurance_claims.approved_amount', 'hlt_insurance_claims.claimed_amount',
        'hlt_lab_catalog.price', 'hlt_medical_items.cost_price',
        'hlt_medical_staff.commission_rate', 'hlt_medical_staff.consultation_fee',
        'hlt_patient_invoices.insurance_share', 'hlt_patient_invoices.paid_amount',
        'hlt_patient_invoices.patient_share', 'hlt_patient_invoices.total_amount',
        'hlt_pharmacy_formulary.unit_price', 'hotel_banquet_events.deposit_amount',
        'hotel_banquet_events.total_amount']);
    SELECT pg_temp.set_default($d$false$d$, ARRAY[
        'hlt_alerts.is_read', 'hlt_lab_specimens.is_abnormal', 'hlt_lab_specimens.is_critical',
        'hlt_patients.is_merged', 'hlt_pharmacy_formulary.is_controlled',
        'hlt_surgical_cases.who_checklist_completed', 'product_barcodes.is_primary',
        'sys_permissions.is_clinical', 'sys_roles.is_clinical', 'sys_roles.is_system',
        'temporary_access_grants.is_revoked', 'user_access_audits.is_clinical',
        'user_facility_assignments.can_switch_facility']);
    SELECT pg_temp.set_default($d$true$d$, ARRAY[
        'hlt_departments.is_active', 'hlt_facilities.is_active', 'hlt_hospital_wards.is_active',
        'hlt_medical_staff.is_active', 'hlt_patient_allergies.is_active',
        'org_positions.is_active', 'patient_access_assignments.is_active',
        'user_facility_assignments.is_primary', 'user_positions.is_primary',
        'user_role_assignments.is_active']);
    SELECT pg_temp.set_default($d$'{}'::jsonb$d$, ARRAY[
        'ext_records.data', 'payment_transactions.raw', 'storage_usage.by_module',
        'user_access_audits.details', 'workspace_fields.definition', 'workspace_layouts.layout']);
    SELECT pg_temp.set_default($d$'scheduled'::character varying$d$, ARRAY[
        'hlt_appointments.status', 'hlt_radiology_orders.status', 'hlt_surgical_cases.status']);
    SELECT pg_temp.set_default($d$'submitted'::character varying$d$, ARRAY[
        'clinic_insurance_claims.status', 'hlt_insurance_claims.status',
        'hlt_portal_requests.status']);
    SELECT pg_temp.set_default($d$''::character varying$d$, ARRAY[
        'platform_layout_overrides.role_code']);
    SELECT pg_temp.set_default($d$''::text$d$, ARRAY[
        'clinic_insurance_claims.notes', 'site_maintenance_requests.fault']);
    SELECT pg_temp.set_default($d$'[]'::jsonb$d$, ARRAY[
        'clinic_invoices.charges', 'temporary_access_grants.granted_permissions']);
    SELECT pg_temp.set_default($d$'draft'::character varying$d$, ARRAY[
        'hlt_clinical_encounters.status', 'site_pages.status']);
    SELECT pg_temp.set_default($d$'normal'::character varying$d$, ARRAY[
        'hlt_alerts.priority', 'sys_permissions.data_sensitivity']);
    SELECT pg_temp.set_default($d$(gen_random_uuid())::text$d$, ARRAY[
        'clinic_insurance_claims.id', 'clinic_invoices.id']);
    SELECT pg_temp.set_default($d$'procedure'::character varying$d$, ARRAY['clinic_consent_forms.kind']);
    SELECT pg_temp.set_default($d$'self'::character varying$d$, ARRAY['clinic_consent_forms.signer_relation']);
    SELECT pg_temp.set_default($d$'other'::character varying$d$, ARRAY['clinic_images.modality']);
    SELECT pg_temp.set_default($d$'N/A'::character varying$d$, ARRAY['clinic_insurance_claims.policy_no']);
    SELECT pg_temp.set_default($d$'cash'::character varying$d$, ARRAY['clinic_invoices.payment_method']);
    SELECT pg_temp.set_default($d$'pending'::character varying$d$, ARRAY['clinic_invoices.status']);
    SELECT pg_temp.set_default($d$'consultation'::character varying$d$, ARRAY['hlt_appointments.service_type']);
    SELECT pg_temp.set_default($d$'operational'::character varying$d$, ARRAY['hlt_biomedical_devices.status']);
    SELECT pg_temp.set_default($d$'active'::character varying$d$, ARRAY['hlt_clinical_credentials.status']);
    SELECT pg_temp.set_default($d$'cost_center'::character varying$d$, ARRAY['hlt_cost_centers.center_type']);
    SELECT pg_temp.set_default($d$'outpatient'::character varying$d$, ARRAY['hlt_departments.dept_type']);
    SELECT pg_temp.set_default($d$'walk_in'::character varying$d$, ARRAY['hlt_emergency_admissions.arrival_mode']);
    SELECT pg_temp.set_default($d$'triaged'::character varying$d$, ARRAY['hlt_emergency_admissions.status']);
    SELECT pg_temp.set_default($d$3$d$, ARRAY['hlt_emergency_admissions.triage_level']);
    SELECT pg_temp.set_default($d$'SAR'::character varying$d$, ARRAY['hlt_facilities.currency']);
    SELECT pg_temp.set_default($d$'clinic'::character varying$d$, ARRAY['hlt_facilities.facility_type']);
    SELECT pg_temp.set_default($d$'standard'::character varying$d$, ARRAY['hlt_hospital_beds.bed_type']);
    SELECT pg_temp.set_default($d$'available'::character varying$d$, ARRAY['hlt_hospital_beds.status']);
    SELECT pg_temp.set_default($d$'general'::character varying$d$, ARRAY['hlt_hospital_wards.ward_type']);
    SELECT pg_temp.set_default($d$'admitted'::character varying$d$, ARRAY['hlt_inpatient_admissions.status']);
    SELECT pg_temp.set_default($d$'biochemistry'::character varying$d$, ARRAY['hlt_lab_catalog.category']);
    SELECT pg_temp.set_default($d$'blood'::character varying$d$, ARRAY['hlt_lab_catalog.sample_type']);
    SELECT pg_temp.set_default($d$'collected'::character varying$d$, ARRAY['hlt_lab_specimens.status']);
    SELECT pg_temp.set_default($d$'oral'::character varying$d$, ARRAY['hlt_mar_records.route']);
    SELECT pg_temp.set_default($d$'given'::character varying$d$, ARRAY['hlt_mar_records.status']);
    SELECT pg_temp.set_default($d$'consumable'::character varying$d$, ARRAY['hlt_medical_items.category']);
    SELECT pg_temp.set_default($d$10$d$, ARRAY['hlt_medical_items.min_alert_qty']);
    SELECT pg_temp.set_default($d$'piece'::character varying$d$, ARRAY['hlt_medical_items.unit']);
    SELECT pg_temp.set_default($d$'physician'::character varying$d$, ARRAY['hlt_medical_staff.staff_type']);
    SELECT pg_temp.set_default($d$'medication'::character varying$d$, ARRAY['hlt_patient_allergies.allergy_type']);
    SELECT pg_temp.set_default($d$'moderate'::character varying$d$, ARRAY['hlt_patient_allergies.severity']);
    SELECT pg_temp.set_default($d$'unpaid'::character varying$d$, ARRAY['hlt_patient_invoices.payment_status']);
    SELECT pg_temp.set_default($d$'unknown'::character varying$d$, ARRAY['hlt_patients.gender']);
    SELECT pg_temp.set_default($d$'tablet'::character varying$d$, ARRAY['hlt_pharmacy_formulary.dosage_form']);
    SELECT pg_temp.set_default($d$1$d$, ARRAY['hlt_prescription_dispense.quantity']);
    SELECT pg_temp.set_default($d$'waiting'::character varying$d$, ARRAY['hlt_teleconsultations.status']);
    SELECT pg_temp.set_default($d$100$d$, ARRAY['hotel_banquet_events.guest_count']);
    SELECT pg_temp.set_default($d$'confirmed'::character varying$d$, ARRAY['hotel_banquet_events.status']);
    SELECT pg_temp.set_default($d$'draft'::text$d$, ARRAY['hr_payroll_periods.status']);
    SELECT pg_temp.set_default($d$'approved'::character varying$d$, ARRAY['module_reviews.decision']);
    SELECT pg_temp.set_default($d$'full'::character varying$d$, ARRAY['patient_access_assignments.access_level']);
    SELECT pg_temp.set_default($d$'primary_physician'::character varying$d$, ARRAY['patient_access_assignments.assignment_type']);
    SELECT pg_temp.set_default($d$'EGP'::character varying$d$, ARRAY['payment_transactions.currency']);
    SELECT pg_temp.set_default($d$'requested'::text$d$, ARRAY['subscriptions.status']);
    SELECT pg_temp.set_default($d$'EGP'::text$d$, ARRAY['supplier_prices.currency']);
    SELECT pg_temp.set_default($d$'trial'::text$d$, ARRAY['tenants.plan']);
    SELECT pg_temp.set_default($d$'medium'::text$d$, ARRAY['tenants.scale']);
    SELECT pg_temp.set_default($d$'plumbing'::text$d$, ARRAY['tenants.sector']);
    SELECT pg_temp.set_default($d$'employee'::character varying$d$, ARRAY['user_access_audits.account_type']);
    SELECT pg_temp.set_default($d$'granted'::character varying$d$, ARRAY['user_access_audits.decision']);
    SELECT pg_temp.set_default($d$CURRENT_DATE$d$, ARRAY['user_positions.start_date']);
    SELECT pg_temp.set_default($d$'untracked'::text$d$, ARRAY['warehouse_product_status.status']);
    SELECT pg_temp.drop_not_null(ARRAY[
        'attribute_defs.created_at', 'batches_lot_movements.created_at', 'batches_lots.created_at',
        'batches_lots.received_at', 'brands.created_at', 'community_modules.installed_at',
        'community_modules.updated_at', 'community_webhook_deliveries.created_at',
        'community_webhook_deliveries.next_attempt_at', 'developer_cli_tokens.created_at',
        'developer_keys.created_at', 'developer_team_members.created_at',
        'developer_teams.created_at', 'developer_users.created_at', 'doc_counters.updated_at',
        'ext_records.created_at', 'ext_records.updated_at', 'helpdesk_enquiries.created_at',
        'hotel_banquet_events.deposit_amount', 'hotel_banquet_events.guest_count',
        'hotel_banquet_events.status', 'hotel_banquet_events.total_amount',
        'hr_payroll_periods.created_at', 'hr_payroll_periods.updated_at', 'hr_sync_log.added',
        'hr_sync_log.fetched', 'hr_sync_log.synced_at', 'hr_sync_log.updated',
        'import_batches.created_at', 'installations.first_seen_at', 'installations.last_seen_at',
        'licences.created_at', 'licences.updated_at', 'module_retention.removed_at',
        'org_positions.is_active', 'owner_accounts.created_at',
        'patient_access_assignments.access_level', 'patient_access_assignments.assignment_type',
        'patient_access_assignments.is_active', 'payment_transactions.created_at',
        'product_barcodes.created_at', 'product_collections.created_at',
        'product_collections.is_active', 'product_collections.retail_price',
        'product_collections.wholesale_price', 'schema_migrations.applied_at',
        'site_delivery_zones.created_at', 'site_form_submissions.created_at',
        'site_maintenance_lookups.created_at', 'site_maintenance_requests.created_at',
        'site_page_draft_snapshots.created_at', 'site_page_revisions.created_at',
        'site_pages.created_at', 'site_settings.created_at', 'stock_balances.updated_at',
        'storage_usage.measured_at', 'supplier_prices.created_at', 'supplier_prices.currency',
        'supplier_prices.is_active', 'supplier_prices.min_qty', 'supplier_prices.updated_at',
        'sys_permissions.data_sensitivity', 'sys_permissions.is_clinical', 'sys_roles.is_clinical',
        'sys_roles.is_system', 'temporary_access_grants.is_revoked',
        'temporary_access_grants.starts_at', 'user_access_audits.account_type',
        'user_access_audits.decision', 'user_access_audits.details',
        'user_access_audits.is_clinical', 'user_facility_assignments.can_switch_facility',
        'user_facility_assignments.is_primary', 'user_positions.is_primary',
        'user_role_assignments.is_active', 'wallet_transactions.created_at',
        'workspace_branding_profiles.created_at', 'workspace_fields.created_at',
        'workspace_file_blobs.created_at', 'workspace_files.created_at',
        'workspace_themes.installed_at']);
    DROP INDEX IF EXISTS
        ix_hlt_alerts_id, ix_hlt_appointments_id, ix_hlt_biomedical_devices_id,
        ix_hlt_clinical_credentials_id, ix_hlt_clinical_encounters_id,
        ix_hlt_cost_centers_id, ix_hlt_daily_metrics_id, ix_hlt_departments_id,
        ix_hlt_emergency_admissions_id, ix_hlt_facilities_id, ix_hlt_hospital_beds_id,
        ix_hlt_hospital_wards_id, ix_hlt_inpatient_admissions_id, ix_hlt_insurance_claims_id,
        ix_hlt_lab_catalog_id, ix_hlt_lab_specimens_id, ix_hlt_mar_records_id,
        ix_hlt_medical_items_id, ix_hlt_medical_staff_id, ix_hlt_patient_allergies_id,
        ix_hlt_patient_invoices_id, ix_hlt_patient_vitals_id, ix_hlt_patients_id,
        ix_hlt_pharmacy_formulary_id, ix_hlt_portal_requests_id,
        ix_hlt_prescription_dispense_id, ix_hlt_radiology_orders_id,
        ix_hlt_surgical_cases_id, ix_hlt_teleconsultations_id;
    SELECT pg_temp.index_columns(ARRAY[
        'attribute_defs.tenant_id', 'brands.tenant_id', 'clinic_insurance_claims.claim_ref',
        'clinic_insurance_claims.invoice_id', 'clinic_insurance_claims.patient_id',
        'clinic_insurance_claims.tenant_id', 'clinic_invoices.appointment_id',
        'clinic_invoices.invoice_ref', 'clinic_invoices.patient_id', 'clinic_invoices.tenant_id',
        'community_webhook_deliveries.tenant_id', 'ext_records.tenant_id',
        'helpdesk_enquiries.tenant_id', 'hlt_alerts.tenant_id', 'hlt_appointments.appointment_date',
        'hlt_appointments.appointment_number', 'hlt_appointments.doctor_id',
        'hlt_appointments.patient_id', 'hlt_appointments.tenant_id',
        'hlt_biomedical_devices.asset_tag', 'hlt_biomedical_devices.tenant_id',
        'hlt_clinical_credentials.staff_id', 'hlt_clinical_credentials.tenant_id',
        'hlt_clinical_encounters.doctor_id', 'hlt_clinical_encounters.encounter_number',
        'hlt_clinical_encounters.patient_id', 'hlt_clinical_encounters.tenant_id',
        'hlt_cost_centers.tenant_id', 'hlt_daily_metrics.metric_date',
        'hlt_daily_metrics.tenant_id', 'hlt_departments.facility_id', 'hlt_departments.tenant_id',
        'hlt_emergency_admissions.case_number', 'hlt_emergency_admissions.patient_id',
        'hlt_emergency_admissions.tenant_id', 'hlt_facilities.code', 'hlt_facilities.tenant_id',
        'hlt_hospital_beds.tenant_id', 'hlt_hospital_beds.ward_id', 'hlt_hospital_wards.tenant_id',
        'hlt_inpatient_admissions.admission_number', 'hlt_inpatient_admissions.patient_id',
        'hlt_inpatient_admissions.tenant_id', 'hlt_insurance_claims.claim_number',
        'hlt_insurance_claims.patient_id', 'hlt_insurance_claims.tenant_id',
        'hlt_lab_catalog.tenant_id', 'hlt_lab_specimens.barcode', 'hlt_lab_specimens.patient_id',
        'hlt_lab_specimens.tenant_id', 'hlt_mar_records.patient_id', 'hlt_mar_records.tenant_id',
        'hlt_medical_items.tenant_id', 'hlt_medical_staff.tenant_id',
        'hlt_patient_allergies.patient_id', 'hlt_patient_allergies.tenant_id',
        'hlt_patient_invoices.invoice_number', 'hlt_patient_invoices.patient_id',
        'hlt_patient_invoices.tenant_id', 'hlt_patient_vitals.patient_id',
        'hlt_patient_vitals.tenant_id', 'hlt_patients.mrn', 'hlt_patients.national_id',
        'hlt_patients.phone', 'hlt_patients.tenant_id', 'hlt_pharmacy_formulary.tenant_id',
        'hlt_portal_requests.patient_id', 'hlt_portal_requests.tenant_id',
        'hlt_prescription_dispense.patient_id', 'hlt_prescription_dispense.tenant_id',
        'hlt_radiology_orders.order_number', 'hlt_radiology_orders.patient_id',
        'hlt_radiology_orders.tenant_id', 'hlt_surgical_cases.case_number',
        'hlt_surgical_cases.patient_id', 'hlt_surgical_cases.tenant_id',
        'hlt_teleconsultations.patient_id', 'hlt_teleconsultations.session_id',
        'hlt_teleconsultations.tenant_id', 'hotel_banquet_events.booking_ref',
        'hotel_banquet_events.client_name', 'hotel_banquet_events.hall_name',
        'import_batches.tenant_id', 'site_delivery_zones.tenant_id',
        'site_form_submissions.page_id', 'site_form_submissions.tenant_id',
        'site_maintenance_lookups.tenant_id', 'site_maintenance_lookups.token_hash',
        'site_maintenance_requests.tenant_id', 'site_maintenance_requests.tracking_code',
        'site_page_draft_snapshots.page_id', 'site_page_draft_snapshots.tenant_id',
        'site_page_revisions.page_id', 'site_page_revisions.tenant_id', 'site_pages.tenant_id',
        'site_settings.tenant_id', 'subscriptions.tenant_id']);
    SELECT pg_temp.add_index('idx_access_audit_created', $i$CREATE INDEX idx_access_audit_created ON public.user_access_audits USING btree (created_at)$i$);
    SELECT pg_temp.add_index('idx_access_audit_resource', $i$CREATE INDEX idx_access_audit_resource ON public.user_access_audits USING btree (resource_type, resource_id)$i$);
    SELECT pg_temp.add_index('idx_access_audit_user', $i$CREATE INDEX idx_access_audit_user ON public.user_access_audits USING btree (user_id)$i$);
    SELECT pg_temp.add_index('idx_pt_access_patient', $i$CREATE INDEX idx_pt_access_patient ON public.patient_access_assignments USING btree (patient_id)$i$);
    SELECT pg_temp.add_index('idx_pt_access_user', $i$CREATE INDEX idx_pt_access_user ON public.patient_access_assignments USING btree (user_id)$i$);
    SELECT pg_temp.add_index('idx_sys_roles_tenant', $i$CREATE INDEX idx_sys_roles_tenant ON public.sys_roles USING btree (tenant_id)$i$);
    SELECT pg_temp.add_index('idx_user_facility_assign_user', $i$CREATE INDEX idx_user_facility_assign_user ON public.user_facility_assignments USING btree (user_id)$i$);
    SELECT pg_temp.add_index('idx_user_positions_user', $i$CREATE INDEX idx_user_positions_user ON public.user_positions USING btree (user_id)$i$);
    SELECT pg_temp.add_index('idx_user_role_assign_role', $i$CREATE INDEX idx_user_role_assign_role ON public.user_role_assignments USING btree (role_id)$i$);
    SELECT pg_temp.add_index('idx_user_role_assign_user', $i$CREATE INDEX idx_user_role_assign_user ON public.user_role_assignments USING btree (user_id)$i$);
    SELECT pg_temp.add_index('ux_sys_roles_code_any_tenant', $i$CREATE UNIQUE INDEX ux_sys_roles_code_any_tenant ON public.sys_roles USING btree (code, COALESCE(tenant_id, '00000000-0000-0000-0000-000000000000'::uuid))$i$);
    SELECT pg_temp.add_constraint(t, t || '_tenant_id_fkey', 'FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE')
    FROM unnest(ARRAY[
        'clinic_insurance_claims', 'clinic_invoices', 'hlt_alerts', 'hlt_appointments',
        'hlt_biomedical_devices', 'hlt_clinical_credentials', 'hlt_clinical_encounters',
        'hlt_cost_centers', 'hlt_daily_metrics', 'hlt_departments', 'hlt_emergency_admissions',
        'hlt_facilities', 'hlt_hospital_beds', 'hlt_hospital_wards', 'hlt_inpatient_admissions',
        'hlt_insurance_claims', 'hlt_lab_catalog', 'hlt_lab_specimens', 'hlt_mar_records',
        'hlt_medical_items', 'hlt_medical_staff', 'hlt_patient_allergies', 'hlt_patient_invoices',
        'hlt_patient_vitals', 'hlt_patients', 'hlt_pharmacy_formulary', 'hlt_portal_requests',
        'hlt_prescription_dispense', 'hlt_radiology_orders', 'hlt_surgical_cases',
        'hlt_teleconsultations', 'hotel_banquet_events', 'storage_usage', 'user_access_audits']) AS t;
    SELECT pg_temp.add_constraint('acc_accounts', 'acc_accounts_type_check', $c$CHECK (type IN ('asset', 'liability', 'equity', 'income', 'expense'))$c$);
    SELECT pg_temp.add_constraint('acc_lines', 'acc_lines_credit_check', $c$CHECK ((credit >= (0)::numeric))$c$);
    SELECT pg_temp.add_constraint('acc_lines', 'acc_lines_debit_check', $c$CHECK ((debit >= (0)::numeric))$c$);
    SELECT pg_temp.add_constraint('acc_lines', 'acc_lines_one_side', $c$CHECK ((((debit > (0)::numeric) AND (credit = (0)::numeric)) OR ((credit > (0)::numeric) AND (debit = (0)::numeric))))$c$);
    SELECT pg_temp.add_constraint('acc_lines', 'acc_lines_party_type_check', $c$CHECK (party_type IN ('customer', 'supplier', 'employee'))$c$);
    SELECT pg_temp.add_constraint('acc_money_accounts', 'acc_money_accounts_kind_check', $c$CHECK (kind IN ('safe', 'wallet', 'drawer', 'default_bank'))$c$);
    SELECT pg_temp.add_constraint('clinic_consent_forms', 'clinic_consent_forms_kind_check', $c$CHECK (kind IN ('procedure', 'surgery', 'data_sharing', 'other'))$c$);
    SELECT pg_temp.add_constraint('clinic_doctor_schedules', 'clinic_doctor_schedules_weekday_check', $c$CHECK (((weekday >= 0) AND (weekday <= 6)))$c$);
    SELECT pg_temp.add_constraint('clinic_images', 'clinic_images_modality_check', $c$CHECK (modality IN ('XR', 'US', 'CT', 'MRI', 'other'))$c$);
    SELECT pg_temp.add_constraint('clinic_referrals', 'clinic_referrals_priority_check', $c$CHECK (priority IN ('routine', 'urgent', 'emergency'))$c$);
    SELECT pg_temp.add_constraint('clinic_referrals', 'clinic_referrals_status_check', $c$CHECK (status IN ('pending', 'accepted', 'declined', 'completed'))$c$);
    SELECT pg_temp.add_constraint('hlt_hospital_beds', 'hlt_hospital_beds_ward_id_fkey', $c$FOREIGN KEY (ward_id) REFERENCES hlt_hospital_wards(id) ON DELETE CASCADE$c$);
    SELECT pg_temp.add_constraint('hr_payroll_periods', 'hr_payroll_periods_status_check', $c$CHECK ((status = ANY (ARRAY['draft'::text, 'review'::text, 'approved'::text, 'paid'::text])))$c$);
    SELECT pg_temp.add_constraint('site_delivery_zones', 'site_delivery_zones_days_max_check', $c$CHECK (((days_max IS NULL) OR ((days_max >= 0) AND (days_max <= 60))))$c$);
    SELECT pg_temp.add_constraint('site_delivery_zones', 'site_delivery_zones_days_min_check', $c$CHECK (((days_min IS NULL) OR ((days_min >= 0) AND (days_min <= 60))))$c$);
    SELECT pg_temp.add_constraint('site_delivery_zones', 'site_delivery_zones_fee_check', $c$CHECK ((fee >= (0)::numeric))$c$);
    SELECT pg_temp.add_constraint('site_delivery_zones', 'site_delivery_zones_free_above_check', $c$CHECK (((free_above IS NULL) OR (free_above > (0)::numeric)))$c$);
    SELECT pg_temp.add_constraint('wallet_transactions', 'wallet_transactions_created_by_fkey', $c$FOREIGN KEY (created_by) REFERENCES users(id)$c$);
    SELECT pg_temp.add_constraint('wallet_transactions', 'wallet_transactions_wallet_id_fkey', $c$FOREIGN KEY (wallet_id) REFERENCES payment_wallets(id)$c$);
    SELECT pg_temp.drop_constraint('wallet_transactions', 'FOREIGN KEY (wallet_id) REFERENCES payment_wallets(id) ON DELETE CASCADE');
    SELECT pg_temp.add_constraint('marketplace_versions', 'marketplace_versions_item_id_version_key', 'UNIQUE (item_id, version)');
    SELECT pg_temp.add_constraint('sys_roles', 'sys_roles_code_tenant_id_key', 'UNIQUE (code, tenant_id)');

    DROP FUNCTION pg_temp.attr, pg_temp.add_column, pg_temp.retype, pg_temp.set_default, pg_temp.drop_not_null,
        pg_temp.index_columns, pg_temp.add_index, pg_temp.add_constraint, pg_temp.drop_constraint;
"""))


# Row-level security on every TenantScoped table, in the state v45 left the tables that existed then:
# enabled, forced, and a tenant_isolation policy (SYSTEM-REVIEW R4). Until this release a cloud boot
# ran create_all after the release's migrations, so a model added without a migration got its table
# at boot with no RLS; production boots never create tables now (app.factory.prepare_tables). The
# list is the TenantScoped tables of this release; later tables get RLS in the migration that makes
# them. CI checks both: from the migrations' text (system/erp/backend/tests/test_rls_by_migration.py)
# and on an upgraded database (scripts/check_migrations.py). Tables with tenant_id that are not TenantScoped
# (platform tables, storefront_configs, storefront_coupons) are not touched. Only what is short is
# altered, a table this database does not have is skipped (a later release may drop one), and a lock
# that does not come within 10 s fails the release rather than queueing the live slot's requests.
# What it changed, table by table, is kept in rls_v164_changes, so that exactly that can be undone if
# production breaks (the break-glass revert, a separate draft pull request).
MIGRATIONS.append(("v164_tenant_scoped_rls", """
    SET LOCAL lock_timeout = '10s';
    DO $$
    DECLARE
        tbl text;
        rel oid;
        enabled boolean;
        forced boolean;
        policy boolean;
    BEGIN
        -- Jobs, platform pages and the panels run without a workspace, as the login role. FORCE
        -- would hide every row of these tables from them unless that role ignores RLS, as the
        -- server's superuser does (deploy/server/compose.yaml). Refuse rather than empty them.
        IF NOT (SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user) THEN
            RAISE EXCEPTION 'v164 refused: the login role % is neither a superuser nor BYPASSRLS, so row-level security would hide these tables from everything that runs without a workspace', current_user
                USING HINT = format('ALTER ROLE %I BYPASSRLS (as a superuser), then migrate again.', current_user);
        END IF;
        CREATE TABLE IF NOT EXISTS rls_v164_changes (
            table_name text PRIMARY KEY,
            enabled boolean NOT NULL,
            forced boolean NOT NULL,
            policy boolean NOT NULL,
            changed_at timestamptz NOT NULL DEFAULT now(),
            reverted_at timestamptz
        );
        COMMENT ON TABLE rls_v164_changes IS 'What v164_tenant_scoped_rls changed: RLS enabled, forced, the tenant_isolation policy created';
        FOREACH tbl IN ARRAY ARRAY[
            'acc_accounts', 'acc_draft_lines', 'acc_drafts', 'acc_entries', 'acc_lines',
            'acc_money_accounts', 'acc_settings', 'accounting_periods', 'agency_capacity_members',
            'agency_projects', 'agency_retainers', 'agency_translation_orders',
            'agr_chemical_spray_logs', 'agr_crop_seasons', 'agr_farm_plots', 'agr_harvest_batches',
            'agr_livestock_animals', 'archived_documents', 'attribute_defs', 'audit_log',
            'batches_lot_movements', 'batches_lots', 'bnk_accounts', 'bnk_compliance_alerts',
            'bnk_loan_applications', 'bnk_transactions', 'brands', 'categories',
            'clinic_access_grants', 'clinic_access_log', 'clinic_appointments', 'clinic_care_team',
            'clinic_consent_forms', 'clinic_departments', 'clinic_doctor_schedules',
            'clinic_encounters', 'clinic_images', 'clinic_inpatient_beds',
            'clinic_insurance_claims', 'clinic_invoices', 'clinic_lab_orders', 'clinic_patients',
            'clinic_prescriptions', 'clinic_referrals', 'clinic_rooms', 'collection_items',
            'community_modules', 'community_webhook_deliveries', 'consulting_engagements',
            'consulting_statutory_deadlines', 'consulting_timesheets', 'cst_boq_items',
            'cst_change_orders', 'cst_heavy_machinery_logs', 'cst_ipc_certificates',
            'cst_letters_of_guarantee', 'cst_projects', 'customer_adjustments', 'customer_payments',
            'customers', 'device_tokens', 'doc_counters', 'drawer_transactions',
            'ecom_abandoned_carts', 'ecom_channel_stores', 'ecom_cod_reconciliations',
            'ecom_order_fulfillments', 'ecom_return_requests', 'employees', 'eng_hse_incidents',
            'eng_permits_to_work', 'eng_power_assets', 'eng_ppa_billings', 'eng_telemetry_logs',
            'ent_concession_orders', 'ent_event_sessions', 'ent_gaming_cards', 'ent_tickets',
            'expense_vendors', 'expenses', 'ext_records', 'financial_categories',
            'fod_batch_orders', 'fod_haccp_logs', 'fod_qa_lab_samples', 'fod_recipe_ingredients',
            'fod_recipes', 'fod_traceability_recalls', 'fsm_equipment_assets', 'fsm_technicians',
            'fsm_van_inventory', 'fsm_work_orders', 'gov_beneficiary_aids',
            'gov_budget_commitments', 'gov_funds', 'gov_public_tenders', 'gym_access_logs',
            'gym_body_assessments', 'gym_group_classes', 'gym_memberships', 'gym_pt_packages',
            'helpdesk_enquiries', 'helpdesk_execution_revisions', 'helpdesk_offerings',
            'hlt_alerts', 'hlt_appointments', 'hlt_biomedical_devices', 'hlt_clinical_credentials',
            'hlt_clinical_encounters', 'hlt_cost_centers', 'hlt_daily_metrics', 'hlt_departments',
            'hlt_emergency_admissions', 'hlt_facilities', 'hlt_hospital_beds', 'hlt_hospital_wards',
            'hlt_inpatient_admissions', 'hlt_insurance_claims', 'hlt_lab_catalog',
            'hlt_lab_specimens', 'hlt_mar_records', 'hlt_medical_items', 'hlt_medical_staff',
            'hlt_patient_allergies', 'hlt_patient_invoices', 'hlt_patient_vitals', 'hlt_patients',
            'hlt_pharmacy_formulary', 'hlt_portal_requests', 'hlt_prescription_dispense',
            'hlt_radiology_orders', 'hlt_surgical_cases', 'hlt_teleconsultations',
            'hotel_banquet_events', 'hotel_folio_items', 'hotel_housekeeping_tasks',
            'hotel_night_audits', 'hotel_reservations', 'hotel_rooms', 'hr_advances',
            'hr_attendance', 'hr_audit_log', 'hr_employees', 'hr_payroll', 'hr_payroll_entries',
            'hr_payroll_periods', 'hr_settings', 'hr_shifts', 'hr_sync_log', 'idempotency_keys',
            'import_batches', 'ins_claims', 'ins_policies', 'ins_reinsurance_treaties',
            'ins_surveys', 'kitchen_tickets', 'law_cases', 'law_conflict_checks', 'law_hearings',
            'law_time_entries', 'law_trust_transactions', 'logistics_cargo_claims',
            'logistics_consignments', 'logistics_drivers', 'logistics_fuel_logs',
            'logistics_route_trips', 'logistics_vehicles', 'mfg_bom_items', 'mfg_boms',
            'mfg_oee_logs', 'mfg_production_orders', 'mfg_quality_inspections',
            'mfg_routing_operations', 'mfg_work_centers', 'module_retention',
            'notification_user_states', 'notifications', 'oil_daily_productions',
            'oil_drilling_reports', 'oil_jv_cash_calls', 'oil_tank_farms', 'oil_wells',
            'patient_access_assignments', 'payment_wallets', 'payroll_entries', 'payroll_periods',
            'pharmacy_batches', 'pharmacy_controlled_logs', 'pharmacy_drugs',
            'pharmacy_prescriptions', 'phm_cip_logs', 'phm_deviations_capa',
            'phm_electronic_batch_records', 'phm_master_formulas', 'phm_qp_releases',
            'phm_stability_studies', 'pos_hardware_profiles', 'prn_finishing_logs',
            'prn_imposition_plans', 'prn_ink_formulas', 'prn_job_dockets', 'prn_press_machines',
            'product_attributes', 'product_barcodes', 'product_collections', 'product_images',
            'products', 'purchase_order_items', 'purchase_orders', 'purchase_price_history',
            'purchase_receipt_items', 'purchase_receipts', 'purchase_return_items',
            'purchase_returns', 'rec_lease_contracts', 'rec_maintenance_tickets', 'rec_pdc_cheques',
            'rec_properties', 'rec_units', 'record_stage_events', 'restaurant_recipe_items',
            'restaurant_recipes', 'restaurant_tables', 'restaurant_waste_logs', 'safe_deposits',
            'safe_transactions', 'safes', 'sale_items', 'sale_payments', 'sales',
            'salon_appointments', 'salon_beauty_formulas', 'salon_services', 'salon_stylists',
            'school_academic_terms', 'school_attendance', 'school_grade_records', 'school_payments',
            'school_students', 'shifts', 'site_carts', 'site_customer_addresses',
            'site_customer_codes', 'site_customer_sessions', 'site_customer_wishlist_items',
            'site_customers', 'site_delivery_zones', 'site_form_submissions',
            'site_maintenance_lookups', 'site_maintenance_requests', 'site_page_draft_snapshots',
            'site_page_revisions', 'site_pages', 'site_settings', 'stock_balances',
            'stock_movements', 'store_settings', 'storefront_order_items', 'storefront_orders',
            'subcategories', 'supplier_prices', 'supplier_transactions', 'suppliers',
            'temporary_access_grants', 'travel_bookings', 'travel_packages', 'travel_passengers',
            'travel_visas', 'user_access_audits', 'user_facility_assignments',
            'user_permission_overrides', 'user_positions', 'user_role_assignments', 'users',
            'wallet_transactions', 'warehouse_product_status', 'warehouses', 'whatsapp_message_log',
            'wholesale_credit_exposures', 'wholesale_distributor_rebates',
            'wholesale_drop_shipments', 'wholesale_landed_costs', 'wholesale_packaging_hierarchy',
            'wholesale_price_lists', 'wholesale_tiered_prices', 'wms_billing_invoices',
            'wms_bin_locations', 'wms_client_accounts', 'wms_cross_dock_orders',
            'wms_inbound_receipts', 'wms_picking_waves', 'workspace_branding_profiles',
            'workspace_fields', 'workspace_file_blobs', 'workspace_files', 'workspace_layouts',
            'workspace_stages', 'workspace_themes'
        ] LOOP
            rel := to_regclass(format('public.%I', tbl));
            CONTINUE WHEN rel IS NULL;
            SELECT NOT relrowsecurity, NOT relforcerowsecurity INTO enabled, forced FROM pg_class WHERE oid = rel;
            policy := NOT EXISTS (SELECT 1 FROM pg_policies
                                  WHERE schemaname = 'public' AND tablename = tbl AND policyname = 'tenant_isolation');
            CONTINUE WHEN NOT (enabled OR forced OR policy);
            INSERT INTO rls_v164_changes (table_name, enabled, forced, policy) VALUES (tbl, enabled, forced, policy)
            ON CONFLICT (table_name) DO UPDATE SET enabled = rls_v164_changes.enabled OR excluded.enabled,
                forced = rls_v164_changes.forced OR excluded.forced, policy = rls_v164_changes.policy OR excluded.policy,
                reverted_at = NULL;
            IF enabled THEN
                EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', tbl);
            END IF;
            IF forced THEN
                EXECUTE format('ALTER TABLE public.%I FORCE ROW LEVEL SECURITY', tbl);
            END IF;
            IF policy THEN
                EXECUTE format('CREATE POLICY tenant_isolation ON public.%I '
                    'USING (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid '
                    'OR current_setting(''app.bypass'', true) = ''on'') '
                    'WITH CHECK (tenant_id = NULLIF(current_setting(''app.tenant_id'', true), '''')::uuid '
                    'OR current_setting(''app.bypass'', true) = ''on'')', tbl);
            END IF;
        END LOOP;
    END $$;
"""))

MIGRATIONS.append(("v171_site_cart_customer", """
    -- Whose cart it is when a signed-in visitor changed it (#521): carts are kept 30 days after
    -- their last change, a signed-in customer's 90 (app/platform/site/cart_retention.py, the
    -- nightly job). NULL is a guest's cart, as every cart before this was. A removed customer
    -- leaves their cart a guest's. No index: the nightly purge reads the whole table once, and
    -- nothing looks carts up by customer.
    ALTER TABLE site_carts ADD COLUMN IF NOT EXISTS customer_id uuid
        REFERENCES site_customers(id) ON DELETE SET NULL;
"""))

# The media pipeline (PLAN M1-08a, SYSTEM-REVIEW R14). `site_media`: an uploaded photo's size as a
# browser draws it, its focal point and its widths in AVIF and WebP (site/images.py, written at
# upload by site/media.py). `site_media_refs`: every uploaded file a page's draft or published tree,
# or the site settings, names, kept by a trigger on every save whichever code writes, so "is this
# image still used" reads an index instead of a LIKE over every document's JSON. The refs of the
# documents already stored are written here. The trigger takes site_pages' and site_settings' lock
# for a moment: a busy table fails the release within 3 s instead of queueing the shop's requests.
# v172: v171 is #532's (merged); v165 (#511) and v167 (#522, #535) are held by open pull requests.
MIGRATIONS.append(("v172_site_media", """
    SET LOCAL lock_timeout = '3s';
    CREATE TABLE IF NOT EXISTS site_media (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        file_id uuid NOT NULL REFERENCES workspace_files(id) ON DELETE CASCADE,
        url varchar(1024) NOT NULL,
        width integer NOT NULL,
        height integer NOT NULL,
        focal_x double precision NOT NULL DEFAULT 0.5,
        focal_y double precision NOT NULL DEFAULT 0.5,
        widths jsonb NOT NULL DEFAULT '[]'::jsonb,
        created_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT uq_site_media_file UNIQUE (tenant_id, file_id),
        CONSTRAINT ck_site_media_size CHECK (width > 0 AND height > 0),
        CONSTRAINT ck_site_media_focal CHECK (focal_x >= 0 AND focal_x <= 1 AND focal_y >= 0 AND focal_y <= 1)
    );
    CREATE INDEX IF NOT EXISTS ix_site_media_tenant_id ON site_media (tenant_id);
    CREATE INDEX IF NOT EXISTS ix_site_media_url ON site_media (tenant_id, url);
    ALTER TABLE site_media ENABLE ROW LEVEL SECURITY;
    ALTER TABLE site_media FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON site_media;
    CREATE POLICY tenant_isolation ON site_media
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');

    CREATE TABLE IF NOT EXISTS site_media_refs (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        page_id uuid REFERENCES site_pages(id) ON DELETE CASCADE,
        settings_id uuid REFERENCES site_settings(id) ON DELETE CASCADE,
        place varchar(16) NOT NULL,
        url varchar(1024) NOT NULL,
        CONSTRAINT ck_site_media_refs_source CHECK ((page_id IS NULL) <> (settings_id IS NULL)),
        CONSTRAINT ck_site_media_refs_place CHECK (place IN ('draft', 'published', 'settings'))
    );
    CREATE INDEX IF NOT EXISTS ix_site_media_refs_tenant_id ON site_media_refs (tenant_id);
    CREATE INDEX IF NOT EXISTS ix_site_media_refs_page_id ON site_media_refs (page_id);
    CREATE INDEX IF NOT EXISTS ix_site_media_refs_settings_id ON site_media_refs (settings_id);
    CREATE INDEX IF NOT EXISTS ix_site_media_refs_url ON site_media_refs (tenant_id, url);
    ALTER TABLE site_media_refs ENABLE ROW LEVEL SECURITY;
    ALTER TABLE site_media_refs FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON site_media_refs;
    CREATE POLICY tenant_isolation ON site_media_refs
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');

    -- Every uploaded file a stored JSON document names, anywhere in it (a media field, a schema-1
    -- block, an <img> inside rich text): the disk and database backends' /uploads/ addresses and
    -- Vercel Blob's, as the files service stores them (app/framework/files.py).
    CREATE OR REPLACE FUNCTION site_media_urls(doc jsonb) RETURNS SETOF text LANGUAGE sql IMMUTABLE AS $f$
        SELECT DISTINCT rtrim(m[1], '._-') FROM regexp_matches(COALESCE(doc::text, ''),
            '(/uploads/[A-Za-z0-9_-][A-Za-z0-9/_.-]*|https://[a-z0-9-]+[.]public[.]blob[.]vercel-storage[.]com/[A-Za-z0-9/_.-]+)',
            'g') AS m
    $f$;
    CREATE OR REPLACE FUNCTION site_media_refs_sync() RETURNS trigger LANGUAGE plpgsql AS $f$
    BEGIN
        IF TG_TABLE_NAME = 'site_settings' THEN
            IF TG_OP = 'INSERT' OR NEW.value IS DISTINCT FROM OLD.value THEN
                DELETE FROM site_media_refs WHERE settings_id = NEW.id;
                INSERT INTO site_media_refs (tenant_id, settings_id, place, url)
                    SELECT NEW.tenant_id, NEW.id, 'settings', u FROM site_media_urls(NEW.value) u;
            END IF;
            RETURN NULL;
        END IF;
        IF TG_OP = 'INSERT' OR NEW.draft_tree IS DISTINCT FROM OLD.draft_tree THEN
            DELETE FROM site_media_refs WHERE page_id = NEW.id AND place = 'draft';
            INSERT INTO site_media_refs (tenant_id, page_id, place, url)
                SELECT NEW.tenant_id, NEW.id, 'draft', u FROM site_media_urls(NEW.draft_tree) u;
        END IF;
        IF TG_OP = 'INSERT' OR NEW.published_tree IS DISTINCT FROM OLD.published_tree THEN
            DELETE FROM site_media_refs WHERE page_id = NEW.id AND place = 'published';
            INSERT INTO site_media_refs (tenant_id, page_id, place, url)
                SELECT NEW.tenant_id, NEW.id, 'published', u FROM site_media_urls(NEW.published_tree) u;
        END IF;
        RETURN NULL;
    END $f$;
    DROP TRIGGER IF EXISTS site_pages_media_refs ON site_pages;
    CREATE TRIGGER site_pages_media_refs AFTER INSERT OR UPDATE OF draft_tree, published_tree ON site_pages
        FOR EACH ROW EXECUTE FUNCTION site_media_refs_sync();
    DROP TRIGGER IF EXISTS site_settings_media_refs ON site_settings;
    CREATE TRIGGER site_settings_media_refs AFTER INSERT OR UPDATE OF value ON site_settings
        FOR EACH ROW EXECUTE FUNCTION site_media_refs_sync();

    DELETE FROM site_media_refs;
    INSERT INTO site_media_refs (tenant_id, page_id, place, url)
        SELECT p.tenant_id, p.id, 'draft', u FROM site_pages p, site_media_urls(p.draft_tree) u;
    INSERT INTO site_media_refs (tenant_id, page_id, place, url)
        SELECT p.tenant_id, p.id, 'published', u FROM site_pages p, site_media_urls(p.published_tree) u;
    INSERT INTO site_media_refs (tenant_id, settings_id, place, url)
        SELECT s.tenant_id, s.id, 'settings', u FROM site_settings s, site_media_urls(s.value) u;
"""))

# The admin panel's second step (E1-12). One row per platform admin with a staff address or an
# authenticator app (app/platform/auth/admin_two_step.py and admin_email.py, raw SQL: no model, so
# this migration alone makes the tables on every install).
# - email: the staff address the sign-in codes go to. Set only by the operator's SQL or by a teammate
#   who confirms with their own app (docs/SECURITY_STANDARDS.md §1a); proven by the first emailed
#   code accepted at sign-in (email_verified_at).
# - secret: the app's key, sealed with its own key (keys.ADMIN_TWO_STEP); NULL until one is issued,
#   which takes a verified emailed code. enabled_at: the app's first code turned it on.
# - recovery_codes: HMACs (keys.ADMIN_RECOVERY).
# admin_email_codes: the emailed codes, as owner_codes keeps owners' (keyed hashes, keys.ADMIN_EMAIL_CODE).
# Platform tables like revoked_tokens: no tenant_id, so no row-level security.
MIGRATIONS.append(("v165_admin_two_step", """
    CREATE TABLE IF NOT EXISTS admin_two_step (
        user_id uuid PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        email varchar(254),
        email_verified_at timestamptz,
        secret text,
        secret_issued_at timestamptz,
        enabled_at timestamptz,
        last_step bigint NOT NULL DEFAULT 0,
        recovery_codes jsonb NOT NULL DEFAULT '[]'::jsonb,
        created_at timestamptz NOT NULL DEFAULT now(),
        CONSTRAINT admin_two_step_enabled_has_secret CHECK (enabled_at IS NULL OR secret IS NOT NULL)
    );
    CREATE TABLE IF NOT EXISTS admin_email_codes (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        purpose varchar(24) NOT NULL,
        email varchar(254) NOT NULL,
        code_hash varchar(64) NOT NULL,
        attempts integer NOT NULL DEFAULT 0,
        expires_at timestamptz NOT NULL,
        used_at timestamptz,
        created_at timestamptz NOT NULL DEFAULT now()
    );
    CREATE INDEX IF NOT EXISTS ix_admin_email_codes_user_purpose ON admin_email_codes (user_id, purpose, created_at);
"""))

# Repair tickets on stages (ERP-GAPS G3/G4): a maintenance request's stage is one of the workspace's
# repair ticket stages (the site's standard set is the old six-step ladder; an activity's site variant
# may ship its own). Existing requests take the stage their step or their cancel names, so none
# reads differently (a step off the ladder read as received, and still does). `step` stays,
# written by the app, for one release. The serial number (or IMEI) the electronics variant declares
# is searchable, so it gets its expression index (tests/test_record_fields.py).
MIGRATIONS.append(("v167_repair_ticket_stages", """
    ALTER TABLE site_maintenance_requests ADD COLUMN IF NOT EXISTS stage varchar(32) NOT NULL DEFAULT 'received';
    UPDATE site_maintenance_requests SET stage = CASE
            WHEN cancelled_at IS NOT NULL THEN 'cancelled'
            WHEN step BETWEEN 0 AND 5
                THEN (ARRAY['received', 'diagnosis', 'waiting_parts', 'repairing', 'ready', 'delivered'])[step + 1]
            ELSE 'received'
        END
        WHERE stage = 'received' AND (cancelled_at IS NOT NULL OR step <> 0);
    CREATE INDEX IF NOT EXISTS ix_site_maintenance_requests_extra_serial
        ON site_maintenance_requests (tenant_id, (extra ->> 'serial'));
"""))

# A category's address on the shop's site (PLAN M1-09c): /category/<address> instead of
# /category/c/<id>. `slug` is its own address (the ERP field comes with PLAN M2-02); without one its
# name is, as for products. `previous_slugs` keeps the addresses it answered on before a rename, so a
# link already out there moves to the current one. Both tables, since a subcategory the owner
# publishes has a page of its own. Additive and idempotent; existing rows start empty.
# v173: free on master and in the open pull requests (v170 is the notifications work, #549/#555).
MIGRATIONS.append(("v173_category_addresses", """
    SET LOCAL lock_timeout = '3s';
    ALTER TABLE categories ADD COLUMN IF NOT EXISTS slug varchar(120);
    ALTER TABLE categories ADD COLUMN IF NOT EXISTS previous_slugs jsonb NOT NULL DEFAULT '[]'::jsonb;
    ALTER TABLE subcategories ADD COLUMN IF NOT EXISTS slug varchar(120);
    ALTER TABLE subcategories ADD COLUMN IF NOT EXISTS previous_slugs jsonb NOT NULL DEFAULT '[]'::jsonb;
    CREATE UNIQUE INDEX IF NOT EXISTS uq_categories_tenant_slug ON categories (tenant_id, lower(slug)) WHERE slug IS NOT NULL;
    CREATE UNIQUE INDEX IF NOT EXISTS uq_subcategories_tenant_slug ON subcategories (tenant_id, lower(slug)) WHERE slug IS NOT NULL;
"""))

# A notification in both languages (E1-06b): Mizan writes each title and body in Arabic and in
# English (app/platform/notifications/write.py), and the ERP shows the screen's language. Nullable:
# the rows written before keep their Arabic only and show as written. The id was reserved, so it
# comes after higher ones; the runner applies by id in list order. A busy table fails the release
# within 3 s instead of queueing the shop's requests.
MIGRATIONS.append(("v170_notification_english", """
    SET LOCAL lock_timeout = '3s';
    ALTER TABLE notifications ADD COLUMN IF NOT EXISTS title_en varchar(256);
    ALTER TABLE notifications ADD COLUMN IF NOT EXISTS body_en text;
"""))

# Repairs become a module of their own (`repairs`, owner's decision 2026-12-27): its table takes the
# module's name with its rows, ids, codes, history and row-level security as they are. The release
# running while this is applied, and the one a rollback goes back to, read and write
# site_maintenance_requests: a view of that name serves them until a later migration drops it (with
# `step` and site_maintenance_lookups). security_invoker: the view reads as whoever asks, so the
# table's row-level security applies to them (without it a view reads as its owner). A new install
# made the models' empty repair_tickets first; the migrations' table takes its place.
# Tokens to a tracking result name the record they open instead of pointing at the module's table;
# the ones of the last weeks are copied, for the site's «اللي وصلك» list.
# The module is on where repairs are used: the repair activities, and any workspace with a ticket or
# a tracking page. There, whoever handled tickets (site.orders) holds the module's permissions.
MIGRATIONS.append(("v169_repairs_module", """
    SET LOCAL lock_timeout = '3s';
    DO $$
    BEGIN
        IF to_regclass('public.repair_tickets') IS NOT NULL THEN
            IF EXISTS (SELECT 1 FROM repair_tickets) THEN
                RAISE EXCEPTION 'repair_tickets already holds rows beside site_maintenance_requests';
            END IF;
            -- CASCADE: also the keys into it of newer models' tables, just made empty beside it; the
            -- migrations of those tables put them back (v178).
            DROP TABLE repair_tickets CASCADE;
        END IF;
    END $$;
    ALTER TABLE site_maintenance_requests RENAME TO repair_tickets;
    ALTER INDEX IF EXISTS site_maintenance_requests_pkey RENAME TO repair_tickets_pkey;
    ALTER INDEX IF EXISTS ux_site_maintenance_tenant_code RENAME TO ux_repair_tickets_tenant_code;
    ALTER INDEX IF EXISTS ix_site_maintenance_tenant_updated RENAME TO ix_repair_tickets_tenant_updated;
    ALTER INDEX IF EXISTS ix_site_maintenance_requests_extra_serial RENAME TO ix_repair_tickets_extra_serial;
    ALTER INDEX IF EXISTS ix_site_maintenance_requests_tenant_id RENAME TO ix_repair_tickets_tenant_id;
    ALTER INDEX IF EXISTS ix_site_maintenance_requests_tracking_code RENAME TO ix_repair_tickets_tracking_code;
    ALTER INDEX IF EXISTS uq_site_maintenance_code RENAME TO uq_repair_tickets_code;
    CREATE INDEX IF NOT EXISTS ix_repair_tickets_extra_serial ON repair_tickets (tenant_id, (extra ->> 'serial'));
    ALTER TABLE repair_tickets ENABLE ROW LEVEL SECURITY;
    ALTER TABLE repair_tickets FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON repair_tickets;
    CREATE POLICY tenant_isolation ON repair_tickets
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    -- v164's record of what it changed follows the table: the revert it is kept for can't alter a view.
    UPDATE rls_v164_changes SET table_name = 'repair_tickets' WHERE table_name = 'site_maintenance_requests';
    CREATE VIEW site_maintenance_requests WITH (security_invoker = true) AS
        SELECT id, tracking_code, customer_name, customer_phone, device_label, fault, step, public_note,
               internal_note, cancelled_at, created_at, updated_at, tenant_id, extra, stage
          FROM repair_tickets;

    CREATE TABLE IF NOT EXISTS site_track_tokens (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        token_hash varchar(64) NOT NULL,
        record varchar(32) NOT NULL,
        record_id uuid NOT NULL,
        expires_at timestamptz NOT NULL,
        used_at timestamptz,
        created_at timestamptz NOT NULL DEFAULT now()
    );
    ALTER TABLE site_track_tokens ALTER COLUMN tenant_id
        SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
    CREATE INDEX IF NOT EXISTS ix_site_track_tokens_tenant_id ON site_track_tokens (tenant_id);
    CREATE UNIQUE INDEX IF NOT EXISTS ux_site_track_tokens_hash ON site_track_tokens (tenant_id, token_hash);
    CREATE INDEX IF NOT EXISTS ix_site_track_tokens_created ON site_track_tokens (tenant_id, record, created_at);
    ALTER TABLE site_track_tokens ENABLE ROW LEVEL SECURITY;
    ALTER TABLE site_track_tokens FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON site_track_tokens;
    CREATE POLICY tenant_isolation ON site_track_tokens
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    INSERT INTO site_track_tokens (id, tenant_id, token_hash, record, record_id, expires_at, used_at, created_at)
        SELECT id, tenant_id, token_hash, 'repair_ticket', request_id, expires_at, used_at, COALESCE(created_at, now())
          FROM site_maintenance_lookups
        ON CONFLICT DO NOTHING;

    UPDATE tenants t SET active_modules = t.active_modules || '["repairs"]'::jsonb
     WHERE jsonb_typeof(t.active_modules) = 'array' AND t.active_modules <> '[]'::jsonb
       AND NOT t.active_modules @> '["repairs"]'::jsonb
       AND (t.sector IN ('electronics', 'maintenance')
            OR EXISTS (SELECT 1 FROM repair_tickets r WHERE r.tenant_id = t.id)
            OR EXISTS (SELECT 1 FROM site_pages p WHERE p.tenant_id = t.id
                       AND (p.published_tree::text LIKE '%"maintenance_track"%' OR p.draft_tree::text LIKE '%"maintenance_track"%')));
    UPDATE sys_roles r
       SET grants = (SELECT jsonb_agg(DISTINCT g ORDER BY g)
                       FROM jsonb_array_elements_text(r.grants || '["repairs:view", "repairs:manage"]'::jsonb) g)
      FROM tenants t
     WHERE t.id = r.tenant_id AND t.active_modules @> '["repairs"]'::jsonb AND r.grants @> '["site.orders"]'::jsonb;
    UPDATE users u
       SET permissions = (SELECT jsonb_agg(DISTINCT g ORDER BY g)
                            FROM jsonb_array_elements_text(u.permissions || '["repairs:view", "repairs:manage"]'::jsonb) g)
      FROM tenants t
     WHERE t.id = u.tenant_id AND t.active_modules @> '["repairs"]'::jsonb
       AND jsonb_typeof(u.permissions) = 'array' AND u.permissions @> '["site.orders"]'::jsonb;
"""))

# Platform staff in a table of their own (ADR-022): the admin panel's people were `users` rows of some
# workspace, deleted with it and changed by its people. Each keeps the id of the row they had, so their
# two-step sign-in, open sessions and the audit log still name them; the password is the same until they
# change it in the panel. Two staff with one username (in two workspaces) get a number after it.
# The old rows are ordinary workspace logins from now on, and their workspaces can be deleted.
# `users.is_superadmin` and the role `superadmin` stay for one release, unread, so that rolling back to the
# release before locks nobody out (while that workspace exists).
MIGRATIONS.append(("v174_platform_staff", """
    SET LOCAL lock_timeout = '3s';
    SELECT set_config('app.bypass', 'on', true);
    CREATE TABLE IF NOT EXISTS platform_staff (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        username varchar(64) NOT NULL,
        full_name varchar(128) NOT NULL,
        password_hash varchar(256) NOT NULL,
        own_password_at timestamptz,
        is_active boolean NOT NULL DEFAULT true,
        tokens_valid_after timestamptz,
        created_at timestamptz NOT NULL DEFAULT now()
    );
    INSERT INTO platform_staff (id, username, full_name, password_hash, is_active, tokens_valid_after, created_at)
        SELECT id, username || CASE WHEN n > 1 THEN '-' || n ELSE '' END, full_name, password_hash, is_active,
               tokens_valid_after, created_at
          FROM (SELECT *, row_number() OVER (PARTITION BY lower(username) ORDER BY created_at, id) AS n
                  FROM users WHERE is_superadmin OR role = 'superadmin') staff
        ON CONFLICT (id) DO NOTHING;
    CREATE UNIQUE INDEX IF NOT EXISTS uq_platform_staff_username ON platform_staff (lower(username));

    DELETE FROM admin_two_step WHERE user_id NOT IN (SELECT id FROM platform_staff);
    ALTER TABLE admin_two_step DROP CONSTRAINT IF EXISTS admin_two_step_user_id_fkey;
    ALTER TABLE admin_two_step ADD CONSTRAINT admin_two_step_user_id_fkey
        FOREIGN KEY (user_id) REFERENCES platform_staff(id) ON DELETE CASCADE;
"""))

# The price of a repair and the customer's answer (`repairs`, step 3). A row per price given: its amount
# never changes, so an answer is to that exact amount, and a new price asks the customer again.
MIGRATIONS.append(("v178_repair_prices", """
    SET LOCAL lock_timeout = '3s';
    CREATE TABLE IF NOT EXISTS repair_prices (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        ticket_id uuid NOT NULL REFERENCES repair_tickets(id) ON DELETE CASCADE,
        number smallint NOT NULL,
        amount numeric(12, 2) NOT NULL,
        currency varchar(3) NOT NULL,
        note text,
        user_id uuid,
        user_name varchar(128),
        created_at timestamptz NOT NULL DEFAULT now(),
        decision varchar(16),
        decided_at timestamptz,
        decided_via varchar(16),
        decided_by uuid,
        decided_by_name varchar(128),
        CONSTRAINT ck_repair_prices_amount CHECK (amount > 0),
        CONSTRAINT ck_repair_prices_decision CHECK (decision IN ('approved', 'declined')),
        CONSTRAINT ck_repair_prices_via CHECK (decided_via IN ('counter', 'phone', 'site')),
        CONSTRAINT ck_repair_prices_answer CHECK ((decision IS NULL) = (decided_at IS NULL) AND (decision IS NULL) = (decided_via IS NULL))
    );
    -- A new install made the model's table first, and lost this key when v169 replaced repair_tickets.
    DO $$
    BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'repair_prices'::regclass
                       AND contype = 'f' AND confrelid = 'repair_tickets'::regclass) THEN
            ALTER TABLE repair_prices ADD CONSTRAINT repair_prices_ticket_id_fkey
                FOREIGN KEY (ticket_id) REFERENCES repair_tickets(id) ON DELETE CASCADE;
        END IF;
    END $$;
    ALTER TABLE repair_prices ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
    CREATE INDEX IF NOT EXISTS ix_repair_prices_tenant_id ON repair_prices (tenant_id);
    CREATE UNIQUE INDEX IF NOT EXISTS ux_repair_prices_ticket_number ON repair_prices (tenant_id, ticket_id, number);
    ALTER TABLE repair_prices ENABLE ROW LEVEL SECURITY;
    ALTER TABLE repair_prices FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON repair_prices;
    CREATE POLICY tenant_isolation ON repair_prices
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
"""))

# #171: a new user had no branch and no screen gave one, so the till and shifts refused them. In a
# workspace with one active branch its people work there; with more, Users now asks which.
MIGRATIONS.append(("v180_only_branch", """
    INSERT INTO user_warehouses (user_id, warehouse_id)
    SELECT u.id, b.id
      FROM users u
      JOIN (SELECT tenant_id, (array_agg(id))[1] AS id FROM warehouses WHERE is_active
             GROUP BY tenant_id HAVING count(*) = 1) b ON b.tenant_id = u.tenant_id
     WHERE u.is_active
       AND NOT EXISTS (SELECT 1 FROM user_warehouses uw JOIN warehouses w ON w.id = uw.warehouse_id
                        WHERE uw.user_id = u.id AND w.tenant_id = u.tenant_id AND w.is_active)
    ON CONFLICT DO NOTHING;
"""))

# Discounts have a permission of their own, up to a maximum per role (sales/services/discounts.py). The
# workspaces' own roles that sell get it, as the standard ones do; what they may take off stays nothing
# until the shop sets it, except for who may sell at another price anyway.
MIGRATIONS.append(("v182_sales_discount", """
    UPDATE sys_roles SET grants = grants || '["sales:discount"]'::jsonb
     WHERE tenant_id IS NOT NULL AND (grants @> '["sales"]'::jsonb OR grants @> '["pos"]'::jsonb)
       AND NOT grants @> '["sales:discount"]'::jsonb;
"""))

# A completed website order is a sale (M2-20, ADR-022 D4): where a sale was sold, the order it came from, and
# what the customer pays for delivery (VAT inside, and that VAT), which is part of net_total and tax_amount but
# no product line. Every sale made before was the shop's own. An order has one live invoice at most; orders
# completed before this have none, and none is made for them. A busy `sales` fails the release within 3 s
# instead of queueing the tills.
MIGRATIONS.append(("v181_sales_from_orders", """
    SET LOCAL lock_timeout = '3s';
    ALTER TABLE sales
        ADD COLUMN IF NOT EXISTS source varchar(16) NOT NULL DEFAULT 'till',
        ADD COLUMN IF NOT EXISTS order_id uuid REFERENCES storefront_orders(id) ON DELETE SET NULL,
        ADD COLUMN IF NOT EXISTS delivery_fee numeric(12, 2) NOT NULL DEFAULT 0,
        ADD COLUMN IF NOT EXISTS delivery_tax numeric(12, 2) NOT NULL DEFAULT 0;
    CREATE INDEX IF NOT EXISTS ix_sales_order_id ON sales (order_id) WHERE order_id IS NOT NULL;
    CREATE UNIQUE INDEX IF NOT EXISTS uq_sales_order ON sales (tenant_id, order_id)
        WHERE order_id IS NOT NULL AND status <> 'cancelled';
"""))

# Payments recorded in the admin panel: a shop pays by agreement (InstaPay, wallet, transfer, cash) until online
# payment is live. The same invoice as an online payment, with the months it pays for, its one-off items (setup)
# and what undoing it needs. Invoices from before keep NULL months: their cycle says it.
MIGRATIONS.append(("v183_recorded_payments", """
    SET LOCAL lock_timeout = '3s';
    ALTER TABLE tenant_billing_invoices
        ADD COLUMN IF NOT EXISTS months smallint,
        ADD COLUMN IF NOT EXISTS items jsonb NOT NULL DEFAULT '[]'::jsonb,
        ADD COLUMN IF NOT EXISTS undo jsonb,
        ADD COLUMN IF NOT EXISTS voided_at timestamptz,
        ADD COLUMN IF NOT EXISTS void_reason text;
"""))

# The activity prototypes are gone (ADR-023): 31 modules nobody will build, and the 27 activities that
# ran them. Their workspaces stay, on what is left of them: the `general` ERP, or `electronics` for the
# field maintenance one, whose work is the `repairs` module's. This drops no table and deletes no
# record (the tables go in a later migration), and it keeps what it changed: every workspace gets an
# audit_log line with its activity and modules before and after, and a changed activity is in
# activity_changes, where its owner sees it. The ids are written here, not read from
# catalog/legacy_ids.json, so this migration always does the same.
# The permissions go from every role too: a role still holding one can't be edited or assigned
# (permissions/routes_access.py refuses an id no module declares).
MIGRATIONS.append(("v175_remove_activity_prototypes", """
    CREATE TEMP TABLE v175 ON COMMIT DROP AS
    WITH gone AS (SELECT ARRAY[
            'agency', 'agr', 'agriculture', 'banking', 'banquet_events', 'billing_folio', 'bnk',
            'construction', 'cst', 'ecommerce', 'energy', 'eng', 'ent', 'events', 'field_service', 'fod',
            'food_manufacturing', 'gov', 'government', 'gym', 'gym-pos', 'gym_fitness', 'hospitality',
            'hot_banquet_events', 'hot_billing_folio', 'hot_housekeeping', 'hot_night_audit', 'hot_pms',
            'hotel_pms', 'housekeeping', 'ins', 'insurance', 'law', 'logistics', 'manufacturing', 'mfg',
            'night_audit', 'oil', 'oil_gas', 'pharma_manufacturing', 'phm', 'printing', 'prn',
            'real_estate', 'rec', 'salon', 'school', 'services', 'travel', 'wholesale', 'wms'
        ]::text[] AS modules, ARRAY[
            'agency', 'agriculture', 'banking', 'construction', 'consulting', 'discrete_mfg', 'ecommerce',
            'energy', 'entertainment', 'field_service', 'food', 'food_mfg', 'government', 'gym', 'hotel',
            'insurance', 'law_firm', 'legal', 'logistics', 'maintenance', 'manufacturing', 'oil_gas',
            'petroleum', 'pharma_mfg', 'pharmaceuticals', 'printing', 'property', 'real_estate', 'salon',
            'school', 'services', 'travel', 'warehousing', 'wholesale', 'wms_3pl'
        ]::text[] AS activities)
    SELECT t.id, t.sector AS sector_before, t.active_modules AS modules_before,
           t.sector = ANY(g.activities) AS moves,
           CASE WHEN t.sector IN ('maintenance', 'field_service') THEN 'electronics'
                WHEN t.sector = ANY(g.activities) THEN 'general'
                ELSE t.sector END AS sector_after,
           (SELECT COALESCE(jsonb_agg(m ORDER BY ord), '[]'::jsonb) FROM (
                SELECT m, min(ord) AS ord FROM (
                    SELECT m, ord FROM jsonb_array_elements_text(t.active_modules) WITH ORDINALITY AS e(m, ord)
                    WHERE m <> ALL(g.modules)
                    UNION ALL
                    SELECT m, 1000 + ord FROM unnest(ARRAY['helpdesk', 'website', 'repairs']) WITH ORDINALITY AS a(m, ord)
                    WHERE t.sector IN ('maintenance', 'field_service')
                ) AS kept GROUP BY m) AS ordered) AS modules_after
    FROM tenants t, gone g
    WHERE t.sector = ANY(g.activities) OR t.active_modules ?| g.modules;

    INSERT INTO audit_log (id, tenant_id, entity_type, action_type, user_name, details, reason)
    SELECT gen_random_uuid(), id, 'module', 'prototypes_removed', 'Mizan',
           jsonb_build_object('activity_before', sector_before, 'activity_after', sector_after,
                              'modules_before', modules_before, 'modules_after', modules_after)::text,
           'v175: activity prototypes removed (ADR-023)'
    FROM v175;

    INSERT INTO activity_changes (tenant_id, from_activity, to_activity, data_mode, status, decision_note, result, decided_at)
    SELECT id, sector_before, sector_after, 'keep', 'applied', 'v175: activity prototypes removed (ADR-023)',
           jsonb_build_object('from', sector_before, 'to', sector_after, 'data_mode', 'keep',
               'removed', (SELECT COALESCE(jsonb_agg(m), '[]'::jsonb) FROM jsonb_array_elements_text(modules_before) m
                           WHERE NOT modules_after ? m),
               'added', (SELECT COALESCE(jsonb_agg(m), '[]'::jsonb) FROM jsonb_array_elements_text(modules_after) m
                         WHERE NOT modules_before ? m)),
           now()
    FROM v175 WHERE moves;

    UPDATE tenants t SET sector = v.sector_after, active_modules = v.modules_after,
                         business_type = CASE WHEN v.moves THEN v.sector_after ELSE t.business_type END
    FROM v175 v WHERE t.id = v.id;

    DELETE FROM store_settings WHERE key = 'active_business_preset' AND value = ANY(ARRAY[
        'agr', 'bnk', 'creative_agency', 'cst', 'ecommerce', 'eng', 'ent', 'field_service', 'fod', 'gov',
        'gym_sports', 'hospitality_hotel', 'ins', 'law_firm', 'logistics', 'mfg', 'oil', 'phm', 'prn',
        'rec', 'salon_spa', 'school', 'services', 'travel_agency', 'wholesale', 'wms_3pl'
    ]);

    UPDATE sys_roles r SET grants = (
        SELECT COALESCE(jsonb_agg(g ORDER BY ord), '[]'::jsonb)
        FROM jsonb_array_elements_text(r.grants) WITH ORDINALITY AS e(g, ord) WHERE g <> ALL(p.ids))
    FROM (SELECT ARRAY[
        'fod.batches.create', 'fod.batches.execute', 'fod.haccp.log', 'fod.recall.simulate',
        'fod.recipes.manage', 'fod.view', 'mfg.bom.manage', 'mfg.oee.manage', 'mfg.orders.create',
        'mfg.orders.execute', 'mfg.qc.inspect', 'mfg.view', 'phm.calibration.manage', 'phm.capa.manage',
        'phm.deviations.manage', 'phm.ebr.sign', 'phm.qp.release', 'phm.view', 'prn.finishing.track',
        'prn.imposition.manage', 'prn.jobs.create', 'prn.jobs.execute', 'prn.mhr.cost', 'prn.view',
        'helpdesk:work:view', 'helpdesk:work:complete', 'helpdesk:work:create', 'helpdesk:work:record',
        'helpdesk:cost:manage', 'helpdesk:selling:manage'
    ]::text[] AS ids) AS p
    WHERE r.grants ?| p.ids;

    -- The activities' standard job titles, unless someone holds one: it stays theirs.
    DELETE FROM org_positions p WHERE p.tenant_id IS NULL AND p.activity = ANY(ARRAY[
        'agency', 'agriculture', 'banking', 'construction', 'consulting', 'ecommerce', 'energy',
        'entertainment', 'food', 'government', 'gym', 'hotel', 'insurance', 'legal', 'logistics',
        'maintenance', 'manufacturing', 'petroleum', 'pharmaceuticals', 'printing', 'property', 'salon',
        'school', 'services', 'travel', 'warehousing', 'wholesale'
    ]) AND NOT EXISTS (SELECT 1 FROM user_positions u WHERE u.position_id = p.id);
"""))

# A customer's own answer to "may we message you about this?", asked where they give their phone
# (app/platform/messaging). A row per answer, never edited: the last one for a phone counts.
MIGRATIONS.append(("v184_message_consents", """
    SET LOCAL lock_timeout = '3s';
    CREATE TABLE IF NOT EXISTS message_consents (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        phone varchar(32) NOT NULL,
        agreed boolean NOT NULL,
        source varchar(16) NOT NULL,
        record varchar(32) NOT NULL,
        record_id uuid NOT NULL,
        user_id uuid,
        user_name varchar(128),
        created_at timestamptz NOT NULL DEFAULT now()
    );
    ALTER TABLE message_consents ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
    CREATE INDEX IF NOT EXISTS ix_message_consents_tenant_id ON message_consents (tenant_id);
    CREATE INDEX IF NOT EXISTS ix_message_consents_phone ON message_consents (tenant_id, phone, created_at DESC);
    ALTER TABLE message_consents ENABLE ROW LEVEL SECURITY;
    ALTER TABLE message_consents FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON message_consents;
    CREATE POLICY tenant_isolation ON message_consents
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
"""))

# The queue of messages to customers about their orders and devices (app/platform/messaging): one row
# per message, with no name, number or text in it. `once` keeps a message from being queued twice.
MIGRATIONS.append(("v188_customer_messages", """
    SET LOCAL lock_timeout = '3s';
    CREATE TABLE IF NOT EXISTS customer_messages (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        record varchar(32) NOT NULL,
        record_id uuid NOT NULL,
        message varchar(64) NOT NULL,
        version smallint NOT NULL,
        once varchar(160) NOT NULL,
        provider varchar(16) NOT NULL,
        status varchar(16) NOT NULL,
        reason varchar(64),
        lang varchar(2),
        attempts smallint NOT NULL DEFAULT 0,
        next_try_at timestamptz,
        provider_ref varchar(128),
        cost numeric(12, 6),
        currency varchar(3),
        user_id uuid,
        user_name varchar(128),
        created_at timestamptz NOT NULL DEFAULT now(),
        expires_at timestamptz NOT NULL,
        sent_at timestamptz,
        delivered_at timestamptz,
        read_at timestamptz,
        CONSTRAINT customer_messages_status_check
            CHECK (status IN ('queued', 'waiting', 'sent', 'delivered', 'read', 'failed', 'skipped')),
        CONSTRAINT customer_messages_cost_check CHECK ((cost IS NULL) = (currency IS NULL))
    );
    ALTER TABLE customer_messages ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
    CREATE INDEX IF NOT EXISTS ix_customer_messages_tenant_id ON customer_messages (tenant_id);
    CREATE UNIQUE INDEX IF NOT EXISTS uq_customer_messages_once ON customer_messages (tenant_id, once);
    CREATE INDEX IF NOT EXISTS ix_customer_messages_open ON customer_messages (tenant_id, status, created_at);
    CREATE INDEX IF NOT EXISTS ix_customer_messages_record ON customer_messages (tenant_id, record, record_id);
    ALTER TABLE customer_messages ENABLE ROW LEVEL SECURITY;
    ALTER TABLE customer_messages FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON customer_messages;
    CREATE POLICY tenant_isolation ON customer_messages
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
"""))

# The notifications Mizan writes by itself were the whole workspace's, so a cashier read each day's sales
# total. They go to the people they are for now (app/platform/notifications/write.py); the ones written
# before go to the same people, each keeping what they had read or removed. Those sent by hand stay shared.
MIGRATIONS.append(("v186_notices_to_their_people", """
    WITH old AS (
        SELECT n.*, CASE
            WHEN n.type = 'system' AND n.title = 'تقرير الأداء والعمليات اليومي' THEN ARRAY['reports']
            WHEN n.type = 'low_stock' THEN ARRAY['inventory']
            WHEN n.type = 'storefront_order' AND n.link LIKE '/website%' THEN ARRAY['site.orders']
            WHEN n.type IN ('storefront_order', 'invoice_sent') THEN ARRAY['sales']
            WHEN n.type IN ('billing_alert', 'storage_alert') THEN ARRAY['settings']
            WHEN n.type = 'repair_price' THEN ARRAY['repairs:view', 'repairs:manage']
        END AS permissions
        FROM notifications n WHERE n.user_id IS NULL
    ), given AS (
        INSERT INTO notifications (id, tenant_id, user_id, type, severity, title, title_en, body, body_en,
                                   link, data_json, is_read, read_at, created_at)
        SELECT gen_random_uuid(), o.tenant_id, u.id, o.type, o.severity, o.title, o.title_en, o.body, o.body_en,
               o.link, o.data_json, o.is_read OR st.read_at IS NOT NULL, COALESCE(st.read_at, o.read_at), o.created_at
          FROM old o
          JOIN users u ON u.tenant_id = o.tenant_id AND u.is_active
          LEFT JOIN notification_user_states st ON st.notification_id = o.id AND st.user_id = u.id
         WHERE o.permissions IS NOT NULL AND st.hidden_at IS NULL
           AND (u.owner_account_id IS NOT NULL OR EXISTS (
                SELECT 1 FROM user_role_assignments a JOIN sys_roles r ON r.id = a.role_id
                 WHERE a.tenant_id = o.tenant_id AND a.user_id = u.id AND a.is_active
                   AND (a.valid_from IS NULL OR a.valid_from <= now()) AND (a.valid_until IS NULL OR a.valid_until > now())
                   AND r.grants ?| o.permissions))
    )
    DELETE FROM notifications n USING old o WHERE n.id = o.id AND o.permissions IS NOT NULL;
"""))

# The removed prototypes' 131 tables (ADR-023). Refuses in the cloud when one holds a row; on site it
# keeps them and logs why, so an update never fails on it.
MIGRATIONS.append(("v176_drop_prototype_tables", "python:app.db.drop_prototype_tables:migrate"))

# The piastres a cashier lets go when a sale is paid (190 for 190.25): recorded as a discount of their own kind,
# so an invoice and a shift show them apart from the discounts someone gave.
MIGRATIONS.append(("v190_sales_rounding", """
    SET LOCAL lock_timeout = '3s';
    ALTER TABLE sales ADD COLUMN IF NOT EXISTS rounding_amount numeric(12, 2) NOT NULL DEFAULT 0;
"""))

# What a product is to the stock (stocked, or a service that has none) and whether a branch has counted it. The
# per-branch row says since when the balance is known and when it was last counted; `never_count` keeps a
# product the owner won't count off the list of what needs counting. Nothing says which untracked products are
# services, so all are products not counted yet.
MIGRATIONS.append(("v177_product_counting", """
    ALTER TABLE products ADD COLUMN IF NOT EXISTS kind varchar(16) NOT NULL DEFAULT 'stocked',
        ADD COLUMN IF NOT EXISTS never_count boolean NOT NULL DEFAULT false;
    ALTER TABLE products DROP CONSTRAINT IF EXISTS ck_products_kind;
    ALTER TABLE products ADD CONSTRAINT ck_products_kind CHECK (kind IN ('stocked', 'service'));
    ALTER TABLE warehouse_product_status ADD COLUMN IF NOT EXISTS known_since timestamptz,
        ADD COLUMN IF NOT EXISTS counted_at timestamptz;

    -- 1. Not counted: tracking switched off, or on only because goods came in after the branch had sold it.
    CREATE TEMP TABLE v177_first ON COMMIT DROP AS
        SELECT DISTINCT ON (product_id, warehouse_id) product_id, warehouse_id, movement_type::text AS kind, created_at
          FROM stock_movements ORDER BY product_id, warehouse_id, created_at, id;
    UPDATE warehouse_product_status s SET status = 'untracked' FROM products p
     WHERE p.id = s.product_id AND s.status = 'tracked' AND (p.stock_status = 'untracked' OR (
           EXISTS (SELECT 1 FROM v177_first f WHERE f.product_id = s.product_id AND f.warehouse_id = s.warehouse_id AND f.kind = 'sale')
           AND NOT EXISTS (SELECT 1 FROM stock_movements m WHERE m.product_id = s.product_id AND m.warehouse_id = s.warehouse_id
                              AND m.movement_type::text IN ('opening_stock', 'adjustment_in', 'adjustment_out'))));
    -- 2. A tracked product that first came in by a purchase, or never moved, is known in every branch: zero
    --    where none arrived.
    INSERT INTO warehouse_product_status (tenant_id, warehouse_id, product_id, status)
        SELECT p.tenant_id, w.id, p.id, 'tracked' FROM products p JOIN warehouses w ON w.tenant_id = p.tenant_id
         WHERE p.stock_status = 'tracked'
           AND COALESCE((SELECT f.kind FROM v177_first f WHERE f.product_id = p.id ORDER BY f.created_at LIMIT 1), 'purchase') = 'purchase'
           AND NOT EXISTS (SELECT 1 FROM v177_first f WHERE f.product_id = p.id AND f.warehouse_id = w.id AND f.kind = 'sale')
        ON CONFLICT (warehouse_id, product_id) DO NOTHING;
    UPDATE products p SET stock_status = 'untracked' WHERE p.stock_status = 'tracked'
       AND NOT EXISTS (SELECT 1 FROM warehouse_product_status s WHERE s.product_id = p.id AND s.status = 'tracked');
    -- 3. Below zero without a count: what left had been there. The balance goes back to zero.
    WITH gone AS (
        UPDATE stock_balances b SET qty = 0 FROM stock_balances o JOIN products p ON p.id = o.product_id
         WHERE b.product_id = o.product_id AND b.warehouse_id = o.warehouse_id AND o.qty < 0
           AND NOT EXISTS (SELECT 1 FROM warehouse_product_status s WHERE s.product_id = o.product_id
                              AND s.warehouse_id = o.warehouse_id AND s.status = 'tracked')
        RETURNING b.tenant_id, b.product_id, b.warehouse_id, -o.qty AS qty, COALESCE(NULLIF(p.avg_cost, 0), p.cost_price, 0) AS cost)
    INSERT INTO stock_movements (id, tenant_id, product_id, warehouse_id, movement_type, qty, unit_cost, unit_price, note)
        SELECT gen_random_uuid(), tenant_id, product_id, warehouse_id, 'opening_stock', qty, cost, 0, 'خرج من غير ما يكون محسوب في الجرد' FROM gone;
"""))

# Sample data that can be removed safely (framework/samples.py). `sample_records` keeps how each sample
# looked when it was made, so the owner's change to one shows, and lists the samples of modules whose
# tables have no `is_demo`. Existing workspaces: a sample already changed gets no state (it stays), and
# what an older seed wrote with no mark at all (clinics) is treated as real: it is never guessed at.
# A batch of a sample product that no movement ever brought in is that product's sample stock: every
# batch the owner receives, moves or counts has the movement that did it.
# The sample customers also owed nothing while the sales screen said they did: the sample credit
# invoices never reached their balance. What was collected or returned on one since did, so the whole
# invoice is what was missing.
MIGRATIONS.append(("v185_sample_records", """
    CREATE TABLE IF NOT EXISTS sample_records (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE
            DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid,
        table_name varchar(64) NOT NULL,
        record_id varchar(36) NOT NULL,
        state jsonb,
        CONSTRAINT uq_sample_records_record UNIQUE (tenant_id, table_name, record_id)
    );
    ALTER TABLE sample_records ALTER COLUMN id SET DEFAULT gen_random_uuid();
    ALTER TABLE sample_records ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
    CREATE INDEX IF NOT EXISTS ix_sample_records_tenant_id ON sample_records (tenant_id);
    ALTER TABLE sample_records ENABLE ROW LEVEL SECURITY;
    ALTER TABLE sample_records FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON sample_records;
    CREATE POLICY tenant_isolation ON sample_records
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');

    UPDATE customers c SET balance = COALESCE(c.balance, 0) + d.owed
    FROM (SELECT s.tenant_id, s.customer_id, SUM(COALESCE(s.net_total, 0)) AS owed
          FROM sales s
          WHERE s.is_demo AND s.is_credit AND s.customer_id IS NOT NULL
            AND (s.status::text = 'confirmed' OR (s.status::text = 'cancelled' AND EXISTS (
                SELECT 1 FROM stock_movements m WHERE m.tenant_id = s.tenant_id AND m.sale_id = s.id AND m.ref_type = 'sale_cancel')))
          GROUP BY s.tenant_id, s.customer_id) d
    WHERE c.is_demo AND c.id = d.customer_id AND c.tenant_id = d.tenant_id;

    INSERT INTO sample_records (tenant_id, table_name, record_id, state)
    SELECT r.tenant_id, r.t, r.row ->> 'id',
           CASE WHEN r.edited THEN NULL ELSE r.row - ARRAY['id', 'tenant_id', 'created_at', 'updated_at', 'is_demo', 'balance',
                                                           'avg_cost', 'qty', 'slug', 'previous_slugs'] END
    FROM (
        SELECT p.tenant_id, 'products' AS t, to_jsonb(p) AS row,
               p.updated_at > p.created_at + interval '1 minute' OR EXISTS (
                   SELECT 1 FROM audit_log a WHERE a.tenant_id = p.tenant_id AND a.entity_type = 'product' AND a.entity_id = p.id
                   AND a.action_type <> 'inventory_discrepancy') AS edited
        FROM products p WHERE p.is_demo
        UNION ALL
        SELECT s.tenant_id, 'subcategories', to_jsonb(s), s.name <> c.name OR s.name_en IS NOT NULL
        FROM subcategories s JOIN categories c ON c.id = s.category_id WHERE s.is_demo
        UNION ALL
        SELECT c.tenant_id, 'categories', to_jsonb(c), c.name_en IS NOT NULL OR c.image_url IS NOT NULL
               OR EXISTS (SELECT 1 FROM subcategories s WHERE s.category_id = c.id AND s.is_demo AND s.name <> c.name)
        FROM categories c WHERE c.is_demo
        UNION ALL
        SELECT c.tenant_id, 'customers', to_jsonb(c), NOT c.name = ANY(ARRAY['محمد عبد الله', 'شركة النهضة للمقاولات', 'ورشة السباك الحديثة',
                   'أحمد سيد', 'م. كريم فؤاد', 'مؤسسة البناء المتين', 'حسن إبراهيم', 'ورشة الهرم للتكييف', 'سمير رمضان',
                   'شركة الأمل للتشطيبات', 'مصطفى كامل', 'ورشة النور', 'عمرو زكي', 'مؤسسة الصفوة', 'إبراهيم نجيب', 'شركة الوفاء',
                   'ياسر عبد العال', 'ورشة المعادي الحديثة', 'خالد شوقي', 'تسنيم للتركيبات'])
               OR COALESCE(c.phone, '') !~ '^01[12][0-9]{1,8}$' OR COALESCE(c.address, '') <> '' OR COALESCE(c.email, '') <> ''
               OR COALESCE(c.tax_id, '') <> '' OR c.credit_limit IS NOT NULL OR NOT c.is_active
               OR COALESCE(c.extra, '{}'::jsonb) <> '{}'::jsonb
        FROM customers c WHERE c.is_demo
        UNION ALL
        SELECT s.tenant_id, 'suppliers', to_jsonb(s), NOT s.name = ANY(ARRAY['شركة الأهرام للتوريدات', 'مصنع الدلتا للبلاستك',
                   'الوكيل التجاري الصيني', 'مجموعة النيل التجارية', 'مستوردون مصر', 'مصنع الشرق للمواسير', 'الشرق الأوسط للتوريدات',
                   'بيت الخبرة للتوريدات', 'النور للاستيراد', 'المتحدون للتوريدات', 'توكيل تركي', 'إمبورت كو'])
               OR COALESCE(s.phone, '') !~ '^02[0-9]{1,7}$' OR COALESCE(s.address, '') <> '' OR COALESCE(s.email, '') <> ''
               OR COALESCE(s.tax_id, '') <> '' OR COALESCE(s.notes, '') <> '' OR NOT COALESCE(s.is_active, true)
               OR COALESCE(s.extra, '{}'::jsonb) <> '{}'::jsonb
        FROM suppliers s WHERE s.is_demo
        UNION ALL
        SELECT w.tenant_id, 'warehouses', to_jsonb(w), NOT w.is_active OR NOT w.name = ANY(ARRAY['الفرع الرئيسي', 'فرع المعادي',
                   'فرع مدينة نصر', 'فرع 6 أكتوبر', 'فرع مدينة نصر الجديدة'])
        FROM warehouses w WHERE w.is_demo
        UNION ALL
        SELECT w.tenant_id, 'payment_wallets', to_jsonb(w), NOT w.is_active OR COALESCE(w.phone, '') <> ''
               OR NOT w.name = ANY(ARRAY['خزينة الفرع', 'محفظة فودافون كاش', 'محفظة انستاباي'])
        FROM payment_wallets w WHERE w.is_demo
        UNION ALL
        SELECT l.tenant_id, 'batches_lots', to_jsonb(l), l.status <> 'active'
        FROM batches_lots l JOIN products p ON p.id = l.product_id WHERE p.is_demo
          AND NOT EXISTS (SELECT 1 FROM batches_lot_movements x WHERE x.lot_id = l.id AND x.qty > 0)
    ) r
    ON CONFLICT (tenant_id, table_name, record_id) DO NOTHING;
"""))

MIGRATIONS.append(("v192_stocktakes", """
    SET LOCAL lock_timeout = '3s';
    CREATE TABLE IF NOT EXISTS stocktakes (
        id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        number integer NOT NULL,
        warehouse_id uuid NOT NULL REFERENCES warehouses(id) ON DELETE RESTRICT,
        scope varchar(16) NOT NULL,
        category_id uuid REFERENCES categories(id) ON DELETE SET NULL,
        shelf varchar(32),
        show_recorded boolean NOT NULL DEFAULT false,
        status varchar(16) NOT NULL DEFAULT 'open',
        started_by uuid REFERENCES users(id) ON DELETE SET NULL,
        started_at timestamptz NOT NULL DEFAULT now(),
        closed_by uuid REFERENCES users(id) ON DELETE SET NULL,
        closed_at timestamptz,
        not_counted integer,
        CONSTRAINT stocktakes_status_check CHECK (status IN ('open', 'approved', 'cancelled')),
        CONSTRAINT stocktakes_scope_check CHECK (scope IN ('all', 'category', 'shelf', 'uncounted'))
    );
    ALTER TABLE stocktakes ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
    CREATE INDEX IF NOT EXISTS ix_stocktakes_tenant_id ON stocktakes (tenant_id);
    CREATE UNIQUE INDEX IF NOT EXISTS uq_stocktakes_number ON stocktakes (tenant_id, number);
    CREATE UNIQUE INDEX IF NOT EXISTS uq_stocktakes_open ON stocktakes (tenant_id, warehouse_id) WHERE status = 'open';
    ALTER TABLE stocktakes ENABLE ROW LEVEL SECURITY;
    ALTER TABLE stocktakes FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON stocktakes;
    CREATE POLICY tenant_isolation ON stocktakes
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    CREATE TABLE IF NOT EXISTS stocktake_entries (
        stocktake_id uuid NOT NULL REFERENCES stocktakes(id) ON DELETE CASCADE,
        id uuid NOT NULL,
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        product_id uuid NOT NULL REFERENCES products(id) ON DELETE CASCADE,
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
        op varchar(3) NOT NULL,
        qty numeric(12, 3) NOT NULL,
        round smallint NOT NULL DEFAULT 0,
        counted_at timestamptz NOT NULL,
        received_at timestamptz NOT NULL DEFAULT now(),
        late boolean NOT NULL DEFAULT false,
        PRIMARY KEY (stocktake_id, id),
        CONSTRAINT stocktake_entries_op_check CHECK (op IN ('add', 'set'))
    );
    ALTER TABLE stocktake_entries ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
    CREATE INDEX IF NOT EXISTS ix_stocktake_entries_tenant_id ON stocktake_entries (tenant_id);
    CREATE INDEX IF NOT EXISTS ix_stocktake_entries_product ON stocktake_entries (stocktake_id, product_id);
    ALTER TABLE stocktake_entries ENABLE ROW LEVEL SECURITY;
    ALTER TABLE stocktake_entries FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON stocktake_entries;
    CREATE POLICY tenant_isolation ON stocktake_entries
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    CREATE TABLE IF NOT EXISTS stocktake_lines (
        stocktake_id uuid NOT NULL REFERENCES stocktakes(id) ON DELETE CASCADE,
        product_id uuid NOT NULL REFERENCES products(id) ON DELETE CASCADE,
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        round smallint NOT NULL DEFAULT 0,
        decision varchar(8),
        first boolean,
        counted numeric(12, 3),
        expected numeric(12, 3),
        difference numeric(12, 3),
        on_hand numeric(12, 3),
        unit_cost numeric(12, 2),
        PRIMARY KEY (stocktake_id, product_id),
        CONSTRAINT stocktake_lines_decision_check CHECK (decision IN ('keep', 'skip', 'none')),
        CONSTRAINT stocktake_lines_first_check CHECK (first IS NOT TRUE OR (expected IS NULL AND difference IS NULL))
    );
    ALTER TABLE stocktake_lines ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
    CREATE INDEX IF NOT EXISTS ix_stocktake_lines_tenant_id ON stocktake_lines (tenant_id);
    ALTER TABLE stocktake_lines ENABLE ROW LEVEL SECURITY;
    ALTER TABLE stocktake_lines FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON stocktake_lines;
    CREATE POLICY tenant_isolation ON stocktake_lines
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    CREATE TABLE IF NOT EXISTS stocktake_people (
        stocktake_id uuid NOT NULL REFERENCES stocktakes(id) ON DELETE CASCADE,
        user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        joined_at timestamptz NOT NULL DEFAULT now(),
        last_entry_at timestamptz,
        done_at timestamptz,
        PRIMARY KEY (stocktake_id, user_id)
    );
    ALTER TABLE stocktake_people ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
    CREATE INDEX IF NOT EXISTS ix_stocktake_people_tenant_id ON stocktake_people (tenant_id);
    ALTER TABLE stocktake_people ENABLE ROW LEVEL SECURITY;
    ALTER TABLE stocktake_people FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON stocktake_people;
    CREATE POLICY tenant_isolation ON stocktake_people
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    CREATE TABLE IF NOT EXISTS stocktake_products (
        stocktake_id uuid NOT NULL REFERENCES stocktakes(id) ON DELETE CASCADE,
        client_id uuid NOT NULL,
        tenant_id uuid NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
        product_id uuid NOT NULL REFERENCES products(id) ON DELETE CASCADE,
        user_id uuid REFERENCES users(id) ON DELETE SET NULL,
        PRIMARY KEY (stocktake_id, client_id)
    );
    ALTER TABLE stocktake_products ALTER COLUMN tenant_id SET DEFAULT NULLIF(current_setting('app.tenant_id', true), '')::uuid;
    CREATE INDEX IF NOT EXISTS ix_stocktake_products_tenant_id ON stocktake_products (tenant_id);
    ALTER TABLE stocktake_products ENABLE ROW LEVEL SECURITY;
    ALTER TABLE stocktake_products FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON stocktake_products;
    CREATE POLICY tenant_isolation ON stocktake_products
        USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on')
        WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid OR current_setting('app.bypass', true) = 'on');
    -- The workspaces' own roles that handle stock may count it, as the standard ones do.
    UPDATE sys_roles SET grants = grants || '["inventory:count"]'::jsonb
     WHERE tenant_id IS NOT NULL AND grants @> '["inventory"]'::jsonb AND NOT grants @> '["inventory:count"]'::jsonb;
"""))
# The history ends here. A new migration is a file in its owner's folder (see the top of this file); CI refuses
# a new entry above.
MIGRATIONS.extend(module_migrations())
