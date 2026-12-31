"""Moving goods from one branch to another in two steps: they leave the first when they are sent and join the
second when someone there says they arrived. In between they are in no branch's stock and still the
company's (services/stock.py ON_THE_WAY).

Whoever receives says whether the rest is coming. If it isn't, what is missing (or came extra) waits for a
manager: it arrived after all, it never left, or it is lost, which is written off from the branch that sent it
beside the name of who is responsible.

**Goods a count already has.** A branch may count its shelves after the goods came and before anyone said so:
its number has them, and receiving would add them again. When it counted the product after the goods were
sent, whoever acts says whether they were in that count (`in_count`). If so they come in and go out again,
posted against what that count was posted to, and its number stays.

Every step locks the transfer, then its products in id order as sales and counts do. Functions don't commit.
"""
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models import MovementType, Product, StockTransfer, StockTransferEvent, StockTransferLine, Warehouse
from app.activities.general.modules.inventory.models.transfer import CANCELLED, LESS, OPEN, PARTLY, RECEIVED, SENT, SHORT
from app.activities.general.modules.inventory.schemas.transfer import DecideIn, ReceiveIn, SendIn, TakeBackIn
from app.activities.general.modules.inventory.services import stock
from app.activities.general.modules.inventory.services.small_unit import InStock, units_of
from app.activities.general.modules.inventory.transfers import messages
from app.core.exceptions import BusinessError, ConflictError, NotFoundError
from app.platform.archive.models import ArchivedDocument, DocType
from app.platform.archive.numbering import next_number
from app.platform.audit.service import log
from app.platform.auth.models.user import User
from app.platform.permissions.branches import must_read, must_work_in
from app.platform.tenancy.context import bound_tenant_id

SEND, DECIDE = "operations", "operations:approve"
RECEIVE = ("operations:receive", SEND)  # whoever moves stock receives it too, so roles a shop made need no change
ZERO = Decimal("0")
# The events of a transfer.
SENT_ALL, MOVED, ARRIVED_ALL, ARRIVED_PART, ARRIVED_SHORT, TOOK_BACK = "sent", "moved", "received", "part", "short", "took_back"
FOUND, STAYED, LOST, SENT_MORE, MISCOUNTED = "found", "stayed", "lost", "sent_more", "miscounted"
# Movements by what they belong to. The first is what the printed order and the archive read.
REF, REF_BACK, REF_LOST = "dispatch", "transfer_back", "transfer_lost"
REF_FIRST_COUNT, REF_COUNTED = "transfer_first_count", "transfer_counted"


NOT_FOUND = "التحويل ده مش موجود"


async def find(db: AsyncSession, transfer_id: uuid.UUID, *, lock: bool = False) -> StockTransfer:
    q = select(StockTransfer).where(StockTransfer.id == transfer_id)
    if lock:
        q = q.with_for_update().execution_options(populate_existing=True)
    found = (await db.execute(q)).scalar_one_or_none()
    if found is None:
        raise NotFoundError(NOT_FOUND)
    return found


async def lines_of(db: AsyncSession, transfer_id: uuid.UUID) -> list[StockTransferLine]:
    return list((await db.execute(select(StockTransferLine).where(StockTransferLine.transfer_id == transfer_id)
                                  .order_by(StockTransferLine.position))).scalars())


async def _to_change(db: AsyncSession, transfer_id: uuid.UUID, version: int, user) -> tuple[StockTransfer, list[StockTransferLine]]:
    t = await find(db, transfer_id, lock=True)
    await must_read(db, user, t.from_warehouse_id, t.to_warehouse_id, missing=NOT_FOUND)
    if t.version != version:
        raise ConflictError("التحويل ده اتغيّر بعد ما فتحته. بصّ عليه تاني.")
    return t, await lines_of(db, t.id)


async def place(db: AsyncSession, warehouse_id: uuid.UUID) -> Warehouse:
    w = await db.scalar(select(Warehouse).where(Warehouse.id == warehouse_id))
    if w is None:
        raise NotFoundError("المكان ده مش موجود")
    if not w.is_active:
        raise BusinessError(f"«{w.name}» موقوف")
    return w


def _no_halves(name: str, unit: str, qty: Decimal, there: Decimal) -> None:
    """Half a piece is a slip, unless there is a half where it comes from."""
    if (unit or "").strip() in stock.PIECES and qty % 1 and not there % 1:
        raise BusinessError(f"«{name}» بيتعد بالواحدة. اكتب رقم من غير كسور.")


async def _names(db: AsyncSession, product_ids) -> dict[uuid.UUID, str]:
    return dict((await db.execute(select(Product.id, Product.name).where(Product.id.in_(product_ids)))).tuples().all())


async def counted_since(db: AsyncSession, warehouse_id: uuid.UUID, product_ids, since: datetime) -> dict[uuid.UUID, datetime]:
    """When this branch counted each product, for those it counted after `since`: in a saved count, or in the
    stocktake it has open."""
    rows = (await db.execute(text("""
        SELECT product_id, MAX(at) AS at FROM (
            SELECT product_id, counted_at AS at FROM warehouse_product_status
             WHERE tenant_id = :t AND warehouse_id = :w AND status = 'tracked'
            UNION ALL
            SELECT e.product_id, e.counted_at FROM stocktake_entries e JOIN stocktakes s ON s.id = e.stocktake_id
              LEFT JOIN stocktake_lines l ON l.stocktake_id = e.stocktake_id AND l.product_id = e.product_id
             WHERE e.tenant_id = :t AND s.warehouse_id = :w AND s.status = 'open' AND NOT e.late AND e.round = COALESCE(l.round, 0)
        ) c WHERE product_id = ANY(:ids) AND at > :since GROUP BY product_id"""),
        {"t": bound_tenant_id(), "w": warehouse_id, "ids": list(product_ids), "since": since})).all()
    return {r.product_id: r.at for r in rows}


async def _must_say(db: AsyncSession, t: StockTransfer, warehouse_id: uuid.UUID, answers: dict[uuid.UUID, bool | None]) -> set[uuid.UUID]:
    """The products whose goods the branch's count already has. `answers` holds, per product that is about to
    come in there, what the person said; a product counted since the goods left needs an answer."""
    counted = await counted_since(db, warehouse_id, answers, t.sent_at)
    if unsaid := [p for p in counted if answers[p] is None]:
        name = (await _names(db, unsaid[:1])).get(unsaid[0], "")
        raise ConflictError(f"«{name}» اتجرد بعد ما البضاعة دي اتبعتت. قول الأول: العد كان فيه البضاعة دي؟")
    return {p for p in counted if answers[p]}


async def _counted_as(db: AsyncSession, product_id: uuid.UUID, warehouse_id: uuid.UUID, since: datetime) -> str:
    """Whether the count that already has the goods (made after `since`) is the branch's first of the product or
    a later one: the ledger posted them differently (accounting/posting/inventory.py COUNTED). An open stocktake's is
    the first when nobody had counted the number recorded there."""
    here = (await db.execute(text("SELECT known_since, counted_at FROM warehouse_product_status WHERE tenant_id = :t AND warehouse_id = :w "
                                  "AND product_id = :p AND status = 'tracked'"), {"t": bound_tenant_id(), "w": warehouse_id, "p": product_id})).one_or_none()
    first = (here is None or (here.known_since == here.counted_at and here.counted_at > since)
             or bool(await stock.never_counted_openings(db, warehouse_id, [product_id])))
    return REF_FIRST_COUNT if first else REF_COUNTED


async def _come_in(db: AsyncSession, t: StockTransfer, line: StockTransferLine, qty: Decimal, warehouse_id: uuid.UUID, user, *,
                   ref_type: str, counted: bool) -> None:
    """`qty` of a line joins a branch: the destination, or the source it goes back to."""
    move = {"product_id": line.product_id, "warehouse_id": warehouse_id, "qty": InStock(qty), "created_by": user.id, "ref_id": t.id, "lot": line.lot}
    await stock.apply_movement(db, movement_type=MovementType.transfer_in, ref_type=ref_type, note=t.note, **move)
    if counted:
        # Asked after they came in: that can be what makes the branch's balance known, and an open count a later one.
        ref = await _counted_as(db, line.product_id, warehouse_id, t.sent_at)
        await stock.apply_movement(db, movement_type=MovementType.adjustment_out, ref_type=ref, allow_negative=True,
                                   note=f"تحويل {t.number}: كانت محسوبة في الجرد", **move)


def _status(t: StockTransfer, lines: list[StockTransferLine]) -> str:
    waiting = any(x.on_the_way for x in lines)
    if any(x.extra for x in lines) or (waiting and t.ended):
        return SHORT
    if waiting:
        return PARTLY if any(x.arrived for x in lines) else SENT
    if any(x.lost for x in lines):
        return LESS
    return RECEIVED if any(x.arrived for x in lines) else CANCELLED


async def _settle(db: AsyncSession, t: StockTransfer, lines: list[StockTransferLine], kind: str, user, quantities: dict[uuid.UUID, Decimal],
                  *, note: str | None = None, responsible: str | None = None, said: str) -> StockTransfer:
    """The end of every step: the status, the record of it, and the archived document's own copy."""
    t.status, t.version = _status(t, lines), t.version + 1
    db.add(StockTransferEvent(transfer_id=t.id, kind=kind, user_id=user.id, at=datetime.now(UTC), note=note, responsible=responsible,
                              quantities={str(k): str(v) for k, v in quantities.items()}))
    doc = await db.scalar(select(ArchivedDocument).where(ArchivedDocument.ref_id == t.id, ArchivedDocument.doc_type == DocType.dispatch_order))
    if doc is not None:
        doc.metadata_ = {**(doc.metadata_ or {}), "status": "done" if t.status == RECEIVED else t.status}
    await log(db, "transfer", kind, user.id, user.full_name, t.id,
              {"number": t.number, "status": t.status, "lines": len(quantities), **({"responsible": responsible} if responsible else {})}, said,
              branch_id=t.to_warehouse_id if kind in (ARRIVED_ALL, ARRIVED_PART, ARRIVED_SHORT) else t.from_warehouse_id)
    await db.flush()
    return t


async def send(db: AsyncSession, data: SendIn, user, *, request_number: str | None = None) -> StockTransfer:
    """The goods leave the source. With `arrived` they join the destination in the same step."""
    source, destination = await place(db, data.from_warehouse_id), await place(db, data.to_warehouse_id)
    await must_work_in(db, user, source.id)
    if data.arrived:
        await must_work_in(db, user, destination.id)
    wanted: dict[uuid.UUID, Decimal] = {}
    notes: dict[uuid.UUID, str | None] = {}
    for x in data.items:
        wanted[x.product_id] = wanted.get(x.product_id, ZERO) + x.qty
        notes[x.product_id] = notes.get(x.product_id) or x.note or data.note
    if len(await stock.lock_many(db, source.id, list(wanted), values=False)) < len(wanted):
        raise NotFoundError("فيه صنف مش موجود. حدّث الصفحة.")
    units = await units_of(db, wanted)
    t = StockTransfer(id=uuid.uuid4(), number=await next_number(db, "DSP"), from_warehouse_id=source.id, to_warehouse_id=destination.id,
                      sent_by=user.id, sent_at=datetime.now(UTC), carrier=data.carrier or None, note=data.note or None, request_number=request_number)
    db.add(t)
    await db.flush()
    lines: list[StockTransferLine] = []
    for product_id, written in wanted.items():
        qty = units[product_id].stock(written)
        await stock.check_transfer(db, product_id, source.id, qty, source.name)
        _no_halves(units[product_id].name, units[product_id].unit, written, await stock.get_balance(db, product_id, source.id))
        _, taken = await stock.apply_movement(db, product_id=product_id, warehouse_id=source.id, movement_type=MovementType.transfer_out,
                                              qty=qty, ref_id=t.id, ref_type=REF, note=notes[product_id], created_by=user.id)
        for lot in taken or [None]:
            lines.append(StockTransferLine(
                id=uuid.uuid4(), transfer_id=t.id, position=len(lines), product_id=product_id, sent=Decimal(str(lot["qty"])) if lot else qty,
                arrived=ZERO, back=ZERO, lost=ZERO, extra=ZERO,
                lot={k: lot.get(k) for k in ("batch_number", "expiry_date", "unit_cost")} if lot else None))
    db.add_all(lines)
    db.add(ArchivedDocument(doc_number=t.number, doc_type=DocType.dispatch_order, amount=sum(wanted.values(), ZERO), ref_id=t.id, created_by=user.id,
                            metadata_={"from": source.name, "to": destination.name, "from_id": str(source.id), "to_id": str(destination.id),
                                       "items": [{"product_id": str(p), "name": units[p].name, "qty": float(q)} for p, q in wanted.items()],
                                       "notes": t.note, "employee": user.full_name, "status": SENT, "transfer_id": str(t.id),
                                       **({"request_number": request_number} if request_number else {})}))
    await db.flush()
    if data.arrived:
        await stock.lock_many(db, destination.id, list(wanted), values=False)
        for line in lines:
            await _come_in(db, t, line, line.sent, destination.id, user, ref_type=REF, counted=False)
            line.arrived = line.sent
    else:
        await messages.coming(db, t, user, *RECEIVE)
    return await _settle(db, t, lines, MOVED if data.arrived else SENT_ALL, user, {x.id: x.sent for x in lines},
                         said=f"تحويل {t.number} من «{source.name}» إلى «{destination.name}»: {len(wanted)} صنف" + (" (وصلت)" if data.arrived else ""))


async def undo(db: AsyncSession, transfer_id: uuid.UUID, user, reason: str | None) -> None:
    """The record of a transfer made in one step and then cancelled (operations cancel_dispatch moves the
    goods). One that someone received isn't undone: its goods are sent back as a new transfer."""
    t = await find(db, transfer_id, lock=True)
    first = await db.scalar(select(StockTransferEvent.kind).where(StockTransferEvent.transfer_id == t.id).order_by(StockTransferEvent.at).limit(1))
    if first != MOVED or t.status != RECEIVED:
        raise ConflictError("التحويل ده بيتأكد استلامه. رجّع بضاعته بتحويل جديد.")
    lines = await lines_of(db, t.id)
    for line in lines:
        line.arrived, line.back = ZERO, line.sent
    await _settle(db, t, lines, TOOK_BACK, user, {x.id: x.sent for x in lines}, note=reason, said=f"إلغاء التحويل {t.number}")


async def receive(db: AsyncSession, transfer_id: uuid.UUID, data: ReceiveIn, user) -> StockTransfer:
    t, lines = await _to_change(db, transfer_id, data.version, user)
    await must_work_in(db, user, t.to_warehouse_id, what="استلام التحويل ده")
    waiting = {x.id: x for x in lines if x.on_the_way}
    if t.status not in OPEN or t.ended or not waiting:
        raise ConflictError("مفيش حاجة مستنية استلام في التحويل ده.")
    got = {x.line_id: x for x in data.lines}
    if set(got) != set(waiting) or len(got) != len(data.lines):
        raise BusinessError("اكتب اللي وصل من كل صنف لسه في الطريق. حدّث الصفحة وجرّب تاني.")
    if data.more_coming and not any(x.qty for x in got.values()):
        raise BusinessError("اكتب اللي وصل، أو سيب التحويل لحد ما يوصل.")
    came = [waiting[k] for k, x in got.items() if x.qty]
    units = await units_of(db, {x.product_id for x in waiting.values()})
    for x in came:
        _no_halves(units[x.product_id].name, units[x.product_id].unit, got[x.id].qty, x.on_the_way)
    arrived_now = {k: units[waiting[k].product_id].stock(x.qty) for k, x in got.items()}
    await stock.lock_many(db, t.to_warehouse_id, list({x.product_id for x in came}), values=False)
    counted = await _must_say(db, t, t.to_warehouse_id, _answers(came, {k: x.in_count for k, x in got.items()}))
    short = False
    for line in sorted(waiting.values(), key=lambda x: x.position):
        qty, open_ = arrived_now[line.id], line.on_the_way
        if arrived := min(qty, open_):
            await _come_in(db, t, line, arrived, t.to_warehouse_id, user, ref_type=REF, counted=line.product_id in counted)
            line.arrived += arrived
        line.extra += max(ZERO, qty - open_)
        short = short or qty < open_
    t.ended = not data.more_coming
    kind = ARRIVED_ALL if not short else ARRIVED_PART if data.more_coming else ARRIVED_SHORT
    await _settle(db, t, lines, kind, user, arrived_now, said=f"استلام التحويل {t.number}")
    if t.status == SHORT:
        await messages.difference(db, t, user, DECIDE)
    return t


def _answers(lines: list[StockTransferLine], said: dict[uuid.UUID, bool | None]) -> dict[uuid.UUID, bool | None]:
    """Per product: a product in several batches is counted as one, so any of its lines may carry the answer."""
    out: dict[uuid.UUID, bool | None] = {}
    for x in lines:
        answer = said.get(x.id)
        out[x.product_id] = answer if answer is not None else out.get(x.product_id)
    return out


async def take_back(db: AsyncSession, transfer_id: uuid.UUID, data: TakeBackIn, user) -> StockTransfer:
    """Cancels what hasn't arrived: it returns to the source."""
    t, lines = await _to_change(db, transfer_id, data.version, user)
    await must_work_in(db, user, t.from_warehouse_id, what="الرجوع في التحويل ده")
    waiting = [x for x in lines if x.on_the_way]
    if t.ended or not waiting:
        raise ConflictError("مفيش حاجة في الطريق ترجع.")
    await stock.lock_many(db, t.from_warehouse_id, list({x.product_id for x in waiting}), values=False)
    counted = await _must_say(db, t, t.from_warehouse_id, _answers(waiting, {a.line_id: a.in_count for a in data.counted}))
    back = {x.id: x.on_the_way for x in waiting}
    for line in waiting:
        await _come_in(db, t, line, back[line.id], t.from_warehouse_id, user, ref_type=REF_BACK, counted=line.product_id in counted)
        line.back += back[line.id]
    return await _settle(db, t, lines, TOOK_BACK, user, back, note=data.note, said=f"رجوع بضاعة التحويل {t.number}")


async def _responsible(db: AsyncSession, t: StockTransfer, who: str) -> str | None:
    if who == "nobody":
        return None
    if who == "carrier" and t.carrier:
        return t.carrier
    user_id = t.sent_by
    if who == "receiver":
        user_id = await db.scalar(select(StockTransferEvent.user_id).where(
            StockTransferEvent.transfer_id == t.id, StockTransferEvent.kind.in_((ARRIVED_PART, ARRIVED_SHORT, ARRIVED_ALL)))
            .order_by(StockTransferEvent.at.desc()).limit(1))
    return (await db.scalar(select(User.full_name).where(User.id == user_id)) or "")[:120] or None


async def decide(db: AsyncSession, transfer_id: uuid.UUID, data: DecideIn, user) -> StockTransfer:
    """A manager's word on what is missing from a line, or came extra."""
    t, lines = await _to_change(db, transfer_id, data.version, user)
    await must_work_in(db, user, t.from_warehouse_id, t.to_warehouse_id, what="القرار في التحويل ده")
    line = next((x for x in lines if x.id == data.line_id), None)
    if line is None:
        raise NotFoundError("الصنف ده مش في التحويل")
    about_extra = data.decision in (SENT_MORE, MISCOUNTED)
    qty = InStock(line.extra if about_extra else line.on_the_way)
    if not qty or not (about_extra or t.ended):
        raise ConflictError("مفيش فرق مستني قرار في الصنف ده.")
    source, destination = t.from_warehouse_id, t.to_warehouse_id
    for place in {FOUND: [destination], STAYED: [source], LOST: [source], SENT_MORE: [source, destination]}.get(data.decision, []):
        await stock.lock_many(db, place, [line.product_id], values=False)
    await stock.lock_values(db, [line.product_id])
    if data.decision in (FOUND, SENT_MORE, STAYED):
        place = source if data.decision == STAYED else destination
        counted = bool(await _must_say(db, t, place, {line.product_id: data.in_count}))
    responsible = None
    if data.decision == FOUND:
        await _come_in(db, t, line, qty, destination, user, ref_type=REF, counted=counted)
        line.arrived += qty
    elif data.decision == STAYED:
        await _come_in(db, t, line, qty, source, user, ref_type=REF_BACK, counted=counted)
        line.back += qty
    elif data.decision == LOST:
        responsible = await _responsible(db, t, data.responsible or "nobody")
        await _come_in(db, t, line, qty, source, user, ref_type=REF_BACK, counted=False)
        await stock.apply_movement(db, product_id=line.product_id, warehouse_id=source, movement_type=MovementType.adjustment_out, qty=qty,
                                   ref_id=t.id, ref_type=REF_LOST, created_by=user.id, lot=line.lot, allow_negative=True,
                                   note=f"ضاع أو اتكسر في التحويل {t.number}" + (f"، المسؤول: {responsible}" if responsible else ""))
        line.lost += qty
    elif data.decision == SENT_MORE:
        name = await db.scalar(select(Warehouse.name).where(Warehouse.id == source)) or ""
        await stock.check_transfer(db, line.product_id, source, qty, name)
        await stock.apply_movement(db, product_id=line.product_id, warehouse_id=source, movement_type=MovementType.transfer_out, qty=qty,
                                   ref_id=t.id, ref_type=REF, created_by=user.id, lot=line.lot, note=t.note)
        line.sent += qty
        await _come_in(db, t, line, qty, destination, user, ref_type=REF, counted=counted)
        line.arrived += qty
    if about_extra:
        line.extra = ZERO
    return await _settle(db, t, lines, data.decision, user, {line.id: qty}, note=data.note, responsible=responsible, said=f"قرار في فرق التحويل {t.number}")

