"""Stages (ERP-GAPS G3): the steps a record moves through, shipped by activity variants.

A record type declares its stage set in its module's standard variant (`variant.json`
"stages": {"website_order": [...]}); an activity's variant of that module replaces the whole set. Of a record in
ONE_LIST it chooses the words, the order and which stages it shows, and adds none of its own.
Each stage: `id`, `name` / `name_en`, `customer_name` / `customer_name_en` (what customers read for it when that isn't
the team's name: «مستني موافقة العميل» is «بانتظار موافقتك» to them), `kind` (open, active, waiting, done, cancelled), `public`
(the step of the visitor's status rail it shows as, or null to keep it from visitors), `notify`
(the customer is told when a record reaches it, G7) and `required` (can't be hidden; the first
stage, where records start, is always required). A closed stage (done, cancelled) is always seen by
customers, since it is how they learn how things ended: declared null, it has no step of its own
and reads as the step before it.

The workspace renames stages (AR/EN; its name is then everyone's), hides those that aren't required and chooses which of the
others its customers see (workspace_stages). It doesn't build pipelines, and ids never change, so
reports and the public rail stay stable.

A record's history starts when its moves began to be recorded on this database (HISTORY_FROM): a
record older than that has no moves from before it, and the screens say so instead of guessing.

Moves: forward to any later visible stage; back one visible open stage, with a note; cancel from any
stage that isn't closed (done or cancelled). Anything else is refused. Every move writes an event
(record_stage_events): who, when, from and to, a note for the customer and one for the team.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import Boolean, DateTime, Index, String, Text, UniqueConstraint, func, select, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.framework import variants
from app.framework.manifest import STAGE_KINDS
from app.platform.tenancy.context import TenantScoped

KINDS = STAGE_KINDS
CLOSED = ("done", "cancelled")

# The records that move through stages, with their names on the settings screen.
RECORD_LABELS = {
    "website_order": ("طلبات الموقع", "Website orders"),
    "repair_ticket": ("تذاكر الصيانة", "Repair tickets"),
    "service_request": ("طلبات الخدمة", "Service requests"),
    "appointment": ("المواعيد", "Appointments"),
    "return_request": ("طلبات الإرجاع", "Return requests"),
}

# Records whose stages are one list in every activity, its module's standard set: a shop that changes activity finds its
# records at stages the new one knows. One the activity doesn't show takes no more of them, but those already at it are still
# named, found and counted: open or closed, as the list says.
ONE_LIST = ("repair_ticket",)

# Records the platform keeps for a module: they are there only while it is on.
KEPT_FOR = {"website_order": "website"}

# The messages a refused move answers with (409; 422 when something is missing).
UNKNOWN = "مرحلة غير معروفة"
SAME = "هو في المرحلة دي بالفعل"
HIDDEN = "المرحلة دي مخفية في الإعدادات"
CLOSED_MOVE = "اتقفل خلاص: يرجع مرحلة واحدة بس، بملاحظة"
FINAL = "اتلغى خلاص، مايتحركش تاني"
ONE_BACK = "الرجوع مرحلة واحدة بس"
NOTE_NEEDED = "اكتب سبب الرجوع في ملاحظة"
ALWAYS_SEEN = "العميل لازم يشوف المرحلة دي، عشان يعرف إن الموضوع خلص أو اتلغى"

# The migration that began recording each record's moves; its row in the migrations ledger says when.
HISTORY_FROM = {"website_order": "v158_record_stages", "repair_ticket": "v167_repair_ticket_stages"}


# The same tables v158 makes (M0-03): the ids' database default is declared here; tenant_id's comes
# from v158, since the TenantScoped mixin can't declare one.
class WorkspaceStage(TenantScoped, Base):
    """A workspace's change to one of its activity's stages: a name, hidden, or seen by customers."""
    __tablename__ = "workspace_stages"
    __table_args__ = (UniqueConstraint("tenant_id", "record", "stage_id", name="uq_workspace_stages_stage"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
                                          server_default=text("gen_random_uuid()"))
    record: Mapped[str] = mapped_column(String(32), nullable=False)
    stage_id: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str | None] = mapped_column(String(64))
    name_en: Mapped[str | None] = mapped_column(String(64))
    hidden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    # None: as the activity says; False: kept from customers; True: shown to them.
    customer_sees: Mapped[bool | None] = mapped_column(Boolean)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class StageEvent(TenantScoped, Base):
    """One move of a record between stages."""
    __tablename__ = "record_stage_events"
    __table_args__ = (Index("ix_record_stage_events_record", "tenant_id", "record", "record_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4,
                                          server_default=text("gen_random_uuid()"))
    record: Mapped[str] = mapped_column(String(32), nullable=False)
    record_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    from_stage: Mapped[str | None] = mapped_column(String(32))
    to_stage: Mapped[str] = mapped_column(String(32), nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    user_name: Mapped[str | None] = mapped_column(String(128))
    public_note: Mapped[str | None] = mapped_column(Text)
    internal_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def check_set(stages) -> list[str]:
    """What is wrong with a declared stage set (empty when it's usable): the same check a
    developer's activity package gets (framework/manifest.py)."""
    from app.framework.manifest import stage_set_problems

    return stage_set_problems(stages)


def stage_records() -> dict[str, str]:
    """record -> the module whose standard variant declares its stages."""
    out: dict[str, str] = {}
    for module_id, of_module in variants.all_variants().items():
        for record in ((of_module.get("standard") or {}).get("stages") or {}):
            out.setdefault(record, module_id)
    return out


def records_on(active) -> list[str]:
    """The records with stages in a workspace whose modules on are `active`."""
    from app.framework.screens import installed

    return sorted(r for r, module in stage_records().items() if installed(KEPT_FOR.get(r, module), active))


def declared(record: str, activity_id: str | None) -> list[dict]:
    """The record's stage set for an activity: its variant's when it ships one, else the module's."""
    module_id = stage_records().get(record)
    if module_id is None:
        return []
    chosen = (variants.variant(module_id, activity_id).get("stages") or {}).get(record)
    standard = ((variants.all_variants()[module_id].get("standard") or {}).get("stages") or {}).get(record)
    out = [_normal(s, i) for i, s in enumerate(chosen or standard or [])]
    if chosen and record in ONE_LIST:
        _add_unshown(out, [_normal(s, i) for i, s in enumerate(standard or [])])
    for i, s in enumerate(out):
        if not s["shown"]:
            s["public"] = out[i - 1]["public"]
        if s["kind"] in CLOSED and s["public"] is None:
            s["public"] = next((p["public"] for p in reversed(out[:i]) if p["public"] is not None), 1)
    return out


def _add_unshown(stages: list[dict], everyone: list[dict]) -> None:
    """The stages of the one list an activity leaves out, each after the one it follows there."""
    for i, s in enumerate(everyone):
        ids = [m["id"] for m in stages]
        if s["id"] not in ids:
            before = next((p["id"] for p in reversed(everyone[:i]) if p["id"] in ids), ids[0])
            stages.insert(ids.index(before) + 1, {**s, "shown": False})


def _normal(s: dict, i: int) -> dict:
    return {"id": s["id"], "name": s["name"], "name_en": s.get("name_en") or None, "customer_name": s.get("customer_name") or None,
            "customer_name_en": s.get("customer_name_en") or None, "kind": s.get("kind", "active"),
            "public": s.get("public"), "notify": bool(s.get("notify")), "required": bool(s.get("required")) or i == 0,
            "shown": s.get("shown", True)}


def _effective_step(stages: list[dict], i: int, sees: bool | None) -> int | None:
    declared_step = stages[i]["public"]
    if stages[i].get("kind") in CLOSED:
        # Always seen: a workspace's "not seen" stored before that was refused doesn't count.
        sees = True
    if sees is None:
        return declared_step
    if not sees:
        return None
    if declared_step is not None:
        return declared_step
    # Shown though the activity keeps it from visitors: it reads as the step before it.
    return next((s["public"] for s in reversed(stages[:i]) if s["public"] is not None), 1)


async def overrides(db: AsyncSession, record: str) -> dict[str, WorkspaceStage]:
    rows = (await db.execute(select(WorkspaceStage).where(WorkspaceStage.record == record))).scalars().all()
    return {r.stage_id: r for r in rows}


async def stages_for(db: AsyncSession, record: str, activity_id: str | None = None, *,
                     include_hidden: bool = True) -> list[dict]:
    """The record's stages as the bound workspace runs them: declared, then renamed, hidden or
    shown to customers. Each also carries what was declared, and whether the workspace changed it."""
    if activity_id is None:
        from app.framework.hooks import workspace_activity

        activity_id = await workspace_activity(db)
    base = declared(record, activity_id)
    mine = await overrides(db, record)
    out = []
    for i, s in enumerate(base):
        row = mine.get(s["id"])
        out.append({**s,
                    "name": (row.name if row and row.name else s["name"]),
                    "name_en": (row.name_en if row and row.name_en else s["name_en"]),
                    # The workspace's own name is for everyone.
                    "customer_name": None if row and row.name else s["customer_name"],
                    "customer_name_en": None if row and row.name_en else s["customer_name_en"],
                    "hidden": not s["shown"] or bool(row and row.hidden and not s["required"]),
                    "public": _effective_step(base, i, row.customer_sees if row else None),
                    "declared": {"name": s["name"], "name_en": s["name_en"], "public": s["public"]},
                    "changed": row is not None})
    return out if include_hidden else [s for s in out if not s["hidden"]]


def check_move(stages: list[dict], current: str | None, target: str, *, note: str | None = None) -> str:
    """Whether a record at `current` may move to `target`: "forward", "back" or "cancel", or an
    HTTPException saying why not. A record whose stage left the set may move to any visible stage."""
    ids = [s["id"] for s in stages]
    if target not in ids:
        raise HTTPException(422, UNKNOWN)
    if target == current:
        raise HTTPException(409, SAME)
    to = stages[ids.index(target)]
    if to["hidden"]:
        raise HTTPException(409, HIDDEN)
    if current not in ids:
        return "cancel" if to["kind"] == "cancelled" else "forward"
    i, j = ids.index(current), ids.index(target)
    now = stages[i]
    if now["kind"] == "cancelled":
        raise HTTPException(409, FINAL)
    if to["kind"] == "cancelled":
        if now["kind"] in CLOSED:
            raise HTTPException(409, CLOSED_MOVE)
        return "cancel"
    if j > i:
        if now["kind"] in CLOSED:
            raise HTTPException(409, CLOSED_MOVE)
        return "forward"
    previous = next((k for k in range(i - 1, -1, -1)
                     if not stages[k]["hidden"] and stages[k]["kind"] not in CLOSED), None)
    if j != previous:
        raise HTTPException(409, ONE_BACK)
    if not (note or "").strip():
        raise HTTPException(422, NOTE_NEEDED)
    return "back"


def _read(st: dict, *, customer: bool = True) -> dict:
    """A stage's names as its customer, or the team, reads them."""
    return ({"name": st.get("customer_name") or st["name"], "name_en": st.get("customer_name_en") or st["name_en"]} if customer
            else {"name": st["name"], "name_en": st["name_en"]})


def _trim(note: str | None, limit: int = 1000) -> str | None:
    note = (note or "").strip()
    return note[:limit] or None


def can_follow(stages: list[dict], current: str | None, target: str) -> bool:
    """Whether a module's own rule may move a record from `current` to `target` (a price the customer is
    asked about again): any visible open stage from any open one, whatever their order."""
    now, to = by_id(stages, current), by_id(stages, target)
    return bool(now and to and now is not to and not to["hidden"] and not {now["kind"], to["kind"]} & set(CLOSED))


async def move(db: AsyncSession, record: str, record_id: uuid.UUID, current: str | None, target: str, *,
               user=None, public_note: str | None = None, internal_note: str | None = None,
               stages: list[dict] | None = None, follows: bool = False) -> dict:
    """Check and record a move: writes its event and tells the workspace's modules ("stage.moved").
    Returns the stage moved to; the caller sets the record's stage and commits. `follows`: the move
    comes from the module's own rule, checked by can_follow, not from a person choosing a stage."""
    stages = stages if stages is not None else await stages_for(db, record)
    if follows and can_follow(stages, current, target):
        ids = [s["id"] for s in stages]
        how = "forward" if ids.index(target) > ids.index(current) else "back"
    else:
        how = check_move(stages, current, target, note=(internal_note or "") + (public_note or ""))
    db.add(StageEvent(record=record, record_id=record_id, from_stage=current, to_stage=target,
                      user_id=getattr(user, "id", None), user_name=getattr(user, "full_name", None),
                      public_note=_trim(public_note), internal_note=_trim(internal_note)))
    stage = next(s for s in stages if s["id"] == target)
    from app.framework.events import notify

    await notify("stage.moved", db, record=record, record_id=record_id, stage=stage, previous=current, how=how,
                 public_note=_trim(public_note), user_id=getattr(user, "id", None))
    return {**stage, "how": how}


async def history_start(db: AsyncSession, record: str) -> datetime | None:
    """When this database began recording the record's moves (None when the ledger doesn't say)."""
    from app.models.schema_migration import SchemaMigration

    migration = HISTORY_FROM.get(record)
    if migration is None:
        return None
    return await db.scalar(select(SchemaMigration.applied_at).where(SchemaMigration.id == migration))


async def history(db: AsyncSession, record: str, record_id: uuid.UUID, *, for_customer: bool = False,
                  stages: list[dict] | None = None) -> list[dict]:
    """A record's moves, newest first. For the customer: only moves to stages they see, with the
    public note and no names of the team."""
    rows = (await db.execute(select(StageEvent).where(StageEvent.record == record, StageEvent.record_id == record_id)
                             .order_by(StageEvent.created_at.desc(), StageEvent.id))).scalars().all()
    named = {s["id"]: s for s in (stages if stages is not None else await stages_for(db, record))}
    out = []
    for e in rows:
        to = named.get(e.to_stage)
        if for_customer and (to is None or to["public"] is None):
            continue
        item = {"to": e.to_stage, "from": e.from_stage, "name": e.to_stage, "name_en": None,
                **(_read(to, customer=for_customer) if to else {}), "public_note": e.public_note,
                "at": e.created_at.isoformat() if e.created_at else None}
        if not for_customer:
            item.update(user_name=e.user_name, internal_note=e.internal_note)
        out.append(item)
    return out


def moves_from(stages: list[dict], current: str) -> list[dict]:
    """Where a record at `current` may go: each visible stage the rules allow, and how."""
    out = []
    for st in stages:
        try:
            how = check_move(stages, current, st["id"], note="-")
        except HTTPException:
            continue
        out.append({"id": st["id"], "how": how})
    return out


def stage_out(st: dict) -> dict:
    """A stage as the screens read it."""
    return {k: st[k] for k in ("id", "name", "name_en", "kind", "public", "hidden", "required")}


def stage_names(stages: list[dict], known: tuple[str, ...]) -> dict[str, dict]:
    """The names a screen can't say in its own words: the stages the workspace renamed, and those of
    an activity's set the screen has no words for (`known`: the ids it has)."""
    return {st["id"]: {"name": st["name"], "name_en": st["name_en"]} for st in stages
            if st["id"] not in known or st.get("declared", {}).get("name", st["name"]) != st["name"]}


def rail(stages: list[dict], current: str | None) -> dict:
    """The visitor's status rail: one step per public step number (named after the first visible
    stage on it), which are done, and the current one. A cancelled record says so."""
    shown = [s for s in stages if not s["hidden"] and s["public"] is not None and s["kind"] != "cancelled"]
    steps: dict[int, dict] = {}
    for s in sorted(shown, key=lambda s: s["public"]):
        steps.setdefault(s["public"], {"step": s["public"], **_read(s)})
    ids = [s["id"] for s in stages]
    at = stages[ids.index(current)] if current in ids else None
    reached = None
    if at is not None:
        reached = next((s["public"] for s in reversed(stages[: ids.index(current) + 1])
                        if s["public"] is not None and s["kind"] != "cancelled" and not s["hidden"]), None)
    out = [{**st, "done": reached is not None and st["step"] < reached, "current": st["step"] == reached}
           for st in steps.values()]
    cancelled = bool(at and at["kind"] == "cancelled")
    # What the visitor reads: the stage itself when they see it (or it's cancelled), else the step reached.
    if at is not None and (cancelled or (at["public"] is not None and not at["hidden"])):
        label = _read(at)
    else:
        label = {k: steps[reached][k] for k in ("name", "name_en")} if reached in steps else None
    return {"steps": out, "cancelled": cancelled, "label": label}


def for_customer(stages: list[dict], current: str | None) -> dict | None:
    """The stage a customer reads for a record at `current`: itself when they see it (or it's
    cancelled), else the last stage before it they see; None when there is none. `renamed` says
    the workspace changed its name, so a site block's own wording for that stage gives way."""
    ids = [s["id"] for s in stages]
    if current not in ids:
        return None
    for st in reversed(stages[: ids.index(current) + 1]):
        if st["id"] == current and st["kind"] == "cancelled":
            break
        if st["public"] is not None and not st["hidden"] and st["kind"] != "cancelled":
            break
    else:
        return None
    return {"id": st["id"], **_read(st),
            "renamed": st.get("declared", {}).get("name", st["name"]) != st["name"]
            or st.get("declared", {}).get("name_en", st["name_en"]) != st["name_en"]}


def by_id(stages: list[dict], stage_id: str | None) -> dict | None:
    return next((s for s in stages if s["id"] == stage_id), None)
