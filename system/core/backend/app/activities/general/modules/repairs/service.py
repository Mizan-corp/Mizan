"""Repairs: business logic. Each function does one operation in one transaction."""
from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import ColumnElement, and_, false, func, not_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.repairs import branch as B
from app.activities.general.modules.repairs import parts, private
from app.activities.general.modules.repairs import prices as P
from app.activities.general.modules.repairs import returns as R
from app.activities.general.modules.repairs import warranty as W
from app.activities.general.modules.repairs.models import RepairPrice, RepairTicket
from app.activities.general.modules.repairs.schemas import BranchMoveIn, CancelIn, CustomerIn, PriceAnswerIn, PriceIn, StageMoveIn, TicketIn, WarrantyIn
from app.framework import fields as F
from app.framework import stages as S
from app.framework import variants
from app.framework.hooks import workspace_activity
from app.platform.audit.service import log as audit_log
from app.platform.messaging import consent, queue
from app.platform.notifications.write import isolated, notify_people
from app.platform.settings import countries
from app.platform.settings.countries import money, phone
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id, current_tenant_id

RECORD = "repair_ticket"
NOT_FOUND = "التذكرة غير موجودة"
NO_CANCEL = "مراحل الصيانة هنا مفيهاش مرحلة إلغاء"
NO_DEVICE = "اكتب الجهاز"
NO_NAME = "اكتب اسم العميل"
BRANCH_CLOSED = "التذكرة خلصت، فمش هينفع تنقلها لفرع تاني"
PRICE_CLOSED = "التذكرة خلصت، فمش هينفع تغيّر سعرها أو رد العميل عليه"
INSPECTION_AGREED = "العميل وافق على كشف قبل كده. اختار الأول: يتخصم من سعر الإصلاح ولا يتدفع فوقه"
INSPECTION_BILLED = "الكشف اتعمله فاتورة. رجّعها الأول عشان تحدد سعر الإصلاح"
SERVICE_GONE = "الخدمة اللي اخترتها اتوقفت أو اتغيّر سعرها. اختار تاني."
PRICE_CHANGED = "السعر اتغيّر من ساعة ما فتحت التذكرة. راجع السعر الجديد مع العميل الأول."
PRICE_ANSWER_FIRST = "المرحلة دي بتتغيّر لما تسجّل رد العميل على السعر. سجّله من خانة «السعر» في التذكرة."

# The standard ladder, whose places `step` keeps for the release before v167.
LADDER = ("received", "diagnosis", "waiting_parts", "repairing", "ready", "delivered")
# The tracking code is the visitor's key to the ticket: MNT- and 8 Crockford base32 characters from
# a cryptographic RNG (no I, L, O or U; never in sequence, so tickets can't be enumerated).
_CODE_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def new_code() -> str:
    return "MNT-" + "".join(secrets.choice(_CODE_ALPHABET) for _ in range(8))


def _tenant(user) -> uuid.UUID:
    tid = current_tenant_id.get() or user.tenant_id
    if not tid:
        raise HTTPException(status_code=400, detail="لا توجد مساحة عمل مرتبطة")
    return tid


async def stages_of(db: AsyncSession) -> list[dict]:
    """The repair tickets' stages as this workspace runs them (hidden ones too)."""
    return await S.stages_for(db, RECORD)


async def fields_of(db: AsyncSession) -> list[dict]:
    """The repair ticket's visible fields for this workspace."""
    return await F.fields_for(db, RECORD, await workspace_activity(db))


async def label_from(db: AsyncSession, fields: list[dict]) -> list[str]:
    """The fields the activity builds the device line from (the electronics variant: brand, then
    model), among the text fields this workspace shows."""
    keys = variants.setting("repairs", "device_label_from", await workspace_activity(db), []) or []
    shown = {f["key"] for f in fields if f["type"] == "text" and not f["sensitive"]}
    return [k for k in keys if isinstance(k, str) and k in shown]


def label_of(extra: dict, keys: list[str]) -> str:
    return " ".join(v.strip() for k in keys if isinstance(v := extra.get(k), str) and v.strip())[:255]


def step_of(stages: list[dict], stage_id: str) -> int:
    """The stage's place on the standard ladder or, for an activity's own stage, its public step's."""
    if stage_id in LADDER:
        return LADDER.index(stage_id)
    public = (S.by_id(stages, stage_id) or {}).get("public") or 1
    return max(0, min(int(public), len(LADDER)) - 1)


def out(t: RepairTicket, stages: list[dict], mask, price: RepairPrice | None, branches: dict[uuid.UUID, str], usual: int | None, before: dict[uuid.UUID, str]) -> dict:
    stage = t.stage or "received"
    return {
        "id": str(t.id), "tracking_code": t.tracking_code, "customer_name": t.customer_name,
        "customer_phone": t.customer_phone, "device_label": t.device_label, "fault": t.fault,
        "stage": stage, "step": t.step, "step_key": stage, "extra": mask(t.extra) or {},
        "branch": {"id": t.warehouse_id, "name": branches[t.warehouse_id]} if t.warehouse_id in branches else None,
        "price": P.out(price), "unbilled": t.unbilled_at and {"reason": t.unbilled_reason, "by": t.unbilled_by_name, "at": t.unbilled_at.isoformat()},
        "warranty": W.out(t, stages, price), "warranty_days": t.warranty_days or usual, "returned": R.out(t, before),
        "moves": S.moves_from(stages, stage), "public_note": t.public_note, "internal_note": t.internal_note,
        "cancelled": t.cancelled_at is not None,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
    }


async def _written(db: AsyncSession, t: RepairTicket, stages: list[dict], user) -> dict:
    await queue.offer(db, RECORD, t)
    await db.commit()
    return await _answer(db, t, stages, user)


async def written(db: AsyncSession, t: RepairTicket, user) -> dict:
    """Keep what the parts and invoice (bill.py) did to a ticket, and answer with it."""
    return await _written(db, t, await stages_of(db), user)


async def answer(db: AsyncSession, t: RepairTicket, user) -> dict:
    return await _answer(db, t, await stages_of(db), user)


async def _price(db: AsyncSession, t: RepairTicket) -> RepairPrice | None:
    return (await P.current(db, t.tenant_id, [t.id])).get(t.id)


async def _answer(db: AsyncSession, t: RepairTicket, stages: list[dict], user) -> dict:
    price = await _price(db, t)
    return {"ok": True, "item": out(t, stages, await F.masker(db, RECORD, None), price, B.names(await B.of_shop(db)), await W.usual(db), await R.codes(db, [t]))}


async def _in_use(db: AsyncSession, stages: list[dict], user) -> set[str]:
    """The hidden stages a ticket still stands at: from before the shop hid it, or from another activity."""
    hidden = [s["id"] for s in stages if s["hidden"]]
    return set((await db.scalars(select(RepairTicket.stage).where(
        RepairTicket.tenant_id == _tenant(user), RepairTicket.stage.in_(hidden)).distinct())).all()) if hidden else set()


async def _page(db: AsyncSession, stages: list[dict], fields: list[dict], branches: list, in_use: set[str] = frozenset()) -> dict:
    country = await countries.workspace_country(db)
    return {"phone": {**phone.rules(country), "wrong": phone.uncallable(country)},
            "stages": [{**S.stage_out(s), "notify": s["notify"], "in_use": s["id"] in in_use} for s in stages], "fields": fields, "label_from": await label_from(db, fields),
            "device_fields": await R.device_fields(db, fields),
            "branches": B.active(branches)}


async def own_ticket(db: AsyncSession, ticket_id: uuid.UUID, user, *, lock: bool = False) -> RepairTicket:
    stmt = select(RepairTicket).where(RepairTicket.id == ticket_id, RepairTicket.tenant_id == _tenant(user))
    ticket = (await db.execute(stmt.with_for_update() if lock else stmt)).scalar_one_or_none()
    # Of a branch this person doesn't see: as if there were none (platform/permissions/branches.py).
    if ticket is None or (ticket.warehouse_id and (seen := await B.seen_by(db, user)) is not None and ticket.warehouse_id not in seen):
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return ticket


OPEN = ("ready", "answer", "workshop")


async def _open(db: AsyncSession, stages: list[dict]) -> dict[str, ColumnElement[bool]]:
    """What puts an open ticket in each of OPEN. A shop names, hides and adds stages, so only what no shop can change is
    read: `ready` is a stage every shop keeps, and a price waits until the customer answers the last one given."""
    live = and_(RepairTicket.cancelled_at.is_(None), RepairTicket.stage.not_in([s["id"] for s in stages if s["kind"] in ("done", "cancelled")]))
    ready = RepairTicket.stage == "ready"
    unanswered = select(RepairPrice.decision.is_(None)).where(
        RepairPrice.tenant_id == RepairTicket.tenant_id, RepairPrice.ticket_id == RepairTicket.id
    ).order_by(RepairPrice.number.desc()).limit(1).correlate(RepairTicket).scalar_subquery()
    asked = func.coalesce(unanswered, false())
    if stage := (await P.stage_ids(db)).get(P.ASKED):  # an activity's own stage for it, which someone may pick by hand
        asked = or_(asked, RepairTicket.stage == stage)
    return {"ready": and_(live, ready), "answer": and_(live, not_(ready), asked), "workshop": and_(live, not_(ready), not_(asked))}


async def open_tickets(db: AsyncSession, user) -> dict[str, int]:
    where = await _open(db, await stages_of(db))
    counts = (await db.execute(select(*[func.count().filter(where[k]).label(k) for k in OPEN]).select_from(RepairTicket)
                               .where(RepairTicket.tenant_id == _tenant(user), B.among(RepairTicket.warehouse_id, await B.seen_by(db, user))))).one()
    return dict(counts._mapping)


async def list_tickets(db: AsyncSession, user, *, stage: str | None, now: str | None, search: str | None, unbilled: bool = False, returned: bool = False,
                       branch: uuid.UUID | None = None, page: int, page_size: int) -> dict:
    stages, fields = await stages_of(db), await fields_of(db)
    if stage and stage != "all" and S.by_id(stages, stage) is None:
        raise HTTPException(status_code=422, detail=S.UNKNOWN)
    seen = await B.seen_by(db, user)
    stmt = select(RepairTicket).where(RepairTicket.tenant_id == _tenant(user), B.among(RepairTicket.warehouse_id, seen))
    if stage and stage != "all":
        stmt = stmt.where(RepairTicket.stage == stage)
    if now:
        stmt = stmt.where((await _open(db, stages))[now])
    if unbilled:
        stmt = stmt.where(RepairTicket.unbilled_at.is_not(None))
    if returned:
        stmt = stmt.where(RepairTicket.returned_covered.is_(True))
    if branch:
        stmt = stmt.where(RepairTicket.warehouse_id == branch)
    if search and search.strip():
        like = f"%{search.strip()}%"
        stmt = stmt.where(or_(
            RepairTicket.tracking_code.ilike(like), RepairTicket.customer_phone.ilike(like),
            RepairTicket.device_label.ilike(like),
            # The fields the activity marks searchable (a serial or IMEI), each with its index.
            *(RepairTicket.extra[f["key"]].astext.ilike(like) for f in fields if f["searchable"] and not f["sensitive"])))
    stmt = stmt.order_by(RepairTicket.updated_at.desc().nullslast(), RepairTicket.created_at.desc())
    rows = (await db.execute(stmt.offset((page - 1) * page_size).limit(page_size))).scalars().all()
    mask = await F.masker(db, RECORD, None)
    prices = await P.current(db, _tenant(user), [t.id for t in rows])
    branches = await B.of_shop(db)
    names, usual, before = B.names(branches), await W.usual(db), await R.codes(db, rows)
    page_of = await _page(db, stages, fields, branches, await _in_use(db, stages, user))
    if seen is not None:  # one who sees one branch isn't told its name on every row
        theirs = [b for b in page_of["branches"] if b["id"] in seen]
        page_of["branches"] = theirs if len(theirs) > 1 else []
    return {"items": [out(t, stages, mask, prices.get(t.id), names if page_of["branches"] else {}, usual, before) for t in rows], **page_of,
            "elsewhere": await _elsewhere(db, user, search, names, seen), "any_returned": await R.any_covered(db, seen)}


async def earlier_repairs(db: AsyncSession, user, *, number: str | None, serial: str | None) -> list[dict]:
    """What the desk sees of this customer or device while it takes one in."""
    return await R.earlier(db, await stages_of(db), await fields_of(db), await B.seen_by(db, user), number=number, serial=serial)


async def _elsewhere(db: AsyncSession, user, search: str | None, names: dict[uuid.UUID, str], seen) -> dict | None:
    """The ticket of a branch this person doesn't see, by its whole number and nothing less: the device, how far it is and who has
    it, so that no customer is sent away. Not whose it is, nor its price, and it doesn't open."""
    if seen is None or not (search or "").strip():
        return None
    t = (await db.execute(select(RepairTicket).where(RepairTicket.tenant_id == _tenant(user), RepairTicket.tracking_code == search.strip().upper(),
                                                     not_(B.among(RepairTicket.warehouse_id, seen))))).scalar_one_or_none()
    return t and {"tracking_code": t.tracking_code, "device_label": t.device_label, "stage": t.stage, "branch": names.get(t.warehouse_id, "")}


async def ticket_detail(db: AsyncSession, ticket_id: uuid.UUID, user) -> dict:
    ticket = await own_ticket(db, ticket_id, user)
    stages, fields = await stages_of(db), await fields_of(db)
    prices, branches = await P.of_ticket(db, ticket.tenant_id, ticket.id), await B.of_shop(db)
    last, seen = prices[0] if prices else None, await B.seen_by(db, user)
    return {"item": out(ticket, stages, await F.masker(db, RECORD, None), last, B.names(branches), await W.usual(db), await R.codes(db, [ticket])),
            "handed_over_on": await W.handed_over_on(db, ticket) if W.out(ticket, stages, last) else None,
            "prices": [P.out(p) for p in prices], "has_bill": await parts.shown(db, ticket), "sees": seen,
            "came_back": await R.since(db, ticket, seen), **await _page(db, stages, fields, branches)}


async def open_private(db: AsyncSession, ticket_id: uuid.UUID, key: str, user) -> dict:
    """One private value of the ticket (private.py), with the line that says who opened it."""
    value = await private.open_value(db, await own_ticket(db, ticket_id, user), key, user)
    await db.commit()
    return {"value": value}


async def write_private(db: AsyncSession, ticket_id: uuid.UUID, key: str, value, user) -> dict:
    ticket, stages = await own_ticket(db, ticket_id, user, lock=True), await stages_of(db)
    await private.write_value(db, ticket, key, value, user, closed=closed(ticket, stages))
    return await _written(db, ticket, stages, user)


async def create_ticket(db: AsyncSession, data: TicketIn, user) -> dict:
    extra = await F.clean_extra(db, RECORD, data.extra, await workspace_activity(db))
    # The clerk types the device once: left blank, the line is the brand and model typed below it.
    label = data.device_label.strip() or label_of(extra or {}, await label_from(db, await fields_of(db)))
    if not label:
        raise HTTPException(status_code=422, detail=NO_DEVICE)
    stages = await stages_of(db)
    first = stages[0]["id"]
    name, number = await _customer(db, data)
    ticket = RepairTicket(
        tenant_id=_tenant(user), tracking_code=new_code(), customer_name=name, customer_phone=number, device_label=label, fault=data.fault,
        public_note=data.public_note, internal_note=data.internal_note, stage=first,
        step=step_of(stages, first), extra=extra, warehouse_id=await B.for_new(db, data.warehouse_id, user))
    if data.returned_from:
        R.link(ticket, await own_ticket(db, data.returned_from, user), stages)
    db.add(ticket)
    if data.messages_ok is not None:
        await db.flush()
        await consent.record(db, ticket.customer_phone, data.messages_ok, source="counter", on=(RECORD, ticket.id), user=user)
    return await _written(db, ticket, stages, user)


async def _customer(db: AsyncSession, data: TicketIn | CustomerIn) -> tuple[str, str]:
    """The customer's name and number as they are kept, or refused."""
    country = await countries.workspace_country(db)
    name, number = data.customer_name.strip(), phone.callable_number(data.customer_phone, country)
    if not name:
        raise HTTPException(status_code=422, detail=NO_NAME)
    if number is None:
        raise HTTPException(status_code=422, detail=phone.uncallable(country)["ar"])
    return name, number


async def correct_customer(db: AsyncSession, ticket_id: uuid.UUID, data: CustomerIn, user) -> dict:
    """Put the customer's name or number right, at any stage. What they answered about messages goes with them, and
    what was there before stays in the activity log."""
    ticket = await own_ticket(db, ticket_id, user, lock=True)
    stages = await stages_of(db)
    was = {"customer_name": ticket.customer_name, "customer_phone": ticket.customer_phone}
    name, number = await _customer(db, data)
    now = {"customer_name": name, "customer_phone": number}
    if was == now:
        return await _answer(db, ticket, stages, user)
    ticket.customer_name, ticket.customer_phone = name, number
    await consent.renumber(db, (RECORD, ticket.id), was["customer_phone"], number)
    await audit_log(db, RECORD, "correct_customer", user.id, user.full_name, ticket.id,
                    {k: {"old": was[k], "new": now[k]} for k in now if was[k] != now[k]}, ticket.tracking_code, branch_id=ticket.warehouse_id)
    return await _written(db, ticket, stages, user)


async def move_branch(db: AsyncSession, ticket_id: uuid.UUID, data: BranchMoveIn, user) -> dict:
    """The device is sent to another branch, or its branch is put right. Any branch of the shop: it goes where others work.
    The activity log keeps who moved it, from where and to where. Its parts and its invoice stay in their own branch."""
    ticket = await own_ticket(db, ticket_id, user, lock=True)
    stages = await stages_of(db)
    if closed(ticket, stages):
        raise HTTPException(status_code=409, detail=BRANCH_CLOSED)
    if ticket.warehouse_id == data.warehouse_id:
        return await _answer(db, ticket, stages, user)
    branches = {b.id: b for b in await B.of_shop(db)}
    to, was = branches.get(data.warehouse_id), branches.get(ticket.warehouse_id)
    if to is None or not to.is_active:
        raise HTTPException(status_code=422, detail=B.NOT_A_BRANCH)
    ticket.warehouse_id = to.id
    await audit_log(db, RECORD, "change_branch", user.id, user.full_name, ticket.id,
                    {"branch": {"from": was and was.name, "to": to.name}}, ticket.tracking_code, branch_id=to.id)
    return await _written(db, ticket, stages, user)


async def set_consent(db: AsyncSession, ticket_id: uuid.UUID, agreed: bool, user) -> dict:
    """Write down what the customer told the team since: message them about it, or stop."""
    ticket = await own_ticket(db, ticket_id, user)
    if not await consent.record(db, ticket.customer_phone, agreed, source="team", on=(RECORD, ticket.id), user=user):
        raise HTTPException(status_code=422, detail=consent.NO_NUMBER)
    await db.commit()
    return (await consent.of(db, [ticket.customer_phone]))[ticket.customer_phone]


async def move_ticket(db: AsyncSession, ticket_id: uuid.UUID, data: StageMoveIn, user) -> dict:
    """Move a ticket to another of the workspace's stages (S.check_move's rules), and/or set its two
    notes. A note this call changes is also the move's note in the history."""
    ticket = await own_ticket(db, ticket_id, user, lock=True)
    if ticket.cancelled_at is not None:
        raise HTTPException(status_code=409, detail=S.FINAL)
    stages = await stages_of(db)
    notes = {}
    for field in ("public_note", "internal_note"):
        if field in data.model_fields_set:
            value = getattr(data, field)
            notes[field] = (value.strip() or None) if isinstance(value, str) else None
    changed = {k: v for k, v in notes.items() if v != getattr(ticket, k)}
    if data.stage != ticket.stage:
        # An approval is the customer's answer to an exact price, never a stage someone picked.
        price = await _price(db, ticket)
        named = await P.stage_ids(db) if price is not None else {}
        if data.stage in (named.get("approved"), named.get("declined")) and data.stage != named.get(P.state(price)):
            raise HTTPException(status_code=409, detail=PRICE_ANSWER_FIRST)
        await to_stage(db, ticket, stages, data.stage, user, unbilled_reason=data.unbilled_reason, warranty=W.said(data),
                       public_note=changed.get("public_note"), internal_note=changed.get("internal_note"))
    for field, value in notes.items():
        setattr(ticket, field, value)
    return await _written(db, ticket, stages, user)


async def to_stage(db: AsyncSession, ticket: RepairTicket, stages: list[dict], stage: str, user, *, unbilled_reason: str | None = None,
                   held_known: bool = False, warranty: int | str | None = W.USUAL, **notes) -> None:
    """Move a locked ticket, by S.check_move's rules. It doesn't close over parts nobody paid for, nor without an
    invoice, agreed price or none, unless they said why, which the ticket and the activity log keep (parts.py). `warranty`: the days
    given on the repair it hands over (warranty.py)."""
    to = await S.move(db, RECORD, ticket.id, ticket.stage, stage, user=user, stages=stages, **notes)
    if to["kind"] in S.CLOSED:
        await parts.check_closing(db, ticket, to["kind"], held_known=held_known)
    parts.gone_unbilled(ticket)
    price = await _price(db, ticket) if to["kind"] == "done" else None
    repaired = W.repaired(stages, stage, price)
    if to["kind"] == "done" and await parts.check_billed(db, ticket, price, unbilled_reason, repaired):
        parts.gone_unbilled(ticket, unbilled_reason, user)
        agreed = {"agreed_price": money.exact(price.amount)} if price is not None and price.decision == "approved" else {}
        await audit_log(db, RECORD, "hand_over_unbilled", user.id, user.full_name, ticket.id, {"unbilled_reason": unbilled_reason, **agreed}, ticket.tracking_code, branch_id=ticket.warehouse_id)
    if to["kind"] in S.CLOSED:
        await private.wipe(db, ticket)
    ticket.stage = stage
    ticket.warranty_until = None  # moved back, it is given again at the next handover
    if repaired:
        W.give(ticket, ticket.warranty_days or await W.usual(db) if warranty == W.USUAL else warranty, clock.today())
    if to["kind"] == "cancelled":
        ticket.cancelled_at = datetime.now(UTC)
    else:
        ticket.step = step_of(stages, stage)


async def cancel_ticket(db: AsyncSession, ticket_id: uuid.UUID, data: CancelIn | None, user) -> dict:
    """Cancel a ticket; a second cancel changes nothing. With money held for it they say what becomes of it (`data.held`);
    deposits.py gives it back."""
    ticket = await own_ticket(db, ticket_id, user, lock=True)
    stages = await stages_of(db)
    if ticket.cancelled_at is not None:
        return await _answer(db, ticket, stages, user)
    target = next((s["id"] for s in stages if s["kind"] == "cancelled"), None)
    if target is None:
        raise HTTPException(status_code=409, detail=NO_CANCEL)
    await to_stage(db, ticket, stages, target, user, internal_note=data.internal_note if data else None,
                   held_known=bool(data and data.held))
    return await _written(db, ticket, stages, user)


async def set_warranty(db: AsyncSession, ticket_id: uuid.UUID, data: WarrantyIn, user) -> dict:
    """Put the warranty of a repair that was handed over right, or give it one after all; it still runs from the day it was
    handed over. The activity log keeps the last day it had and the one it has now."""
    ticket = await own_ticket(db, ticket_id, user, lock=True)
    stages = await stages_of(db)
    if W.out(ticket, stages, await _price(db, ticket)) is None:
        raise HTTPException(status_code=409, detail=W.NOTHING_REPAIRED)
    was = ticket.warranty_until
    W.give(ticket, data.days, await W.handed_over_on(db, ticket))
    if ticket.warranty_until == was:
        return await _answer(db, ticket, stages, user)
    await audit_log(db, RECORD, "change_warranty", user.id, user.full_name, ticket.id,
                    {"warranty_until": {"from": was and was.isoformat(), "to": ticket.warranty_until and ticket.warranty_until.isoformat()}},
                    ticket.tracking_code, branch_id=ticket.warehouse_id)
    return await _written(db, ticket, stages, user)


def closed(ticket: RepairTicket, stages: list[dict]) -> bool:
    return ticket.cancelled_at is not None or (S.by_id(stages, ticket.stage) or {}).get("kind") in S.CLOSED


async def _priced(db: AsyncSession, ticket: RepairTicket, stages: list[dict], now: str, purpose: str, user) -> None:
    """The ticket after its price became `now`: at that stage, when the activity's stages have one."""
    target = await P.stage_after(db, stages, ticket.stage, now, purpose)
    if target is not None:
        await S.move(db, RECORD, ticket.id, ticket.stage, target, user=user, stages=stages, follows=True)
        ticket.stage, ticket.step = target, step_of(stages, target)
    ticket.updated_at = datetime.now(UTC)


async def set_price(db: AsyncSession, ticket_id: uuid.UUID, data: PriceIn, user) -> dict:
    """Give the repair its one total price, or the inspection its own when nothing is to be repaired. A different amount,
    use or words for what it covers is a new price the customer hasn't answered; so is the same one given again after they
    declined it.

    A repair priced after an inspection the customer agreed to says whether that inspection comes off it or is paid on top
    (`inspection`): the shop's choice, never assumed. Either way the price is the exact total they are asked for. Back to
    that same inspection, when the repair isn't done after all, their yes to it stands."""
    ticket = await own_ticket(db, ticket_id, user, lock=True)
    stages = await stages_of(db)
    if closed(ticket, stages):
        raise HTTPException(status_code=409, detail=PRICE_CLOSED)
    last = await _price(db, ticket)
    if data.purpose == P.REPAIR and last is not None and last.purpose == P.INSPECTION and await parts.invoice_of(db, ticket) is not None:
        raise HTTPException(status_code=409, detail=INSPECTION_BILLED)
    await parts.refuse_billed(db, ticket)
    note = (data.note or "").strip() or None
    if data.clear_public_note:
        ticket.public_note = None
    agreed, extra = await P.agreed_inspection(db, ticket.tenant_id, ticket.id), None
    if data.purpose == P.REPAIR:
        if agreed is not None and data.inspection is None:
            raise HTTPException(status_code=409, detail=INSPECTION_AGREED)
        if data.inspection is not None:
            if agreed is None or agreed.id != data.inspection.price_id:
                raise HTTPException(status_code=409, detail=PRICE_CHANGED)
            extra = Decimal("0") if data.inspection.off else agreed.amount
    amount, offering, listed = data.amount + (extra or 0), None, None
    if data.offering_id is not None and data.purpose == P.REPAIR:
        offering = next((s for s in await P.services(db) if s["id"] == data.offering_id), None)
        # One stopped since this price was given still names it; another stopped one is no service to choose.
        if offering is None and (last is None or last.offering_id != data.offering_id):
            raise HTTPException(status_code=409, detail=SERVICE_GONE)
        listed = offering["price"] if offering else last.offering_price
    chosen = data.offering_id if listed is not None else None
    if last is not None and (last.amount, last.purpose, last.inspection_amount, last.note, last.offering_id) == (amount, data.purpose, extra, note, chosen) and last.decision != "declined":
        return await _written(db, ticket, stages, user)
    price = RepairPrice(
        tenant_id=ticket.tenant_id, ticket_id=ticket.id, number=(last.number if last else 0) + 1, amount=amount,
        currency=money.default_currency(await countries.workspace_country(db)), purpose=data.purpose, inspection_amount=extra, note=note,
        offering_id=chosen, offering_price=listed, user_id=user.id, user_name=user.full_name)
    if data.purpose == P.INSPECTION and agreed is not None and (agreed.amount, agreed.currency, agreed.note) == (amount, price.currency, note):
        _keep_yes(price, agreed)
    db.add(price)
    await _priced(db, ticket, stages, P.ASKED, data.purpose, user)
    return await _written(db, ticket, stages, user)


def _keep_yes(price: RepairPrice, agreed: RepairPrice) -> None:
    price.decision, price.decided_via, price.decided_at = agreed.decision, agreed.decided_via, agreed.decided_at
    price.decided_by, price.decided_by_name = agreed.decided_by, agreed.decided_by_name


async def inspection_after_all(db: AsyncSession, ticket: RepairTicket, user) -> RepairPrice | None:
    """The repair isn't done: the inspection its customer agreed to pay for is the ticket's price again, with their yes to
    it. None when they agreed to none. Nobody sets a price here, so it asks for no permission to."""
    agreed, last = await P.agreed_inspection(db, ticket.tenant_id, ticket.id), await _price(db, ticket)
    if agreed is None or agreed.id == last.id:
        return agreed
    price = RepairPrice(tenant_id=ticket.tenant_id, ticket_id=ticket.id, number=last.number + 1, amount=agreed.amount, currency=agreed.currency,
                        purpose=agreed.purpose, note=agreed.note, user_id=user.id, user_name=user.full_name)
    _keep_yes(price, agreed)
    db.add(price)
    await db.flush()
    return price


def _answered(price: RepairPrice, answer: str, via: str, user=None) -> RepairPrice:
    """`price` with the customer's answer; one that has another answer already keeps it, and the same
    amount with the new answer is a row after it."""
    if price.decision is not None:
        price = RepairPrice(tenant_id=price.tenant_id, ticket_id=price.ticket_id, number=price.number + 1, amount=price.amount,
                            currency=price.currency, purpose=price.purpose, inspection_amount=price.inspection_amount,
                            note=price.note, offering_id=price.offering_id, offering_price=price.offering_price, user_id=price.user_id,
                            user_name=price.user_name)
    price.decision, price.decided_via, price.decided_at = answer, via, datetime.now(UTC)
    price.decided_by, price.decided_by_name = getattr(user, "id", None), getattr(user, "full_name", None)
    return price


async def answer_price(db: AsyncSession, ticket_id: uuid.UUID, data: PriceAnswerIn, user) -> dict:
    """Write down what the customer said, at the counter or on the phone, about the price on the screen."""
    ticket = await own_ticket(db, ticket_id, user, lock=True)
    stages = await stages_of(db)
    if closed(ticket, stages):
        raise HTTPException(status_code=409, detail=PRICE_CLOSED)
    price = await _price(db, ticket)
    if price is None or price.id != data.price_id:
        raise HTTPException(status_code=409, detail=PRICE_CHANGED)
    if price.decision == data.answer:
        return await _answer(db, ticket, stages, user)
    await parts.refuse_billed(db, ticket)
    db.add(_answered(price, data.answer, data.via, user))
    await _priced(db, ticket, stages, data.answer, price.purpose, user)
    return await _written(db, ticket, stages, user)


async def answer_from_site(db: AsyncSession, price_id: uuid.UUID, answer: str) -> tuple[uuid.UUID, bool] | None:
    """The customer's own answer on the tracking page, to the price it showed: (the ticket, whether it
    was taken). It isn't when that price no longer counts or has an answer; the page then shows what
    does. The caller commits."""
    ticket_id = await db.scalar(select(RepairPrice.ticket_id).where(
        RepairPrice.id == price_id, RepairPrice.tenant_id == bound_tenant_id()))
    if ticket_id is None:
        return None
    ticket = (await db.execute(select(RepairTicket).where(
        RepairTicket.id == ticket_id, RepairTicket.tenant_id == bound_tenant_id()).with_for_update())).scalar_one()
    stages = await stages_of(db)
    price = await _price(db, ticket)
    if price is None or price.id != price_id or price.decision is not None or closed(ticket, stages):
        return ticket.id, False
    _answered(price, answer, "site")
    await _priced(db, ticket, stages, answer, price.purpose, None)
    await queue.offer(db, RECORD, ticket)
    amount, code = (isolated(money.format(price.amount, lang, price.currency)) for lang in ("ar", "en")), isolated(ticket.tracking_code)
    ar, en = amount
    customer, device = isolated(ticket.customer_name), isolated(ticket.device_label)
    said = answer == "approved"
    of = ("الكشف", "inspection") if price.purpose == P.INSPECTION else ("الصيانة", "repair")
    await notify_people(
        db, "repairs:view", "repairs:manage", tenant_id=ticket.tenant_id, branch=ticket.warehouse_id if await B.each_its_own(db) else None, type="repair_price", severity="info" if said else "warning",
        title=(f"العميل {'وافق على' if said else 'رفض'} سعر {of[0]} ({code})",
               f"The customer {'approved' if said else 'declined'} the {of[1]} price ({code})"),
        body=(f"{customer}: {ar} لـ {device}، من صفحة التتبع.",
              f"{customer}: {en} for {device}, on the tracking page."),
        link=f"/repairs/tickets/{ticket.id}", data={"ticket_id": str(ticket.id), "price_id": str(price.id), "answer": answer})
    return ticket.id, True


async def ticket_history(db: AsyncSession, ticket_id: uuid.UUID, user) -> dict:
    ticket = await own_ticket(db, ticket_id, user)
    since = await S.history_start(db, RECORD)
    return {"items": await S.history(db, RECORD, ticket.id, stages=await stages_of(db)), "branches": await B.moves(db, RECORD, ticket.id),
            "since": since.isoformat() if since else None,
            "older": bool(since and ticket.created_at and ticket.created_at < since),
            "time_zone": await countries.workspace_time_zone(db)}
