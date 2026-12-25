"""Do the migrations build the schema the models describe? (M0-03)

    python -m app.db.schema_diff --models URL --migrations URL     (libpq URLs)

Two databases are built from nothing, both from the baseline schema, and compared:

  models first      what every install path builds (CI, a local stack, an on-site install, a new
                    server: app.db.migrate on an empty database): the baseline, create_all over
                    every model, the foundation SQL, then the migrations. So a migration's CREATE
                    TABLE IF NOT EXISTS is skipped and the table is the model's. --models names it;
                    it must already be built.
  migrations first  what an upgraded server has: a table one of the migrations creates was made by
                    that migration when it was released (the server migrates before it boots, and a
                    production boot never runs create_all). Built here into --migrations (which must
                    be empty): the same steps, except that the tables the migrations create are
                    dropped again before the migrations run (foreign keys into them are put back).

They are compared on tables, columns (type, default, NOT NULL), indexes, unique, check and
foreign-key constraints, enum labels, sequences and row-level security (enabled, forced,
policies). Index and constraint names are ignored and their definitions compared; a unique
constraint is compared through the index behind it (it behaves as a unique index does), and an
index defined twice counts once. Any difference not in ALLOWED fails (exit 5), and so does an
ALLOWED entry that no longer matches one.
ALLOWED maps a difference's key, as printed, to the reason it is accepted (docs/DATABASE_DESIGN.md).
"""
from __future__ import annotations

import argparse
import asyncio
import re
import sys

DIFF_EXIT = 5
CREATES = re.compile(r'CREATE TABLE (?:IF NOT EXISTS )?(?:public\.)?"?(\w+)', re.I)

ALLOWED: dict[str, str] = {}


def tables_the_migrations_create() -> set[str]:
    from app.db.migrations import MIGRATIONS

    made: set[str] = set()
    for _, sql in MIGRATIONS:
        made |= set(CREATES.findall(sql))
    return made


async def build_migrations_first(engine) -> list[str]:
    """Build an empty database the way production got its tables (see the module doc)."""
    from sqlalchemy import text

    from app.db import migrate
    from app.db.base import Base
    from app.db.migrations import MIGRATIONS

    if not await migrate.bootstrap(engine):
        raise SystemExit("the migrations-first database must be empty")
    by_migrations = sorted((tables_the_migrations_create() & set(Base.metadata.tables))
                           - set(CREATES.findall(migrate.BASELINE.read_text(encoding="utf-8"))))
    async with engine.begin() as conn:
        fks = (await conn.execute(text("""
            SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid), confrelid::regclass::text
            FROM pg_constraint
            WHERE contype = 'f' AND confrelid::regclass::text = ANY(:t) AND NOT conrelid::regclass::text = ANY(:t)
        """), {"t": by_migrations})).all()
        for table in by_migrations:
            await conn.execute(text(f'DROP TABLE IF EXISTS "{table}" CASCADE'))
    await migrate.run_foundation(engine)
    pending, lost = list(fks), []
    for migration in MIGRATIONS:
        await migrate.apply_migrations(engine, migrations=[migration], say=lambda _: None)
        # A foreign key into a dropped table comes back as soon as a migration has made the table
        # again, as it was there when production ran the migrations after it.
        async with engine.connect() as conn:
            back = set((await conn.execute(text("SELECT relname FROM pg_class WHERE relname = ANY(:t)"),
                                           {"t": [fk[3] for fk in pending]})).scalars())
        for fk in [fk for fk in pending if fk[3] in back]:
            pending.remove(fk)
            try:
                async with engine.begin() as conn:
                    await conn.execute(text(f'ALTER TABLE "{fk[0]}" ADD CONSTRAINT "{fk[1]}" {fk[2]}'))
            except Exception as e:  # noqa: BLE001 - reported; the comparison shows it as well
                lost.append(f"{fk[0]}.{fk[1]}: {type(e).__name__}: {e}")
    lost += [f"{fk[0]}.{fk[1]} (its table {fk[3]} is made by no migration)" for fk in pending]
    return lost


SNAPSHOT = {
    "tables": """SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                 WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')""",
    "columns": """SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod), a.attnotnull,
                         pg_get_expr(d.adbin, d.adrelid)
                  FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid
                  JOIN pg_namespace n ON n.oid = c.relnamespace
                  LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
                  WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') AND a.attnum > 0 AND NOT a.attisdropped""",
    "indexes": """SELECT c.relname, pg_get_indexdef(i.indexrelid) FROM pg_index i
                  JOIN pg_class c ON c.oid = i.indrelid JOIN pg_namespace n ON n.oid = c.relnamespace
                  WHERE n.nspname = 'public'""",
    "constraints": """SELECT c.relname, k.contype, pg_get_constraintdef(k.oid) FROM pg_constraint k
                      JOIN pg_class c ON c.oid = k.conrelid JOIN pg_namespace n ON n.oid = c.relnamespace
                      WHERE n.nspname = 'public' AND k.contype IN ('c', 'f', 'x')""",
    "rls": """SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity FROM pg_class c
              JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')""",
    "policies": """SELECT tablename, policyname, permissive, roles::text, cmd, qual, with_check
                   FROM pg_policies WHERE schemaname = 'public'""",
    "enums": """SELECT t.typname, e.enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid
                JOIN pg_namespace n ON n.oid = t.typnamespace WHERE n.nspname = 'public'""",
    "sequences": """SELECT s.sequencename, s.data_type::text, s.increment_by, s.cycle,
                       (SELECT d.refobjid::regclass::text || '.' || a.attname FROM pg_depend d
                          JOIN pg_attribute a ON a.attrelid = d.refobjid AND a.attnum = d.refobjsubid
                         WHERE d.classid = 'pg_class'::regclass AND d.deptype IN ('a', 'i')
                           AND d.objid = format('public.%I', s.sequencename)::regclass)
                    FROM pg_sequences s WHERE s.schemaname = 'public'""",
}


async def snapshot(url: str) -> dict:
    import asyncpg

    conn = await asyncpg.connect(url)
    try:
        rows = {k: [tuple(r) for r in await conn.fetch(q)] for k, q in SNAPSHOT.items()}
    finally:
        await conn.close()
    unnamed = re.compile(r"^CREATE (UNIQUE )?INDEX \S+ ON ")
    return {
        "tables": {r[0] for r in rows["tables"]},
        "columns": {(r[0], r[1]): r[2:] for r in rows["columns"]},
        "indexes": {(r[0], unnamed.sub(lambda m: f"CREATE {m.group(1) or ''}INDEX ON ", r[1])) for r in rows["indexes"]},
        "constraints": {(r[0], r[2]) for r in rows["constraints"]},
        "rls": {r[0]: r[1:] for r in rows["rls"]},
        "policies": {(r[0], r[1]): r[2:] for r in rows["policies"]},
        "enums": {name: sorted(label for n, label in rows["enums"] if n == name) for name, _ in rows["enums"]},
        "sequences": {r[0]: r[1:] for r in rows["sequences"]},
    }


def compare(models: dict, migrations: dict) -> list[tuple[str, str]]:
    """(key, what differs) for every difference; "M" is models first, "P" migrations first."""
    out: list[tuple[str, str]] = []
    both = models["tables"] & migrations["tables"]
    for t in sorted(models["tables"] ^ migrations["tables"]):
        out.append((f"table {t}", "only in " + ("models first" if t in models["tables"] else "migrations first")))
    for key in sorted(set(models["columns"]) | set(migrations["columns"])):
        table, column = key
        if table not in both:
            continue
        m, p = models["columns"].get(key), migrations["columns"].get(key)
        if m is None or p is None:
            out.append((f"column {table}.{column}", "only in " + ("models first" if p is None else "migrations first")))
            continue
        for label, a, b in zip(("type", "not null", "default"), m, p):
            if a != b:
                out.append((f"column {table}.{column} {label}", f"M {a!r} / P {b!r}"))
    for kind, label in (("indexes", "index"), ("constraints", "constraint")):
        for table, definition in sorted(models[kind] ^ migrations[kind]):
            if table in both:
                side = "models first" if (table, definition) in models[kind] else "migrations first"
                out.append((f"{label} {table}: {definition}", f"only in {side}"))
    for t in sorted(both):
        if models["rls"].get(t) != migrations["rls"].get(t):
            out.append((f"rls {t}", f"M enabled/forced {models['rls'].get(t)} / P {migrations['rls'].get(t)}"))
    for key in sorted(set(models["policies"]) | set(migrations["policies"])):
        if key[0] in both and models["policies"].get(key) != migrations["policies"].get(key):
            out.append((f"policy {key[0]}.{key[1]}", f"M {models['policies'].get(key)} / P {migrations['policies'].get(key)}"))
    for name in sorted(set(models["enums"]) | set(migrations["enums"])):
        if models["enums"].get(name) != migrations["enums"].get(name):
            out.append((f"enum {name}", f"M {models['enums'].get(name)} / P {migrations['enums'].get(name)}"))
    for name in sorted(set(models["sequences"]) | set(migrations["sequences"])):
        m, p = models["sequences"].get(name), migrations["sequences"].get(name)
        if m != p:  # (type, increment, cycle, owning column)
            out.append((f"sequence {name}", f"M {m} / P {p}"))
    return out


async def _main(args: argparse.Namespace) -> int:
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(args.migrations.replace("postgresql://", "postgresql+asyncpg://", 1))
    try:
        lost = await build_migrations_first(engine)
    finally:
        await engine.dispose()
    for item in lost:
        print(f"  foreign key not restored: {item}")
    diffs = compare(await snapshot(args.models), await snapshot(args.migrations))
    unexplained = [(k, d) for k, d in diffs if k not in ALLOWED]
    for k, d in unexplained:
        print(f"  ✘ {k}: {d}", file=sys.stderr)
    stale = sorted(set(ALLOWED) - {k for k, _ in diffs})
    for k in stale:
        print(f"  ✘ ALLOWED lists a difference that is gone (remove it): {k}", file=sys.stderr)
    print(f"{len(diffs)} difference(s), {len(diffs) - len(unexplained)} allowed, {len(unexplained)} not; "
          f"{len(stale)} stale allow-list entr{'y' if len(stale) == 1 else 'ies'}.")
    return DIFF_EXIT if unexplained or stale else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m app.db.schema_diff", description=__doc__.strip().splitlines()[0])
    p.add_argument("--models", required=True, help="the models-first database, already built (libpq URL)")
    p.add_argument("--migrations", required=True, help="an empty database to build migrations first (libpq URL)")
    return asyncio.run(_main(p.parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
