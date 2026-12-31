"""Repairs: the branch a ticket's device is in: the one that took it in, or the one it was sent to since. A shop with one
branch is never asked about it nor shown it. Everyone sees every branch's tickets, unless the shop keeps each branch to its
own (`own_branch_only`, settings.json)."""
from __future__ import annotations

import json
import uuid

from fastapi import HTTPException
from sqlalchemy import ColumnElement, or_, text, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.framework.loader import registry
from app.platform.permissions.branches import must_work_in, readable, several
from app.platform.tenancy.context import bound_tenant_id

NOT_A_BRANCH = "الفرع ده مش موجود أو موقوف. اختار فرع تاني."


async def of_shop(db: AsyncSession) -> list:
    """The shop's branches by name (id, name, is_active), the stopped ones too: an old ticket may be in one."""
    return list((await db.execute(text("SELECT id, name, is_active FROM warehouses WHERE tenant_id = :t ORDER BY name"), {"t": bound_tenant_id()})).all())


def active(branches: list) -> list[dict]:
    """The branches to choose from; none in a shop that works in one."""
    now = [{"id": b.id, "name": b.name} for b in branches if b.is_active]
    return now if len(now) > 1 else []


def names(branches: list) -> dict[uuid.UUID, str]:
    """What each ticket's branch is called; empty in a shop that works in one."""
    return {b.id: b.name for b in branches} if active(branches) else {}


async def each_its_own(db: AsyncSession) -> bool:
    """The shop keeps each branch to its own tickets. Only while it has several open: one that closed its second branch has no
    switch left to turn this off by."""
    return bool((await registry.get_settings(db, "repairs"))["values"].get("own_branch_only")) and await several(db)


async def seen_by(db: AsyncSession, user) -> tuple[uuid.UUID, ...] | None:
    """The branches whose tickets this person sees; None: every one's."""
    return (await readable(db, user)).warehouses if await each_its_own(db) else None


def among(column, seen: tuple[uuid.UUID, ...] | None) -> ColumnElement[bool]:
    """Those of the branches `seen`. A ticket no branch is known for is everybody's."""
    return true() if seen is None else or_(column.is_(None), column.in_(seen))


async def for_new(db: AsyncSession, asked: uuid.UUID | None, user) -> uuid.UUID | None:
    """The branch that takes a device in: the one the desk works in now (`asked`), else the only one it can be. None when
    that isn't sure: an app from before this doesn't say, and the person works in several."""
    open_ = {b.id for b in await of_shop(db) if b.is_active}
    if asked is not None:
        if asked not in open_:
            raise HTTPException(status_code=422, detail=NOT_A_BRANCH)
        await must_work_in(db, user, asked)
        return asked
    if len(open_) > 1:
        open_ &= set((await db.execute(text("SELECT warehouse_id FROM user_warehouses WHERE user_id = :u"), {"u": user.id})).scalars())
    return open_.pop() if len(open_) == 1 else None


async def moves(db: AsyncSession, record: str, ticket_id: uuid.UUID) -> list[dict]:
    """Each time a ticket's device was sent to another branch, or its missing branch was set, newest first: who, when, from
    and to. The activity log keeps them (service.move_branch), by the names the branches had then."""
    rows = (await db.execute(text(
        "SELECT details, user_name, created_at FROM audit_log WHERE tenant_id = :t AND entity_type = :r AND entity_id = :i "
        "AND action_type = 'change_branch' ORDER BY created_at DESC, id"),
        {"t": bound_tenant_id(), "r": record, "i": ticket_id})).all()
    said = [(json.loads(r.details)["branch"], r) for r in rows]
    return [{"was": b["from"], "now": b["to"], "user_name": r.user_name, "at": r.created_at.isoformat()} for b, r in said]


async def to_collect(db: AsyncSession) -> dict[uuid.UUID, dict[str, str]]:
    """Where a customer may be told to come for a device: the open branches with their address and phone, in a shop of several."""
    rows = (await db.execute(text("SELECT id, name, address, phone FROM warehouses WHERE tenant_id = :t AND is_active"),
                             {"t": bound_tenant_id()})).all()
    return {r.id: {"name": r.name.strip(), "address": r.address.strip(), "phone": r.phone.strip()} for r in rows} if len(rows) > 1 else {}


async def moved_since_ready(db: AsyncSession, record: str, ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    """When each of these tickets' devices last changed branch after it was first ready: where its customer was told to come
    is no longer true."""
    rows = (await db.execute(text(
        "SELECT a.entity_id, max(a.created_at) AS at FROM audit_log a WHERE a.tenant_id = :t AND a.entity_type = :r "
        "AND a.entity_id = ANY(CAST(:ids AS uuid[])) AND a.action_type = 'change_branch' AND a.created_at > COALESCE((SELECT min(e.created_at) "
        "FROM record_stage_events e WHERE e.tenant_id = :t AND e.record = :r AND e.record_id = a.entity_id AND e.to_stage = 'ready'), '-infinity') "
        "GROUP BY a.entity_id"),
        {"t": bound_tenant_id(), "r": record, "ids": [str(i) for i in ids]})).all() if ids else []
    return {r.entity_id: r.at.isoformat() for r in rows}
