"""Every TenantScoped table gets row-level security from a migration (SYSTEM-REVIEW R4).

A production database has RLS on a table only where a migration gave it, by name, after the table
existed: a production boot creates no tables (app.factory.prepare_tables), and v45's loop over the
catalog ran once, long before most of today's tables. A database built from empty (CI's, a new
install, both sides of app.db.schema_diff) creates every model table before the migrations run, so
v45's loop secures all of them there and a missing RLS migration never shows.

So this reads the migrations, in the order the release applies them. Every TenantScoped table must
end up with RLS enabled, RLS forced and a tenant_isolation policy, each from a statement that names
the table, directly or in the ARRAY literal a loop runs over (v164's list counts). It must come after
the migration that first creates the table, unless the baseline has it. A table neither creates was
made by a production boot, after the migrations of its release had run, until v164: for it only
v164 and later count. A DROP TABLE starts over, and a later DISABLE, NO FORCE or DROP POLICY takes
it back. Loops over the catalog (v45) and python: migrations count for nothing: which tables they
reach depends on the database.

scripts/check_migrations.py checks the same on a database: the previous release's, built and booted
the way production was, then upgraded by this checkout's migrations (step (b), the Unit tests job).
"""
import re
from pathlib import Path

import pytest
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

import app.db
import main  # noqa: F401  (loads every model)
from app.db.base import Base
from app.db.migrations import MIGRATIONS
from app.platform.tenancy.context import TenantScoped

# TenantScoped tables allowed to have no RLS migration, each with its reason. None: the tables with
# tenant_id that RLS does not cover (storefront_configs, storefront_coupons) are not TenantScoped.
KNOWN_EXCEPTIONS: dict[str, str] = {}

BASELINE = Path(app.db.__file__).parent / "baseline_schema.sql"
# Until this release a production boot ran create_all after the migrations; since, it creates no tables.
BOOT_MADE_UNTIL = "v164_tenant_scoped_rls"
TABLE = r'(?:public\.)?("?\w+"?|%I)'
RLS = re.compile(
    rf'ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:ONLY\s+)?{TABLE}\s+(ENABLE|DISABLE|NO\s+FORCE|FORCE)\s+ROW\s+LEVEL\s+SECURITY'
    rf'|(CREATE|DROP)\s+POLICY\s+(?:IF\s+EXISTS\s+)?"?tenant_isolation"?\s+ON\s+{TABLE}', re.I)
CREATE = re.compile(r'CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:public\.)?"?(\w+)', re.I)
DROP = re.compile(r'DROP\s+TABLE\s+(?:IF\s+EXISTS\s+)?((?:(?:public\.)?"?\w+"?\s*,\s*)*(?:public\.)?"?\w+"?)', re.I)
LOOP = re.compile(r'\bFOR(?:EACH)?\s+\w+\s+IN\s+(.*?)\bLOOP\b(.*?)\bEND\s+LOOP', re.I | re.S)
EFFECT = {"ENABLE": ("enabled", True), "DISABLE": ("enabled", False), "FORCE": ("forced", True),
          "NO FORCE": ("forced", False), "CREATE": ("policy", True), "DROP": ("policy", False)}
NEEDS = (("enabled", "RLS"), ("forced", "FORCE RLS"), ("policy", "tenant_isolation policy"))


def _names(literal: str) -> list[str]:
    return re.findall(r"'(?:public\.)?(\w+)'", literal)


def _loop_tables(iterable: str, sql: str) -> list[str] | None:
    """The tables a loop runs over when the migration names them; None for a query (the catalog)."""
    if literal := re.search(r'ARRAY\s*\[(.*?)\]', iterable, re.S):
        return _names(literal.group(1))
    if var := re.fullmatch(r'\s*ARRAY\s+(\w+)\s*', iterable, re.I):
        declared = re.search(rf'\b{var.group(1)}\s+\w+\[\]\s*:=\s*ARRAY\s*\[(.*?)\]', sql, re.I | re.S)
        return _names(declared.group(1)) if declared else None
    return None


def _events(sql: str) -> list[tuple[int, str, list[str]]]:
    """(position, what, tables) for each CREATE TABLE, DROP TABLE and RLS statement, in order."""
    sql = re.sub(r"--[^\n]*", "", sql)
    loops = [(m.start(2), m.end(2), _loop_tables(m.group(1), sql)) for m in LOOP.finditer(sql)]
    out = [(m.start(), "create", [m.group(1)]) for m in CREATE.finditer(sql)]
    out += [(m.start(), "drop", [n.strip().strip('"').removeprefix("public.") for n in m.group(1).split(",")])
            for m in DROP.finditer(sql)]
    for m in RLS.finditer(sql):
        target = m.group(1) or m.group(4)
        what = re.sub(r"\s+", " ", (m.group(2) or m.group(3)).upper())
        if target == "%I":
            tables = next((t for start, end, t in loops if start <= m.start() < end), None)
            if not tables:
                continue
        else:
            tables = [target.strip('"')]
        out.append((m.start(), what, tables))
    return sorted(out, key=lambda e: e[0])


def rls_by_migration(migrations) -> dict[str, dict[str, bool]]:
    """What the migrations leave each table they name with: enabled, forced, policy."""
    in_baseline = set(CREATE.findall(BASELINE.read_text(encoding="utf-8")))
    made = in_baseline.union(*(CREATE.findall(sql) for _, sql in migrations))
    created: set[str] = set()
    state: dict[str, dict[str, bool]] = {}

    def boot_made_now():  # a boot made the tables no migration creates: what came before did nothing
        for t in [t for t in state if t not in made]:
            state[t] = {}

    for mid, sql in migrations:
        if mid == BOOT_MADE_UNTIL:
            boot_made_now()
        if sql.startswith("python:"):
            continue
        for _, what, tables in _events(sql):
            for t in tables:
                if what == "create":
                    if t not in created and t not in in_baseline:
                        state[t] = {}
                    created.add(t)
                elif what == "drop":
                    state[t] = {}
                    created.discard(t)
                    in_baseline.discard(t)
                else:
                    flag, on = EFFECT[what]
                    state.setdefault(t, {})[flag] = on
    if BOOT_MADE_UNTIL not in dict(migrations):
        boot_made_now()
    return state


def missing_rls(tables, migrations=MIGRATIONS) -> list[str]:
    """"table: no …" for each of `tables` that the migrations leave short of RLS."""
    state = rls_by_migration(migrations)
    gaps = []
    for t in sorted(tables):
        lacks = [what for flag, what in NEEDS if not state.get(t, {}).get(flag)]
        if lacks:
            gaps.append(f"{t}: no {', no '.join(lacks)}")
    return gaps


def _scoped(registry) -> set[str]:
    return {m.local_table.name for m in registry.mappers
            if issubclass(m.class_, TenantScoped) and m.local_table is not None}


def _fail_message(gaps: list[str]) -> str:
    return (f"{len(gaps)} TenantScoped table(s) that no migration gives row-level security, so production "
            "would serve them without it. Add an RLS migration for each, after the one that creates it "
            "(or in it): ALTER TABLE … ENABLE ROW LEVEL SECURITY, ALTER TABLE … FORCE ROW LEVEL SECURITY, "
            "CREATE POLICY tenant_isolation ON … (as v158_record_stages does):\n  " + "\n  ".join(gaps))


def test_every_tenant_scoped_table_gets_rls_from_a_migration():
    gaps = missing_rls(_scoped(Base.registry) - set(KNOWN_EXCEPTIONS))
    assert not gaps, _fail_message(gaps)


def test_known_exceptions_are_still_exceptions():
    scoped = _scoped(Base.registry)
    for table, reason in KNOWN_EXCEPTIONS.items():
        assert reason, f"{table}: say why it has no RLS migration"
        assert table in scoped, f"{table} is not TenantScoped (any more): take it off KNOWN_EXCEPTIONS"
        assert missing_rls({table}), f"{table} has an RLS migration now: take it off KNOWN_EXCEPTIONS"


class _Probe(DeclarativeBase):
    pass


class _ProbeRecord(TenantScoped, _Probe):
    __tablename__ = "zz_rls_probe"
    id: Mapped[int] = mapped_column(primary_key=True)


CREATE_PROBE = "CREATE TABLE IF NOT EXISTS zz_rls_probe (id int PRIMARY KEY, tenant_id uuid NOT NULL);"
SECURE_PROBE = """
    ALTER TABLE zz_rls_probe ENABLE ROW LEVEL SECURITY;
    ALTER TABLE zz_rls_probe FORCE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_isolation ON zz_rls_probe;
    CREATE POLICY tenant_isolation ON zz_rls_probe USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid);
"""
ALL_SHORT = ["zz_rls_probe: no RLS, no FORCE RLS, no tenant_isolation policy"]


def test_a_tenant_scoped_model_with_no_rls_migration_fails():
    scoped = _scoped(_Probe.registry)
    assert scoped == {"zz_rls_probe"}
    gaps = missing_rls(scoped, [*MIGRATIONS, ("v999_probe", CREATE_PROBE)])
    assert gaps == ALL_SHORT
    message = _fail_message(gaps)
    assert "zz_rls_probe: no RLS" in message and "Add an RLS migration" in message
    with pytest.raises(AssertionError, match="zz_rls_probe: no RLS, no FORCE RLS"):
        assert not gaps, message


@pytest.mark.parametrize("migrations, gaps", [
    # Its own migration secures it.
    ([("v999_probe", CREATE_PROBE + SECURE_PROBE)], []),
    # So does a later one, also in a loop over an ARRAY literal or an ARRAY variable.
    ([("v999_probe", CREATE_PROBE), ("v1000", """DO $$ DECLARE t text; BEGIN
        FOREACH t IN ARRAY ARRAY['other', 'zz_rls_probe'] LOOP
          EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
          EXECUTE format('ALTER TABLE public.%I FORCE ROW LEVEL SECURITY', t);
          EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (true)', t);
        END LOOP; END $$;""")], []),
    ([("v999_probe", CREATE_PROBE), ("v1000", """DO $$ DECLARE tbl text; tables text[] := ARRAY[
          'zz_rls_probe'
        ]; BEGIN
        FOREACH tbl IN ARRAY tables LOOP
          IF to_regclass(tbl) IS NOT NULL THEN
            EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY;', tbl);
            EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY;', tbl);
            EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (true);', tbl);
          END IF;
        END LOOP; END $$;""")], []),
    # Secured before the table existed: on production that did nothing.
    ([("v999_secure", SECURE_PROBE), ("v1000_probe", CREATE_PROBE)], ALL_SHORT),
    # A loop over the catalog (v45) reaches only the tables that exist when it runs.
    ([("v999_probe", CREATE_PROBE), ("v1000", dict(MIGRATIONS)["v45_global_tenant_rls_enforcement"])], ALL_SHORT),
    # Taken back later.
    ([("v999_probe", CREATE_PROBE + SECURE_PROBE), ("v1000", "DROP POLICY IF EXISTS tenant_isolation ON zz_rls_probe;")],
     ["zz_rls_probe: no tenant_isolation policy"]),
    ([("v999_probe", CREATE_PROBE + SECURE_PROBE), ("v1000", "ALTER TABLE zz_rls_probe NO FORCE ROW LEVEL SECURITY;")],
     ["zz_rls_probe: no FORCE RLS"]),
    # Dropped and made again without it.
    ([("v999_probe", CREATE_PROBE + SECURE_PROBE), ("v1000", "DROP TABLE IF EXISTS other, zz_rls_probe;" + CREATE_PROBE)],
     ALL_SHORT),
])
def test_what_counts_as_an_rls_migration(migrations, gaps):
    assert missing_rls({"zz_rls_probe"}, [*MIGRATIONS, *migrations]) == gaps


def test_for_a_table_a_boot_made_only_v164_and_later_count():
    assert missing_rls({"zz_rls_probe"}, [("v1_secure", SECURE_PROBE), *MIGRATIONS]) == ALL_SHORT
    assert missing_rls({"zz_rls_probe"}, [*MIGRATIONS, ("v999_secure", SECURE_PROBE)]) == []
    before_v164 = [m for m in MIGRATIONS if m[0] != BOOT_MADE_UNTIL]
    assert missing_rls({"zz_rls_probe"}, [*before_v164, ("v999_secure", SECURE_PROBE)]) == ALL_SHORT
