"""Batches and expiry (FEFO): business logic.

receive() puts stock coming in into its batch; take() takes stock going out from the batches
that expire first. Called by the inventory pharmacy variant's after_movement hook, so it runs
for every stock movement of a workspace that tracks batches, in the movement's transaction.

What a count finds goes back to the batches the count before took it from, and the rest, which has no batch number or
date, into the batch NO_BATCH, which is taken last. It is sold, except a controlled medicine, until write_date() says
which batch it is.
"""
import uuid
from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import and_, case, exists, func, not_, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models.product import Product
from app.activities.pharmacy.modules.batches.models import NO_BATCH, Lot, LotMovement
from app.framework.units import stock_words
from app.platform.permissions.branches import Branches
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id

SELLABLE_OUT = ("sale", "transfer_out")  # these never take expired or quarantined stock
COUNTS = ("count", "stocktake", "stocktake_late")  # the ref_type of what a count changed (inventory/services/counting.count)


def _kind(movement_type) -> str:
    return str(movement_type).split(".")[-1]


# A controlled medicine is dispensed from a known batch only: its register names it.
_CONTROLLED = exists().where(Product.id == Lot.product_id, Product.extra["is_controlled"].astext == "true")
_NEEDS_DATE = and_(or_(Lot.expiry_date.is_(None), Lot.batch_number == NO_BATCH), _CONTROLLED)
WHERE_TO_WRITE = "اكتبهم من صفحة الصيدلية، «التشغيلات والصلاحية»."


def _for_sale(today: date):
    """The batches with stock that can leave the branch, sold or to another branch."""
    return (Lot.status == "active") & or_(Lot.expiry_date.is_(None), Lot.expiry_date >= today)


def lot_out(lot: Lot, qty: Decimal) -> dict:
    return {"lot_id": str(lot.id), "batch_number": lot.batch_number,
            "expiry_date": lot.expiry_date.isoformat() if lot.expiry_date else None,
            "unit_cost": float(lot.unit_cost) if lot.unit_cost is not None else None, "qty": qty}


def _no_batch(qty: Decimal, missing: bool) -> dict:
    return {"lot_id": None, "batch_number": NO_BATCH, "expiry_date": None, "unit_cost": None, "qty": qty, "missing": missing}


async def _put_back(db: AsyncSession, movement, qty: Decimal) -> list[dict]:
    """What the last count that found too little took from the batches goes back to each of them, up to what it took: the goods
    were there. The soonest to expire first, as they were taken, so what had expired never comes back as goods with no date."""
    took = (await db.execute(text("""
        WITH last AS (SELECT id, created_at FROM stock_movements WHERE tenant_id = :t AND product_id = :p AND warehouse_id = :w
                         AND movement_type = 'adjustment_out' AND ref_type = ANY(:counts) ORDER BY created_at DESC, id DESC LIMIT 1)
        SELECT x.lot_id, -SUM(x.qty) AS qty FROM last JOIN stock_movements m ON m.tenant_id = :t AND m.product_id = :p AND m.warehouse_id = :w
               AND (m.id = last.id OR m.created_at >= last.created_at AND m.movement_type <> 'adjustment_out' AND m.ref_type = ANY(:counts))
          JOIN batches_lot_movements x ON x.movement_id = m.id
         WHERE x.lot_id IN (SELECT y.lot_id FROM batches_lot_movements y WHERE y.movement_id = last.id)
         GROUP BY x.lot_id HAVING SUM(x.qty) < 0"""),
        {"t": bound_tenant_id(), "p": movement.product_id, "w": movement.warehouse_id, "counts": list(COUNTS)})).all()
    owed, left, back = dict(took), qty, []
    if not owed:
        return back
    for row in (await db.execute(select(Lot).where(Lot.id.in_(owed)).order_by(Lot.expiry_date.asc().nulls_last(), Lot.received_at)
                                 .with_for_update())).scalars().all():
        part = min(left, Decimal(str(owed[row.id])))
        if part <= 0:
            break
        row.qty = Decimal(str(row.qty)) + part
        db.add(LotMovement(lot_id=row.id, movement_id=movement.id, qty=part))
        back.append(lot_out(row, part))
        left -= part
    return back


async def receive(db: AsyncSession, movement, lot: dict | None, required: bool, counted: bool = False) -> list[dict]:
    """Stock coming in goes into its batch (created on first arrival). `counted`: found on the shelf by a count, which
    may know neither its batch nor its date."""
    batch = (lot or {}).get("batch_number")
    expiry = (lot or {}).get("expiry_date")
    if isinstance(expiry, str):
        expiry = date.fromisoformat(expiry[:10]) if expiry else None
    kind, qty, back = _kind(movement.movement_type), Decimal(str(movement.qty)), []
    if not batch:
        if required and kind in ("purchase", "opening_stock", "adjustment_in") and not (counted and expiry is None):
            raise HTTPException(422, "رقم التشغيلة وتاريخ الصلاحية مطلوبان عند استلام هذا الصنف")
        if counted and expiry is None:
            # No more than the branch has: what was sold past the batches (`waited`) never left one.
            held = Decimal(str(await db.scalar(select(func.sum(Lot.qty)).where(
                Lot.product_id == movement.product_id, Lot.warehouse_id == movement.warehouse_id, Lot.qty > 0)) or 0))
            qty = min(qty, max(await _balance(db, movement) - held, Decimal(0)))
            if not qty:
                return []
            back = await _put_back(db, movement, qty)
            qty -= sum(x["qty"] for x in back)
            if not qty:
                return back
        batch = NO_BATCH
    if required and batch != NO_BATCH and expiry is None and kind in ("purchase", "opening_stock", "adjustment_in"):
        raise HTTPException(422, f"تاريخ صلاحية التشغيلة {batch} مطلوب")
    row = (await db.execute(select(Lot).where(
        Lot.product_id == movement.product_id, Lot.warehouse_id == movement.warehouse_id, Lot.batch_number == batch,
    ).with_for_update())).scalar_one_or_none()
    if row is None:
        row = Lot(product_id=movement.product_id, warehouse_id=movement.warehouse_id, batch_number=batch,
                  expiry_date=expiry, qty=0, unit_cost=movement.unit_cost or (lot or {}).get("unit_cost"))
        db.add(row)
        await db.flush()
    elif expiry and row.expiry_date and expiry != row.expiry_date:
        raise HTTPException(422, f"التشغيلة {batch} مسجلة بتاريخ صلاحية {row.expiry_date.isoformat()}")
    elif expiry and not row.expiry_date:
        row.expiry_date = expiry
    row.qty = (row.qty or 0) + qty
    db.add(LotMovement(lot_id=row.id, movement_id=movement.id, qty=qty))
    return [*back, lot_out(row, qty)]


async def _balance(db: AsyncSession, movement) -> Decimal:
    """What the branch has of the product now, with this movement."""
    return Decimal(str(await db.scalar(text("SELECT qty FROM stock_balances WHERE tenant_id = :t AND product_id = :p AND warehouse_id = :w"),
                                       {"t": bound_tenant_id(), "p": movement.product_id, "w": movement.warehouse_id}) or 0))


def _shares(lots: list[Lot], need: Decimal, box: int | None) -> list[tuple[Lot, Decimal]]:
    """What each batch gives of `need`, in their order: first the whole boxes, when it leaves by the box, then whatever is left."""
    given: dict[uuid.UUID, Decimal] = {}
    for size in [box, None] if box else [None]:
        for row in lots:
            has = Decimal(str(row.qty)) - given.get(row.id, Decimal(0))
            part = min(need, has // size * size if size else has)
            if part > 0:
                given[row.id] = given.get(row.id, Decimal(0)) + part
                need -= part
    return [(row, given[row.id]) for row in lots if row.id in given]


async def take(db: AsyncSession, movement, lot: dict | None = None, sold_on: date | None = None, unseen=None,
               counted: bool = False, waited: bool = False, box: int | None = None) -> list[dict]:
    """Stock going out, first expiry first out. Sales and transfers skip expired and quarantined
    batches; a disposal (adjustment out) takes the named batch, or expired stock first. What has expired is judged
    today, or on `sold_on`: the day a till without a connection sold it.

    With `unseen`, the goods left before a count that didn't see them, so the batches lack them already: what is taken goes
    back (that movement brings it in), and what the batches no longer hold is of no known batch.

    `waited`: a sale whose goods are gone (sales/services/short.py): what no batch can give is of no known batch, `missing`.

    `counted`: a count found less. It is never refused: where the batches hold less than the balance did, they give up only
    what the count didn't find.

    `box`: what leaves is boxes of so many (inventory/services/small_unit.py), so each comes out of one batch while one has a whole box."""
    kind = _kind(movement.movement_type)
    need = Decimal(str(movement.qty))
    today = sold_on or clock.today()
    q = select(Lot).where(Lot.product_id == movement.product_id, Lot.warehouse_id == movement.warehouse_id, Lot.qty > 0)
    if lot and lot.get("batch_number"):
        q = q.where(Lot.batch_number == lot["batch_number"])
    if kind in SELLABLE_OUT:
        q = q.where(_for_sale(today))
    if kind == "sale":
        q = q.where(not_(_NEEDS_DATE))
    lots = (await db.execute(q.order_by(Lot.expiry_date.asc().nulls_last(), Lot.received_at).with_for_update())).scalars().all()
    if counted:
        held = sum((Decimal(str(row.qty)) for row in lots), Decimal(0))
        found = Decimal(0) if lot and lot.get("batch_number") else await _balance(db, movement)
        need = min(need, max(held - found, Decimal(0)))
    taken: list[dict] = []
    for row, part in _shares(lots, need, box):
        row.qty = Decimal(str(row.qty)) - part
        db.add(LotMovement(lot_id=row.id, movement_id=movement.id, qty=-part))
        taken.append(lot_out(row, part))
        need -= part
    cut = {}
    if need > 0 and kind in SELLABLE_OUT:
        cut = (await not_for_sale(db, [movement.product_id], movement.warehouse_id, today)).get((movement.product_id, movement.warehouse_id), {})
    if unseen is not None and (waited or not cut):
        by_id = {str(row.id): row for row in lots}
        for part in taken:
            row = by_id[part["lot_id"]]
            row.qty = Decimal(str(row.qty)) + part["qty"]
            db.add(LotMovement(lot_id=row.id, movement_id=unseen.id, qty=part["qty"]))
        if need > 0:
            taken.append(_no_batch(need, missing=bool(cut)))
        return taken
    if need > 0 and waited:
        return [*taken, _no_batch(need, missing=True)]
    if need > 0:
        name, unit = (await db.execute(text("SELECT name, unit FROM products WHERE id = :p"), {"p": movement.product_id})).one()
        if kind in SELLABLE_OUT:
            left = Decimal(str(movement.qty)) - need
            where = f" {WHERE_TO_WRITE}" if cut.get("needs_date") else ""
            raise HTTPException(409, f"المخزون غير كافي لـ {name} ({stock_words(left, unit, cut)}). الناقص {need.normalize():f}{'.' + where if where else ''}")
        raise HTTPException(409, f"الكمية أكبر من رصيد التشغيلات المتاح من «{name}»")
    return taken


async def not_for_sale(db: AsyncSession, product_ids: list | None = None, warehouse_id=None, on: date | None = None) -> dict:
    """What the branches have that `take` never sells: {(product, branch): {"expired": 3, "held": 0, "needs_date": 0}}. An
    expired batch that is quarantined too is expired."""
    today = on or clock.today()
    why = case((Lot.expiry_date < today, "expired"), (Lot.status != "active", "held"), else_="needs_date")
    q = (select(Lot.product_id, Lot.warehouse_id, *(func.sum(case((why == each, Lot.qty), else_=0)) for each in ("expired", "held", "needs_date")))
         .where(Lot.tenant_id == bound_tenant_id(), Lot.qty > 0, or_(not_(_for_sale(today)), _NEEDS_DATE)).group_by(Lot.product_id, Lot.warehouse_id))
    if product_ids is not None:
        q = q.where(Lot.product_id.in_(product_ids))
    if warehouse_id is not None:
        q = q.where(Lot.warehouse_id == warehouse_id)
    return {(product, branch): {"expired": Decimal(str(out)), "held": Decimal(str(held)), "needs_date": Decimal(str(undated))}
            for product, branch, out, held, undated in (await db.execute(q)).all()}


async def sold_undated(db: AsyncSession, product_ids: list | None = None, warehouse_id=None) -> dict:
    """How much of what `take` sells has no expiry date: {(product, branch): 4}. It is what goes out last."""
    q = (select(Lot.product_id, Lot.warehouse_id, func.sum(Lot.qty)).group_by(Lot.product_id, Lot.warehouse_id)
         .where(Lot.tenant_id == bound_tenant_id(), Lot.qty > 0, Lot.status == "active", Lot.expiry_date.is_(None), not_(_NEEDS_DATE)))
    if product_ids is not None:
        q = q.where(Lot.product_id.in_(product_ids))
    if warehouse_id is not None:
        q = q.where(Lot.warehouse_id == warehouse_id)
    return {(product, branch): Decimal(str(qty)) for product, branch, qty in (await db.execute(q)).all()}


async def undated(db: AsyncSession, branches: Branches, search: str = "", page: int = 1, page_size: int = 50) -> dict:
    """The medicines in stock with no expiry date, a row for each branch, by name. `total` and `pieces` are of all of them,
    whatever is searched for."""
    params = {"tid": bound_tenant_id()}
    everything = (await db.execute(text(f"""
        SELECT COUNT(DISTINCT product_id) AS products, COALESCE(SUM(qty), 0) AS pieces
          FROM batches_lots WHERE tenant_id = :tid AND qty > 0 AND expiry_date IS NULL{branches.sql("warehouse_id", params)}"""), params)).one()
    params = {"tid": bound_tenant_id(), "none": NO_BATCH, "like": f"%{search.strip()}%", "n": page_size, "skip": (page - 1) * page_size}
    rows = (await db.execute(text(f"""
        SELECT l.id, l.product_id, p.name AS product_name, p.name_en AS product_name_en, p.barcode, p.unit, l.warehouse_id,
               w.name AS warehouse_name, NULLIF(l.batch_number, :none) AS batch_number, l.qty, l.status,
               COALESCE((p.extra ->> 'is_controlled')::boolean, false) AS is_controlled, COUNT(*) OVER () AS found
          FROM batches_lots l JOIN products p ON p.id = l.product_id JOIN warehouses w ON w.id = l.warehouse_id
         WHERE l.tenant_id = :tid AND l.qty > 0 AND l.expiry_date IS NULL{branches.sql("l.warehouse_id", params)}
           AND (p.name ILIKE :like OR p.name_en ILIKE :like OR p.code ILIKE :like OR p.barcode ILIKE :like
                OR EXISTS (SELECT 1 FROM product_barcodes b WHERE b.product_id = p.id AND b.barcode ILIKE :like))
         ORDER BY p.name, w.name, l.id LIMIT :n OFFSET :skip"""), params)).mappings().all()
    found = rows[0]["found"] if rows else 0
    return {"items": [{k: v for k, v in r.items() if k != "found"} for r in rows], "found": found, "page": page,
            "pages": max(1, (found + page_size - 1) // page_size), "total": everything.products, "pieces": everything.pieces}


async def write_date(db: AsyncSession, lot: Lot, batch_number: str, expiry_date: date, qty: Decimal | None, seen: Decimal) -> tuple[Lot, Decimal]:
    """Says which batch goods without a date are, all of them or `qty`: they move into that batch, and what is left waits. `lot`
    is locked, and `seen` is how much the caller was shown, so what was sold or written since is never written over. Returns
    the batch and what is left. Stock doesn't change; the movements that brought the goods in follow them to their batch."""
    if batch_number == NO_BATCH:
        raise HTTPException(422, "اكتب رقم التشغيلة اللي على العلبة")
    held = Decimal(str(lot.qty))
    if lot.expiry_date is not None or held != seen:
        raise HTTPException(409, "الكمية دي اتغيّرت من ساعة ما فتحت الصفحة. بصّ عليها تاني وبعدها احفظ.")
    part = held if qty is None else qty
    if part > held:
        raise HTTPException(400, f"المكتوب أكتر من اللي من غير تاريخ ({held.normalize():f})")
    same = [Lot.product_id == lot.product_id, Lot.warehouse_id == lot.warehouse_id, Lot.batch_number == batch_number]
    into = (await db.execute(select(Lot).where(*same).with_for_update())).scalar_one_or_none()
    if into is None:
        into = Lot(product_id=lot.product_id, warehouse_id=lot.warehouse_id, batch_number=batch_number, expiry_date=expiry_date,
                   qty=0, unit_cost=lot.unit_cost, status=lot.status, received_at=lot.received_at)
        db.add(into)
        await db.flush()
    elif into.expiry_date and into.expiry_date != expiry_date:
        raise HTTPException(422, f"التشغيلة {batch_number} مسجلة بتاريخ صلاحية {into.expiry_date.isoformat()}")
    into.expiry_date = expiry_date
    if into.id == lot.id:  # it had its number, and lacked the date
        if part < held:
            raise HTTPException(422, f"التشغيلة {batch_number} كلها ليها تاريخ واحد. اكتبه للكمية كلها.")
        return into, Decimal(0)
    into.qty, lot.qty = Decimal(str(into.qty)) + part, held - part
    left = part
    came = (await db.execute(select(LotMovement.movement_id, func.sum(LotMovement.qty)).where(LotMovement.lot_id == lot.id)
                             .group_by(LotMovement.movement_id).having(func.sum(LotMovement.qty) > 0)
                             .order_by(func.max(LotMovement.created_at).desc()))).all()
    for movement_id, brought in came:
        if left <= 0:
            break
        n = min(left, Decimal(str(brought)))
        db.add_all([LotMovement(lot_id=lot.id, movement_id=movement_id, qty=-n), LotMovement(lot_id=into.id, movement_id=movement_id, qty=n)])
        left -= n
    return into, held - part


async def locked(db: AsyncSession, lot_id: uuid.UUID) -> Lot | None:
    """The batch as it is now, held until the caller commits."""
    return (await db.execute(select(Lot).where(Lot.id == lot_id).with_for_update().execution_options(populate_existing=True))).scalar_one_or_none()


async def expiring(db: AsyncSession, within_days: int, branches: Branches) -> list[dict]:
    """Batches in these branches, with stock, that are expired or expire within `within_days`, soonest first."""
    params = {"tid": bound_tenant_id(), "d": within_days, "today": clock.today()}
    rows = (await db.execute(text(f"""
        SELECT l.id, l.product_id, p.name AS product_name, l.warehouse_id, w.name AS warehouse_name, l.batch_number,
               l.expiry_date, l.qty, l.status, (l.expiry_date - CAST(:today AS date)) AS days_left
        FROM batches_lots l JOIN products p ON p.id = l.product_id JOIN warehouses w ON w.id = l.warehouse_id
        WHERE l.tenant_id = :tid AND l.qty > 0 AND l.expiry_date IS NOT NULL AND l.expiry_date <= CAST(:today AS date) + CAST(:d AS integer){branches.sql("l.warehouse_id", params)}
        ORDER BY l.expiry_date, p.name
    """), params)).mappings().all()
    return [dict(r) for r in rows]
