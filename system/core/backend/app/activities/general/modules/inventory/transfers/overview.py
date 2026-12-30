"""What people see of transfers: the list, one of them, and the branches goods can go between. Costs and
values only for who decides differences. A transfer is read from either of its branches (permissions/branches.py)."""
import uuid
from decimal import Decimal

from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models import Product, StockTransfer, StockTransferEvent, StockTransferLine, Warehouse
from app.activities.general.modules.inventory.models.transfer import OPEN, SHORT
from app.activities.general.modules.inventory.services.products import PRODUCT_NOT_FOUND
from app.activities.general.modules.inventory.transfers.service import DECIDE, RECEIVE, REF_COUNTED, REF_FIRST_COUNT, SEND, STOCK, ZERO, counted_since, lines_of
from app.core.exceptions import NotFoundError
from app.platform.auth.models.user import User, user_warehouses
from app.platform.permissions.access import can
from app.platform.permissions.branches import changes_every_branch, readable
from app.platform.tenancy.context import bound_tenant_id

CENT = Decimal("0.01")


async def works_in(db: AsyncSession, user) -> set[uuid.UUID] | None:
    """The branches he may move goods in; None: all of them."""
    if changes_every_branch(user):
        return None
    return set((await db.execute(select(user_warehouses.c.warehouse_id).where(user_warehouses.c.user_id == user.id))).scalars())


async def branches(db: AsyncSession, user) -> list[dict]:
    """Every open branch: goods may be sent to one the sender doesn't work in. `others_receive`: someone else who
    works there may confirm what arrives. With nobody, one tap sends and receives for who works in both, and
    anyone else is told that only who manages both can receive."""
    mine = await works_in(db, user)
    staffed = set((await db.execute(text("""
        SELECT DISTINCT uw.warehouse_id FROM user_warehouses uw JOIN users u ON u.id = uw.user_id
          JOIN user_role_assignments a ON a.user_id = u.id AND a.is_active AND (a.valid_from IS NULL OR a.valid_from <= now())
               AND (a.valid_until IS NULL OR a.valid_until > now())
          JOIN sys_roles r ON r.id = a.role_id
         WHERE u.tenant_id = :t AND u.is_active AND u.id <> :me AND jsonb_exists_any(r.grants, CAST(:receive AS text[]))"""),
        {"t": bound_tenant_id(), "me": user.id, "receive": list(RECEIVE)})).scalars())
    rows = (await db.execute(select(Warehouse.id, Warehouse.name).where(Warehouse.is_active.is_(True)).order_by(Warehouse.name))).all()
    return [{"id": r.id, "name": r.name, "mine": mine is None or r.id in mine, "others_receive": r.id in staffed} for r in rows]


def _may(t: StockTransfer, waiting: bool, extra: bool, user, mine: set[uuid.UUID] | None) -> dict:
    here, there = (mine is None or w in mine for w in (t.from_warehouse_id, t.to_warehouse_id))
    moving = waiting and not t.ended
    both = here and there and can(user, STOCK)
    return {"receive": moving and (both or (there and can(user, *RECEIVE))), "take_back": moving and (both or (here and can(user, SEND))),
            "decide": (extra or (waiting and t.ended)) and here and there and can(user, DECIDE)}


async def _rows(db: AsyncSession, found: list[StockTransfer], user, mine) -> list[dict]:
    ids = [t.id for t in found]
    sums = {r.transfer_id: r for r in (await db.execute(text("""
        SELECT l.transfer_id, COUNT(DISTINCT l.product_id) AS products, bool_or(l.extra > 0) AS extra,
               COUNT(*) FILTER (WHERE l.sent > l.arrived + l.back + l.lost OR l.extra > 0) AS missing,
               bool_or(l.sent > l.arrived + l.back + l.lost) AS waiting,
               SUM((l.sent - l.arrived - l.back - l.lost) * COALESCE(NULLIF(p.avg_cost, 0), p.cost_price, 0)) AS value
          FROM stock_transfer_lines l JOIN products p ON p.id = l.product_id
         WHERE l.tenant_id = :t AND l.transfer_id = ANY(:ids) GROUP BY l.transfer_id"""), {"t": bound_tenant_id(), "ids": ids})).all()}
    gaps = {r.transfer_id: r for r in (await db.execute(text("""
        SELECT DISTINCT ON (l.transfer_id) l.transfer_id, p.name, p.name_en, p.unit, l.extra > 0 AS extra,
               CASE WHEN l.extra > 0 THEN l.extra ELSE l.sent - l.arrived - l.back - l.lost END AS qty
          FROM stock_transfer_lines l JOIN products p ON p.id = l.product_id
         WHERE l.tenant_id = :t AND l.transfer_id = ANY(:ids) AND (l.extra > 0 OR l.sent > l.arrived + l.back + l.lost)
         ORDER BY l.transfer_id, l.extra DESC, l.position"""),
        {"t": bound_tenant_id(), "ids": [t.id for t in found if t.status == SHORT]})).mappings()}
    places = dict((await db.execute(select(Warehouse.id, Warehouse.name).where(
        Warehouse.id.in_({w for t in found for w in (t.from_warehouse_id, t.to_warehouse_id)})))).tuples().all())
    people = dict((await db.execute(select(User.id, User.full_name).where(User.id.in_({t.sent_by for t in found})))).tuples().all())
    return [{"id": t.id, "number": t.number, "status": t.status, "sent_at": t.sent_at, "sent_by": people.get(t.sent_by),
             "from_place": {"id": t.from_warehouse_id, "name": places[t.from_warehouse_id]},
             "to_place": {"id": t.to_warehouse_id, "name": places[t.to_warehouse_id]},
             "carrier": t.carrier, "request_number": t.request_number, "products": sums[t.id].products, "missing": sums[t.id].missing,
             "value": Decimal(sums[t.id].value).quantize(CENT) if can(user, DECIDE) else None, "gap": gaps.get(t.id),
             "may": _may(t, sums[t.id].waiting, sums[t.id].extra, user, mine)} for t in found]


async def page(db: AsyncSession, user, *, state: str | None, warehouse_id: uuid.UUID | None, number: int, size: int) -> dict:
    """`state`: "open" (on the way, or waiting for a decision; the oldest first) or "past" (the newest first)."""
    read, where = (await readable(db, user, warehouse_id)).warehouses, []
    if read is not None:
        where.append(or_(StockTransfer.from_warehouse_id.in_(read), StockTransfer.to_warehouse_id.in_(read)))
    if state:
        where.append(StockTransfer.status.in_(OPEN) if state == "open" else StockTransfer.status.not_in(OPEN))
    total = await db.scalar(select(func.count()).select_from(StockTransfer).where(*where)) or 0
    first = StockTransfer.sent_at.asc() if state == "open" else StockTransfer.sent_at.desc()
    found = list((await db.execute(select(StockTransfer).where(*where).order_by(first, StockTransfer.id)
                                   .limit(size).offset((number - 1) * size))).scalars())
    value = None
    if can(user, DECIDE):
        value = Decimal(await db.scalar(
            select(func.coalesce(func.sum((StockTransferLine.sent - StockTransferLine.arrived - StockTransferLine.back - StockTransferLine.lost)
                                          * func.coalesce(func.nullif(Product.avg_cost, 0), Product.cost_price, 0)), 0))
            .select_from(StockTransferLine).join(StockTransfer, StockTransfer.id == StockTransferLine.transfer_id)
            .join(Product, Product.id == StockTransferLine.product_id).where(*where)) or 0).quantize(CENT)
    return {"items": await _rows(db, found, user, await works_in(db, user)) if found else [], "total": total, "page": number,
            "pages": max(1, -(-total // size)), "value": value}


async def one(db: AsyncSession, t: StockTransfer, user) -> dict:
    row = (await _rows(db, [t], user, await works_in(db, user)))[0]
    lines, sees = await lines_of(db, t.id), can(user, DECIDE)
    products = {p.id: p for p in (await db.execute(select(
        Product.id, Product.name, Product.name_en, Product.unit, func.coalesce(func.nullif(Product.avg_cost, 0), Product.cost_price, 0).label("cost"))
        .where(Product.id.in_({x.product_id for x in lines})))).all()}
    undecided = {x.product_id for x in lines if x.on_the_way or x.extra}
    there = await counted_since(db, t.to_warehouse_id, undecided, t.sent_at) if undecided else {}
    source = await counted_since(db, t.from_warehouse_id, undecided, t.sent_at) if undecided else {}
    known = {r["product_id"] for r in await sendable(db, t.to_warehouse_id, list(products)) if r["counted"]}
    events = (await db.execute(select(StockTransferEvent, User.full_name).outerjoin(User, User.id == StockTransferEvent.user_id)
                               .where(StockTransferEvent.transfer_id == t.id).order_by(StockTransferEvent.at, StockTransferEvent.id))).all()
    out = []
    for x in lines:
        p, lot = products[x.product_id], x.lot or {}
        out.append({"id": x.id, "product_id": x.product_id, "name": p.name, "name_en": p.name_en, "unit": p.unit,
                    "batch_number": lot.get("batch_number"), "expiry_date": lot.get("expiry_date"), "sent": x.sent, "arrived": x.arrived,
                    "back": x.back, "lost": x.lost, "extra": x.extra, "on_the_way": x.on_the_way,
                    "counted_there_at": there.get(x.product_id), "known_there": x.product_id in known, "counted_at_source_at": source.get(x.product_id),
                    "value": ((x.on_the_way or ZERO) * Decimal(str(p.cost))).quantize(CENT) if sees else None})
    return {**row, "version": t.version, "ended": t.ended, "note": t.note, "lines": out,
            "events": [{"kind": e.kind, "at": e.at, "by": name, "quantities": e.quantities, "responsible": e.responsible, "note": e.note}
                       for e, name in events]}


async def coming(db: AsyncSession, warehouse_id: uuid.UUID, product_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[dict]]:
    """Per product, the goods a count of this branch may have that its balance doesn't: sent to it and not received, or
    more than was sent and not decided (`at`: when they were sent); and those someone received and said a count had
    (`received`, `at`: when), which left the balance as it was."""
    rows = (await db.execute(text("""
        SELECT l.product_id, x.id AS transfer_id, x.number, SUM(l.sent - l.arrived - l.back - l.lost + l.extra) AS qty, false AS received, x.sent_at AS at
          FROM stock_transfer_lines l JOIN stock_transfers x ON x.id = l.transfer_id
         WHERE l.tenant_id = :t AND x.tenant_id = :t AND x.to_warehouse_id = :w AND x.status = ANY(:open) AND l.product_id = ANY(:ids)
           AND l.sent + l.extra > l.arrived + l.back + l.lost
         GROUP BY l.product_id, x.id
        UNION ALL
        SELECT m.product_id, x.id, x.number, SUM(m.qty), true, MAX(m.created_at)
          FROM stock_movements m JOIN stock_transfers x ON x.id = m.ref_id
         WHERE m.tenant_id = :t AND x.tenant_id = :t AND x.to_warehouse_id = :w AND m.warehouse_id = :w AND m.ref_type = ANY(:counted)
           AND m.product_id = ANY(:ids)
         GROUP BY m.product_id, x.id
         ORDER BY at"""), {"t": bound_tenant_id(), "w": warehouse_id, "open": list(OPEN), "ids": product_ids,
                           "counted": [REF_FIRST_COUNT, REF_COUNTED]})).all()
    out: dict[uuid.UUID, list[dict]] = {}
    for r in rows:
        out.setdefault(r.product_id, []).append({k: v for k, v in r._mapping.items() if k != "product_id"})
    return out


async def sendable(db: AsyncSession, warehouse_id: uuid.UUID, product_ids: list[uuid.UUID]) -> list[dict]:
    """What the branch can send of each (as services/stock.py check_transfer refuses the rest)."""
    rows = (await db.execute(text("""
        SELECT p.id, st.status IS NOT DISTINCT FROM 'tracked' AS counted, GREATEST(COALESCE(b.qty, 0), 0) AS free
          FROM products p
          LEFT JOIN stock_balances b ON b.tenant_id = :t AND b.product_id = p.id AND b.warehouse_id = :w
          LEFT JOIN warehouse_product_status st ON st.tenant_id = :t AND st.product_id = p.id AND st.warehouse_id = :w
         WHERE p.tenant_id = :t AND p.id = ANY(:ids)"""), {"t": bound_tenant_id(), "w": warehouse_id, "ids": product_ids})).all()
    return [{"product_id": r.id, "counted": r.counted, "free": r.free} for r in rows]


async def where_is(db: AsyncSession, product_id: uuid.UUID, user) -> dict:
    seen = await readable(db, user)
    params: dict = {"t": bound_tenant_id(), "p": product_id}
    if not await db.scalar(text("SELECT 1 FROM products WHERE tenant_id = :t AND id = :p"), params):
        raise NotFoundError(PRODUCT_NOT_FOUND)
    places = (await db.execute(text(f"""
        SELECT w.id, w.name, CASE WHEN st.status = 'tracked' THEN COALESCE(b.qty, 0) END AS qty
          FROM warehouses w
          LEFT JOIN stock_balances b ON b.tenant_id = :t AND b.product_id = :p AND b.warehouse_id = w.id
          LEFT JOIN warehouse_product_status st ON st.tenant_id = :t AND st.product_id = :p AND st.warehouse_id = w.id
         WHERE w.tenant_id = :t AND w.is_active{seen.sql("w.id", params)} ORDER BY w.name"""), params)).mappings().all()  # noqa: S608
    way = await db.scalar(text(f"""
        SELECT COALESCE(SUM(l.sent - l.arrived - l.back - l.lost), 0) FROM stock_transfer_lines l JOIN stock_transfers t ON t.id = l.transfer_id
         WHERE l.tenant_id = :t AND t.tenant_id = :t AND l.product_id = :p
           {seen.sql_any("ARRAY[t.from_warehouse_id::text, t.to_warehouse_id::text]", params)}"""), params)  # noqa: S608
    return {"places": places, "on_the_way": way, "total": sum((x["qty"] or ZERO for x in places), way) if seen.everything else None}
