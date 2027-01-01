"""How a workspace is composed (ADR-006 D2).

- At creation: `general`'s default modules plus the activity's (`base_modules`).
- Adding a module (`installable`): from `general`, the workspace's activity or its family, or a
  module of another activity that has a variant for this one; platform modules and connectors
  always; planned modules never.
- Turning a module off (`turn_off`) hides it and those that need it, and deletes nothing: turned on again, everything is
  where it was. What a person sees before that, and what stops it, is `shape.py`'s.
- What a module that is off left behind is deleted only when the shop asks (`delete_left`), after an export. Data of the
  core ERP modules (`general`) never is: everything else relies on it. Nothing is deleted by itself.
"""
from __future__ import annotations

import gzip
import importlib
import json
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import DateTime, LargeBinary, String, Table, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.catalog import activities, canonical_module, canonical_modules, family_of, stored_ids
from app.core.exceptions import Refusal
from app.db.base import Base
from app.framework import variants
from app.platform.tenancy.context import TenantScoped

ALWAYS = ("core",)


def system_modules() -> tuple[str, ...]:
    """Modules that are part of the ERP itself (manifest `system: true`, e.g. the site builder):
    always on in every workspace, never offered in the module centre or marketplace."""
    return tuple(sorted(i for i, m in _manifests().items() if m.get("system")))


def always_on() -> tuple[str, ...]:
    return (*ALWAYS, *system_modules())


class ModuleRetention(TenantScoped, Base):
    """What a module that is off left: kept hidden, or deleted (with an export)."""
    __tablename__ = "module_retention"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    module_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)  # kept, deleted, restored; purged: by the nightly job there was until r704
    removed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Neither written nor read. r704 and before delete what has a date here that passed, so it stays, empty, while one of them may run again.
    purge_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Delete now: a gzip JSON copy of the rows, kept with the record (works where files don't persist).
    export: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    removed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)


def _manifests() -> dict[str, dict]:
    from app.framework.loader import manifest_index

    return manifest_index()


def base_modules(activity_id: str | None) -> list[str]:
    """What a new workspace of this activity starts with."""
    acts = activities()
    act = variants.activity(activity_id)
    return canonical_modules(["core", *system_modules(), *acts.get("general", {}).get("modules", []), *(act.get("modules") or [])])


def installable(module_id: str, activity_id: str | None) -> tuple[bool, str]:
    """Whether this workspace may add the module, and why not."""
    m = _manifests().get(module_id)
    if not m:
        return False, "الوحدة غير موجودة"
    if m.get("status") == "planned":
        return False, "الوحدة قيد التطوير ولم تُتح بعد"
    if m.get("kind") in ("platform", "integration") or module_id in ALWAYS:
        return True, ""
    home = m.get("activity", "general")
    act = variants.activity(activity_id).get("id") or activity_id
    if home in ("general", act) or module_id in base_modules(activity_id):
        return True, ""
    if act and family_of(home) and family_of(home) == family_of(act):
        return True, ""
    if act and act in variants.all_variants().get(module_id, {}):
        return True, ""
    return False, "هذه الوحدة لنشاط آخر وليس لها نسخة تناسب نشاط منشأتك"


def listed(module_id: str, activity_id: str | None) -> bool:
    """Whether «شكل الشغل» offers it to a shop without it: one it may add, from an activity that is
    open for sign-up (activity.json `offered`) or its own. What the shop has is listed whatever this says."""
    home = _manifests().get(module_id, {}).get("activity", "general")
    return installable(module_id, activity_id)[0] and (
        activities().get(home, {}).get("offered", True) or module_id in base_modules(activity_id))


def dependents(module_id: str, active: list[str]) -> list[str]:
    """Active modules that need this one, directly or through others."""
    manifests = _manifests()
    out: list[str] = []
    frontier = [module_id]
    while frontier:
        current = frontier.pop()
        for mid in active:
            if mid not in out and mid != module_id and current in manifests.get(mid, {}).get("dependencies", []):
                out.append(mid)
                frontier.append(mid)
    return out


def used_by_variants(module_id: str, activity_id: str | None) -> list[str]:
    """The modules whose variant in this activity uses this one ("inventory · pharmacy" uses batches): it
    can't be removed while the activity runs them."""
    return [mid for mid in variants.variants_for(activity_id) if module_id in (variants.variant(mid, activity_id).get("uses") or [])]


def module_tables(module_id: str) -> list[Table]:
    """The tables a module's models define, children before parents (safe delete order)."""
    from app.framework.loader import module_dirs

    path = module_dirs().get(module_id)
    if path is None:
        return []
    app_root = Path(__file__).resolve().parents[1]
    package = ".".join(("app", *path.relative_to(app_root).parts)) + "."
    names = {m.local_table.name for m in Base.registry.mappers if m.class_.__module__.startswith(package)}
    return [t for t in reversed(Base.metadata.sorted_tables) if t.name in names]


def going_with(module_id: str, active: list[str]) -> list[str]:
    """What goes when a module is turned off: itself first, then those that need it."""
    return [module_id, *dependents(module_id, active)]


def keeps_data(module_id: str) -> bool:
    """Core ERP data (general) is never deleted when its module is removed."""
    return _manifests().get(module_id, {}).get("activity", "general") == "general"


async def off_since(db: AsyncSession, module_id: str) -> datetime | None:
    """When a module that is off was last turned off; None: this workspace never had it."""
    from app.platform.tenancy.context import bound_tenant_id

    return await db.scalar(text("SELECT max(removed_at) FROM module_retention WHERE tenant_id = :t AND module_id = ANY(:m) AND mode <> 'restored'"),
                           {"t": bound_tenant_id(), "m": stored_ids(module_id)})


def unfinished() -> dict[str, str]:
    """The `open_work.py` of each module that has one."""
    from app.framework.loader import code_in, module_dirs

    return {mid: dotted for mid, path in sorted(module_dirs().items()) if (dotted := code_in(path, "open_work"))}


async def open_work(db: AsyncSession, going: list[str]) -> list[dict]:
    """What is unfinished in the modules that go, in their own words: `async def open_work(db)` in a module's open_work.py,
    each {"text", "text_en"}, with `names` before it (whose, and in which branch), `at` for the `{at}` in it, and `to` with
    `open` and `open_en` for where to finish it."""
    found = unfinished()
    return [{**work, "module": mid} for mid in going if mid in found
            for work in await importlib.import_module(found[mid]).open_work(db)]


def _json(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (Decimal, uuid.UUID)):
        return str(value)
    return value


async def _export(db: AsyncSession, tenant_id, module_ids: list[str]) -> bytes:
    """A gzip JSON copy of the modules' rows for this workspace (the backup before deleting)."""
    dump: dict = {"tenant_id": str(tenant_id), "exported_at": datetime.now(UTC).isoformat(), "tables": {}}
    for mid in module_ids:
        for table in module_tables(mid):
            if "tenant_id" not in table.c:
                continue
            rows = (await db.execute(text(f"SELECT * FROM {table.name} WHERE tenant_id = :t"),
                                     {"t": tenant_id})).mappings().all()
            dump["tables"][table.name] = [{k: _json(v) for k, v in r.items()} for r in rows]
    return gzip.compress(json.dumps(dump, ensure_ascii=False).encode())


async def _delete_data(db: AsyncSession, tenant_id, module_ids: list[str], user_id=None) -> None:
    """Delete what these modules recorded. Each leaves a line in the audit trail with how many of each kind went: the
    module's own logs go with it. First what another module holds of it goes (`before_deleting` in its switching.py). Without `user_id` nobody pressed: the activity changed, and its owner chose so."""
    from app.framework.loader import code_in, module_dirs
    from app.framework.shape import records
    from app.platform.audit.service import log

    for mid in module_ids:
        if keeps_data(mid):
            continue
        if went := await records(db, mid, tenant_id):
            await log(db, "module", "data_deleted", user_id, None if user_id else "ميزان", changes={"module": mid, **went}, tenant_id=tenant_id)
        dotted = code_in(module_dirs()[mid], "switching") if mid in module_dirs() else None
        if dotted and (first := getattr(importlib.import_module(dotted), "before_deleting", None)):
            await first(db)
        for table in module_tables(mid):
            if "tenant_id" in table.c:
                await db.execute(text(f"DELETE FROM {table.name} WHERE tenant_id = :t"), {"t": tenant_id})


async def delete_files(db: AsyncSession, module_ids: list[str]) -> None:
    """The private files of modules whose data was deleted (`FILES` in switching.py). Called last, when only the commit is
    left: a file can't be brought back, and one that can't be deleted refuses all of it."""
    from app.framework.files import remove_private
    from app.framework.shape import files_of

    await db.flush()
    if kinds := [kind for mid in module_ids if not keeps_data(mid) for kind in files_of(mid)]:
        await remove_private(db, kinds)


async def turn_off(db: AsyncSession, tenant, module_id: str, user_id, at: datetime | None = None) -> list[str]:
    """Turn a module off with those that need it; answers all that went. Nothing is deleted. `at`: when, for one of several
    turned off together, since what has the same time stopped because of the same one (`stopped`)."""
    active = canonical_modules(tenant.active_modules or [])
    if module_id in always_on() or module_id not in active:
        raise HTTPException(409, "الجزء ده مابيتقفلش من هنا")
    going = going_with(module_id, active)
    activity = variants.activity(tenant.sector).get("id") or tenant.sector
    if kept := next((mid for mid in going if used_by_variants(mid, activity)), None):
        part = _manifests()[kept]
        raise Refusal(409, f"«{part['name']}» مابيتقفلش، لأن نشاط المحل بيعتمد عليه.",
                      f"“{part.get('name_en') or part['name']}” can't be turned off, because your business's activity depends on it.")
    tenant.active_modules = [m for m in active if m not in going]
    for mid in going:
        await db.execute(text("DELETE FROM module_retention WHERE tenant_id = :t AND module_id = ANY(:m) AND mode = 'kept'"),
                         {"t": tenant.id, "m": stored_ids(mid)})
        db.add(ModuleRetention(module_id=mid, mode="kept", removed_by=user_id, **({"removed_at": at} if at else {})))
    return going


async def has_left(db: AsyncSession, module_id: str) -> bool:
    """Whether there is any row of the module's own in this workspace."""
    from app.platform.tenancy.context import bound_tenant_id

    for table in module_tables(module_id):
        if "tenant_id" in table.c and await db.scalar(text(f"SELECT EXISTS (SELECT 1 FROM {table.name} WHERE tenant_id = :t)"),
                                                      {"t": bound_tenant_id()}):
            return True
    return False


async def delete_left(db: AsyncSession, tenant, module_id: str, user_id) -> None:
    """Delete what a module that is off left, its files too, and keep a copy of its records. The caller commits, and does nothing before that."""
    if keeps_data(module_id) or module_id in canonical_modules(tenant.active_modules or []):
        raise HTTPException(409, "البيانات دي مابتتمسحش")
    export = await _export(db, tenant.id, [module_id])
    await _delete_data(db, tenant.id, [module_id], user_id)
    off = await off_since(db, module_id)
    await db.execute(text("DELETE FROM module_retention WHERE tenant_id = :t AND module_id = ANY(:m) AND mode = 'kept'"),
                     {"t": tenant.id, "m": stored_ids(module_id)})
    db.add(ModuleRetention(module_id=module_id, mode="deleted", removed_by=user_id, export=export, **({"removed_at": off} if off else {})))
    await delete_files(db, [module_id])


async def stopped(db: AsyncSession) -> dict[str, set[str]]:
    """The modules that are off with their data kept, each with those that stopped at the same time. One turning-off is
    one transaction, and `removed_at` is when it began, so what stopped together has the same one."""
    from app.platform.tenancy.context import bound_tenant_id

    rows = (await db.execute(text("SELECT module_id, mode, removed_at FROM module_retention WHERE tenant_id = :t"),
                             {"t": bound_tenant_id()})).all()
    return {canonical_module(r.module_id): {canonical_module(o.module_id) for o in rows if o.removed_at == r.removed_at}
            for r in rows if r.mode == "kept"}


def coming_back(adding: list[str], active: list[str], off: dict[str, set[str]], activity_id: str | None) -> list[str]:
    """What comes back with the modules being turned on: those that stopped only because one they need did, once all they
    need is on. One the shop stopped itself stays off, and so does one whose data it deleted. `off`: from `stopped`."""
    from app.framework.activation import with_dependencies

    needs = {mid: set(with_dependencies([mid])) - {mid} for mid in off if installable(mid, activity_id)[0]}
    back = [mid for mid, needed in needs.items()
            if mid not in active and mid not in adding and needed & off[mid] and needed & set(adding)]
    while short := [mid for mid in back if needs[mid] - {*active, *adding, *back}]:
        back = [mid for mid in back if mid not in short]
    return back


async def restore_on_install(db: AsyncSession, module_id: str) -> bool:
    """The module is on again, and with it what it had: it was only hidden."""
    from app.platform.tenancy.context import bound_tenant_id

    res = await db.execute(text(
        "UPDATE module_retention SET mode = 'restored' WHERE tenant_id = :t AND module_id = ANY(:m) AND mode = 'kept' RETURNING id"
    ), {"t": bound_tenant_id(), "m": stored_ids(module_id)})
    return res.first() is not None
