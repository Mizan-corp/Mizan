"""The sample data of a workspace: what is there, and taking it out once the owner has started working.

Which rows are samples, and what leaving means for them, is the owning module's. A module whose seeder
writes rows ships a `samples.py` with
    SAMPLES = Samples(tables=(Table("repair_tickets", column="ticket_id"), …))
found here the way framework/tracking.py finds trackers, so no platform code names a module. The samples
of a module that was switched off since are still samples, so every module is asked, active or not.
Rows with an `is_demo` column carry the mark themselves (`Table.flagged`); a seeder names the others
with `mark()`. `sample_records` lists them, and keeps how each sample looked when it was made, so a
change by the owner shows.

`plan()` decides everything and writes nothing; `remove()` carries out that plan in the caller's
transaction, made again under `lock()`, so what the owner was shown is what goes.

What the owner used stays, and stops being a sample: a record that anything of the owner's points at (a
sale, a purchase, a payment, a website order, a cashier's branch…), that is on the shop's website, or
that was edited. The database's own columns are searched, so a table added later counts too, and they
say the order: each table is looked at, and emptied, after everything that points at it. What else a
module keeps to the unit (stock, cash, what's owed, the ledger) its hooks work out.
"""
from __future__ import annotations

import asyncio
import hashlib
import importlib
import json
import re
import uuid
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager, AsyncExitStack
from dataclasses import dataclass, field
from functools import lru_cache
from graphlib import TopologicalSorter
from typing import Any

from sqlalchemy import String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.platform.tenancy.context import TenantScoped, bound_tenant_id

# Where a workspace's settings and screens name records by id; a module adds its own (Samples.mentions).
_MENTIONS = ("SELECT value FROM store_settings WHERE tenant_id = :t",
             "SELECT layout::text FROM workspace_layouts WHERE tenant_id = :t")
_TRIES = 100  # how often lock() asks for a free moment, 50 ms apart
_UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


@dataclass(frozen=True)
class Table:
    """One of a module's tables that a seeder writes samples in."""
    name: str
    column: str           # what other tables call its id: rows with it in that column point at the record
    flagged: bool = False  # its rows carry `is_demo`; otherwise the seeder lists them with mark()
    # Tables whose rows belong to a record of this one, by this column: they go with it, and aren't use of it.
    parts: tuple[tuple[str, str], ...] = ()
    # Columns the system itself writes later; anything else that differs is the owner's change.
    system: tuple[str, ...] = ()
    compared: bool = True  # an edit makes it the owner's
    always_kept: bool = False  # the shop has one from its first day: it stays, and no count speaks of it
    headline: bool = False  # one of the counts the bar on every screen reads out
    tagged: bool = True    # its rows are listed by id for the tag on the screens (an is_demo row says it itself)
    # (db, workspace, ids) -> those the owner did something to in place, that no other row shows.
    changed: Callable[[AsyncSession, uuid.UUID, set], Awaitable[set]] | None = None


@dataclass(frozen=True)
class Samples:
    """What a module says about its samples, in its samples.py. Hooks run after those of the modules it
    depends on (its manifest). What `plan` returns is part of what the owner confirms, and is handed to
    `remove`; it writes nothing, and may keep a record with `Plan.hold` or tell the owner something in
    `Plan.notes[<module id>]` (its `samples.ts` puts that into words)."""
    tables: tuple[Table, ...] = ()
    flagged: tuple[str, ...] = ()  # its other tables with `is_demo`, whose rows are part of a record
    # Its tables whose rows repeat, count or log records: naming one there isn't using it.
    passive: tuple[str, ...] = ()
    # The same, for only some rows of a table: (table, which of them).
    echoes: tuple[tuple[str, str], ...] = ()
    # Its columns that hold ids of several kinds of record: (table, column, the tables it may name).
    pointers: tuple[tuple[str, str, tuple[str, ...]], ...] = ()
    mentions: tuple[str, ...] = ()  # queries (:t) whose text may name records by id: they are in use
    # Rows (FROM … x WHERE …, with :t) that go or change with the samples and aren't samples themselves.
    touches: tuple[str, ...] = ()
    plan: Callable[[AsyncSession, uuid.UUID, Plan], Awaitable[Any]] | None = None
    # (db, workspace, plan, what `plan` returned, user), once the rows are gone.
    remove: Callable[[AsyncSession, uuid.UUID, Plan, Any, Any], Awaitable[None]] | None = None
    # The same arguments, around the whole removal: for what has to be read before it.
    around: Callable[[AsyncSession, uuid.UUID, Plan, Any, Any], AbstractAsyncContextManager] | None = None


class SampleRecord(TenantScoped, Base):
    """A sample as it was made. `state` is null when it had been edited before this table existed."""
    __tablename__ = "sample_records"
    __table_args__ = (UniqueConstraint("tenant_id", "table_name", "record_id", name="uq_sample_records_record"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
                                          server_default=text("gen_random_uuid()"))
    table_name: Mapped[str] = mapped_column(String(64), nullable=False)
    record_id: Mapped[str] = mapped_column(String(36), nullable=False)
    state: Mapped[dict | None] = mapped_column(JSONB)


@lru_cache(maxsize=1)
def modules() -> dict[str, Samples]:
    """Module id -> its samples.py, each after the modules it depends on."""
    from app.framework.loader import code_in, manifest_index, module_dirs

    index, dirs = manifest_index(), module_dirs()
    order = TopologicalSorter({m: [d for d in sorted(index[m].get("dependencies") or ()) if d in index] for m in sorted(index)})
    return {m: importlib.import_module(dotted).SAMPLES
            for m in order.static_order() if (dotted := code_in(dirs[m], "samples"))}


@lru_cache(maxsize=1)
def tables() -> dict[str, Table]:
    return {t.name: t for s in modules().values() for t in s.tables}


async def mark(db: AsyncSession, tid: uuid.UUID, table: str, ids: list) -> None:
    """These rows of `table` are samples, as they are now."""
    if table not in tables():
        raise ValueError(f"{table}: its module's samples.py has to list it, or its samples can never be removed")
    await db.flush()
    await db.execute(text(f"""
        INSERT INTO sample_records (tenant_id, table_name, record_id, state)
        SELECT :t, :table, x.id::text, to_jsonb(x) - CAST(:system AS text[]) FROM {table} x
        WHERE x.tenant_id = :t AND x.id::text = ANY(:ids)
        ON CONFLICT (tenant_id, table_name, record_id) DO UPDATE SET state = EXCLUDED.state
    """), {"t": tid, "table": table, "ids": [str(i) for i in ids],
           "system": ["id", "tenant_id", "created_at", "updated_at", "is_demo", *tables()[table].system]})  # noqa: S608


async def among(db: AsyncSession, ids) -> set[str]:
    """Which of these records are samples (ids as text), for a table whose rows don't say it themselves (`is_demo`)."""
    ids = [str(i) for i in ids if i]
    return await ids_of(db, "SELECT record_id FROM sample_records WHERE tenant_id = :t AND record_id = ANY(:ids)",
                        t=bound_tenant_id(), ids=ids) if ids else set()


async def mark_flagged(db: AsyncSession, tid: uuid.UUID) -> None:
    """After seeding: how every record with `is_demo` looks now."""
    await db.flush()
    for t in tables().values():
        if t.flagged and t.compared:
            await mark(db, tid, t.name, list(await ids_of(db, f"SELECT id FROM {t.name} WHERE tenant_id = :t AND is_demo", t=tid)))  # noqa: S608


@dataclass
class Plan:
    """Ids to delete and to keep, per table, and what the modules worked out about the rest."""
    samples: dict[str, set] = field(default_factory=dict)
    remove: dict[str, set] = field(default_factory=dict)
    keep: dict[str, set] = field(default_factory=dict)
    facts: dict[str, Any] = field(default_factory=dict)
    notes: dict[str, dict] = field(default_factory=dict)
    blocked: str | None = None
    blocked_en: str | None = None
    parts: list[tuple[str, str, str]] = field(default_factory=list)  # (record's table, table of its part, column)

    def hold(self, table: str, record_id) -> None:
        """Keep this one too. For a record that points at no other sample: what it needs was settled before."""
        if record_id in self.remove.get(table, ()):
            self.remove[table].discard(record_id)
            self.keep[table].add(record_id)

    @property
    def token(self) -> str:
        """Changes when what would be removed, or kept, changes."""
        return hashlib.sha256(json.dumps(_plain([self.remove, self.keep, self.facts])).encode()).hexdigest()[:32]

    def counts(self, which: str) -> dict[str, int]:
        return {t: len(ids) for t, ids in getattr(self, which).items() if ids and not tables()[t].always_kept}

    @property
    def empty(self) -> bool:
        return not any(self.samples.values())


def _plain(value):
    if isinstance(value, dict):
        return sorted([str(k), _plain(v)] for k, v in value.items())
    if isinstance(value, (set, frozenset)):
        return sorted(map(str, value))
    return [_plain(v) for v in value] if isinstance(value, (list, tuple)) else str(value)


async def ids_of(db: AsyncSession, sql: str, **params) -> set:
    return set((await db.execute(text(sql), params)).scalars().all())


async def references(db: AsyncSession) -> dict[str, list[tuple[str, str, bool]]]:
    """Every column of the database that points at a table of samples, by a foreign key, or by its usual
    name and the type of its id: {table: [(table, column, whether that table has tenant_id)]}."""
    known = tables()
    several = [(to, name, col) for s in modules().values() for name, col, targets in s.pointers for to in targets]
    rows = (await db.execute(text("""
        WITH live AS (
            SELECT k.oid, k.relname::text AS name, a.attname::text AS col, a.attnum, a.atttypid AS type
            FROM pg_class k JOIN pg_attribute a ON a.attrelid = k.oid AND a.attnum > 0 AND NOT a.attisdropped
            WHERE k.relnamespace = 'public'::regnamespace AND k.relkind IN ('r', 'p')),
        targets AS (
            SELECT t.name AS target, t.col, l.oid, l.type
            FROM unnest(CAST(:names AS text[]), CAST(:cols AS text[])) AS t(name, col) JOIN live l ON l.name = t.name AND l.col = 'id'),
        found AS (
            SELECT t.target, l.name, l.col FROM targets t JOIN live l ON l.col = t.col AND l.type = t.type
            UNION SELECT t.target, l.name, l.col
            FROM targets t JOIN pg_constraint c ON c.contype = 'f' AND c.confrelid = t.oid AND cardinality(c.conkey) = 1
                 JOIN live l ON l.oid = c.conrelid AND l.attnum = c.conkey[1]
            UNION SELECT * FROM unnest(CAST(:to AS text[]), CAST(:from AS text[]), CAST(:by AS text[])))
        SELECT f.target, f.name, f.col, EXISTS (SELECT 1 FROM live l WHERE l.name = f.name AND l.col = 'tenant_id') AS scoped
        FROM found f ORDER BY 1, 2, 3
    """), {"names": list(known), "cols": [t.column for t in known.values()],
           "to": [s[0] for s in several], "from": [s[1] for s in several], "by": [s[2] for s in several]})).all()
    out: dict[str, list[tuple[str, str, bool]]] = {name: [] for name in known}
    for r in rows:
        out[r.target].append((r.name, r.col, r.scoped))
    return out


def in_order(refs: dict[str, list[tuple[str, str, bool]]]) -> list[str]:
    """The tables of samples, each after the ones whose records, or parts of them, point at it."""
    owner = {part: t.name for t in tables().values() for part, _ in t.parts}
    return list(TopologicalSorter({to: sorted({owner.get(name, name) for name, *_ in refs[to]} & refs.keys() - {to})
                                   for to in sorted(refs)}).static_order())


async def _used(db: AsyncSession, tid: uuid.UUID, table: Table, refs: list[tuple[str, str, bool]], plan: Plan) -> set:
    """Those of the table's samples that a record which stays points at."""
    ids, used = plan.samples[table.name], set()
    apart = {name for s in modules().values() for name in s.passive} | {name for name, _ in table.parts}
    echoes = dict(e for s in modules().values() for e in s.echoes)
    for name, col, scoped in refs:
        if name in apart or used >= ids:
            continue
        where, params = [f'"{col}" = ANY(:ids)'], {"ids": list(ids)}
        if name in echoes:
            where.append(f"NOT ({echoes[name]})")
        if scoped:
            where.append("tenant_id = :t")
            params["t"] = tid
        if gone := ids if name == table.name else plan.remove.get(name):
            where.append("NOT id = ANY(:gone)")
            params["gone"] = list(gone)
        for n, (owner, part, by) in enumerate(plan.parts):
            if part == name and plan.remove.get(owner):
                where.append(f'("{by}" IS NULL OR NOT "{by}" = ANY(:owner{n}))')
                params[f"owner{n}"] = list(plan.remove[owner])
        used |= await ids_of(db, f'SELECT DISTINCT "{col}" FROM "{name}" WHERE {" AND ".join(where)}', **params)  # noqa: S608
    return used


async def _edited(db: AsyncSession, tid: uuid.UUID, table: str) -> set:
    """Samples of `table` that are no longer as they were made."""
    return await ids_of(db, f"""
        SELECT x.id FROM sample_records r JOIN {table} x ON x.id::text = r.record_id AND x.tenant_id = r.tenant_id
        WHERE r.tenant_id = :t AND r.table_name = :table
          AND (r.state IS NULL OR EXISTS (SELECT 1 FROM jsonb_each(r.state) s
               WHERE jsonb_exists(to_jsonb(x), s.key) AND to_jsonb(x) -> s.key IS DISTINCT FROM s.value))
    """, t=tid, table=table)  # noqa: S608


async def _mentioned(db: AsyncSession, tid: uuid.UUID) -> set[str]:
    """Every id the workspace's settings and pages name: a product put on the site, one picked for a
    section, the branch its orders leave from…"""
    queries = (*_MENTIONS, *(q for s in modules().values() for q in s.mentions))
    return {i for value in (await db.execute(text(" UNION ALL ".join(queries)), {"t": tid})).scalars()
            for i in _UUID.findall((value or "").lower())}


def _which(t: Table) -> str:
    """The table's samples, as FROM … WHERE …, for the workspace :t."""
    if t.flagged:
        return f"FROM {t.name} x WHERE x.tenant_id = :t AND x.is_demo"
    return (f"FROM sample_records r JOIN {t.name} x ON x.id::text = r.record_id AND x.tenant_id = r.tenant_id "
            f"WHERE r.tenant_id = :t AND r.table_name = '{t.name}'")


async def summary(db: AsyncSession, tid: uuid.UUID) -> dict:
    """What the bar on every screen says: whether there is any sample data, and how much of what people
    meet first. `records`: the ids of the samples whose rows don't say so themselves, for their tag."""
    if not await db.scalar(text("SELECT " + " OR ".join(f"EXISTS (SELECT 1 {_which(t)})" for t in tables().values())), {"t": tid}):  # noqa: S608
        return {"any": False, "counts": {}, "records": {}}
    counts = (await db.execute(text(" UNION ALL ".join(
        f"SELECT '{t.name}', count(*) {_which(t)}" for t in tables().values() if t.headline)), {"t": tid})).all()  # noqa: S608
    records: dict[str, list[str]] = {}
    for table, rid in (await db.execute(text(" UNION ALL ".join(
            f"SELECT r.table_name, r.record_id {_which(t)}" for t in tables().values() if not t.flagged and t.tagged)), {"t": tid})).all():  # noqa: S608
        records.setdefault(table, []).append(rid)
    return {"any": True, "counts": {table: n for table, n in counts if n}, "records": records}


async def plan(db: AsyncSession, tid: uuid.UUID) -> Plan:
    """What removing the sample data would do now. Writes nothing."""
    out = Plan(parts=[(t.name, *part) for t in tables().values() for part in t.parts])
    for t in tables().values():
        out.samples[t.name] = await ids_of(db, f"SELECT x.id {_which(t)}", t=tid)
    if out.empty:
        return out
    refs, mentioned = await references(db), await _mentioned(db, tid)
    for name in in_order(refs):
        t, ids = tables()[name], out.samples[name]
        kept = set(ids) if t.always_kept else set()
        if ids and not t.always_kept:
            kept = await _used(db, tid, t, refs[name], out) | {i for i in ids if str(i) in mentioned}
            if t.compared:
                kept |= await _edited(db, tid, name)
            if t.changed:
                kept |= await t.changed(db, tid, ids)
        out.keep[name], out.remove[name] = ids & kept, ids - kept
    for module, s in modules().items():
        if s.plan:
            out.facts[module] = await s.plan(db, tid, out)
    return out


async def lock(db: AsyncSession, tid: uuid.UUID) -> bool:
    """Nothing new is recorded in the workspace until this transaction ends: every record points at its
    tenant row, so its insert waits for this lock. A till halfway through a sale may hold a row we need
    (a shelf) and wait for us in turn, and the database would stop one of the two: so we never wait
    while holding the workspace. We let go, the sale finishes, and we start again. False when the shop
    was never free."""
    needed = [*(_which(t) for t in tables().values()), *(q for s in modules().values() for q in s.touches)]
    for _ in range(_TRIES):
        try:
            async with db.begin_nested():
                await db.execute(text("SELECT id FROM tenants WHERE id = :t FOR UPDATE"), {"t": tid})
                for rows in needed:
                    await db.execute(text(f"SELECT 1 {rows} FOR UPDATE OF x NOWAIT"), {"t": tid})  # noqa: S608
            return True
        except DBAPIError as e:
            if getattr(e.orig, "sqlstate", None) != "55P03":  # lock_not_available
                raise
        await asyncio.sleep(0.05)
    return False


async def remove(db: AsyncSession, tid: uuid.UUID, p: Plan, user) -> None:
    """Carry out a plan made under `lock`. The caller commits."""
    async with AsyncExitStack() as stack:
        for module, s in modules().items():
            if s.around:
                await stack.enter_async_context(s.around(db, tid, p, p.facts.get(module), user))
        for table, going in p.remove.items():  # in the plan's order: what points at a record goes before it
            if not going:
                continue
            ids = list(going)
            for owner, part, by in p.parts:
                if owner == table:
                    await db.execute(text(f'DELETE FROM "{part}" WHERE tenant_id = :t AND "{by}" = ANY(:ids)'), {"t": tid, "ids": ids})  # noqa: S608
            n = (await db.execute(text(f"DELETE FROM {table} WHERE tenant_id = :t AND id = ANY(:ids)"), {"t": tid, "ids": ids})).rowcount  # noqa: S608
            if n != len(ids):
                raise RuntimeError(f"sample data: {n} of {len(ids)} rows of {table} removed")
        for module, s in modules().items():
            if s.remove:
                await s.remove(db, tid, p, p.facts.get(module), user)
        for table in (*(t.name for t in tables().values() if t.flagged), *(f for s in modules().values() for f in s.flagged)):
            await db.execute(text(f"UPDATE {table} SET is_demo = FALSE WHERE tenant_id = :t AND is_demo"), {"t": tid})  # noqa: S608
        await db.execute(text("DELETE FROM sample_records WHERE tenant_id = :t"), {"t": tid})
