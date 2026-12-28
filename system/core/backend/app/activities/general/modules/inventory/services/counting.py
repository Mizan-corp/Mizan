"""Counting a branch's products (stocktaking).

What is found is compared with what is recorded, line by line:

- The first count of a product in a branch makes its balance known. What is found beyond the record was
  there all along: opening stock at its cost, never a gain.
- A later count is an adjustment: a surplus or a shortage.

Whoever works with stock counts. A line that changes a number the books already hold (a later count that
differs, or a first one below what purchases brought in) can hide a shortage, so it needs
`inventory:approve_count`. Without it that line is not saved: the answer says so, the audit log keeps
what was found, and the other lines are saved.
"""
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models.stock import MovementType
from app.activities.general.modules.inventory.models.warehouse import Warehouse
from app.activities.general.modules.inventory.schemas.stock import CountIn, CountLine
from app.activities.general.modules.inventory.services import stock
from app.core.exceptions import BusinessError, NotFoundError
from app.platform.audit.service import log as audit_log
from app.platform.permissions.access import can
from app.platform.tenancy.context import bound_tenant_id

APPROVE = "inventory:approve_count"
SAVED, NEEDS_APPROVAL, ALREADY_COUNTED = "saved", "needs_approval", "already_counted"


async def count(db: AsyncSession, data: CountIn, user, *, ref_type: str = "count", ref_id: uuid.UUID | None = None,
                counted_at: dict[uuid.UUID, datetime] | None = None) -> list[dict]:
    """Save a count, in the order sent; the caller checks access to the branch and commits. A mistake in
    the list (an unknown product, a service, one twice) refuses all of it before anything is saved.

    Each `qty` is what is on hand now. For a document that posts a count made earlier (a stocktake's
    approval): `ref_type` and `ref_id` go on its movements, and `counted_at` says when each product was
    counted, so a sale made offline is placed before or after that and not the approval (stock.missed_by_count).
    Its `qty` is what was counted plus `moved_since`."""
    warehouse = (await db.execute(select(Warehouse).where(Warehouse.id == data.warehouse_id))).scalar_one_or_none()
    if warehouse is None:
        raise NotFoundError("المخزن غير موجود")
    if not warehouse.is_active:
        raise BusinessError(f"المخزن «{warehouse.name}» موقوف")
    ids = [line.product_id for line in data.items]
    if len(set(ids)) < len(ids):
        raise BusinessError("فيه صنف مكتوب مرتين في الجرد. اكتب كل صنف مرة واحدة بكميته كلها.")
    kinds = {r.id: r for r in (await db.execute(text("SELECT id, name, kind FROM products WHERE id = ANY(:ids)"), {"ids": ids})).all()}
    if len(kinds) < len(ids):
        raise NotFoundError("الصنف غير موجود")
    for r in kinds.values():
        if r.kind == stock.SERVICE:
            raise BusinessError(stock.no_stock(r.name))
    # One order for the locks, whatever order the lines came in; the answer keeps the sender's.
    done = {line.product_id: await _line(db, data, line, user, ref_type, ref_id, (counted_at or {}).get(line.product_id)) for line in sorted(data.items, key=lambda i: str(i.product_id))}
    return [done[pid] for pid in ids]


async def _line(db: AsyncSession, data: CountIn, line: CountLine, user, ref_type, ref_id, counted_at) -> dict:
    # The product, then its balance: a receipt's order (stock._movement_cost).
    await db.execute(text("SELECT 1 FROM products WHERE id = :p FOR UPDATE"), {"p": line.product_id})
    recorded = await stock.get_balance(db, line.product_id, data.warehouse_id, for_update=True)
    here = await stock.branch_state(db, line.product_id, data.warehouse_id)
    found = Decimal(str(line.qty))
    difference = found - recorded
    first = not here.counted
    out = {"product_id": line.product_id, "status": SAVED, "first": first, "counted": found,
           "before": None if first else recorded, "difference": None if first else difference}
    if data.first_only and not first:
        return {**out, "status": ALREADY_COUNTED}
    said = {"product_id": str(line.product_id), "warehouse_id": str(data.warehouse_id), "first": first,
            "recorded": str(recorded), "counted": str(found)}
    if (difference < 0 if first else difference != 0) and not can(user, APPROVE):
        await audit_log(db, "stock", "count_refused", user.id, user.full_name, line.product_id, said,
                        f"جرد «{here.name}» محتاج اعتماد: المسجل {stock._qty_text(recorded)} والموجود {stock._qty_text(found)}")
        return {**out, "status": NEEDS_APPROVAL}
    if difference:
        kind = (MovementType.opening_stock if first else MovementType.adjustment_in) if difference > 0 else MovementType.adjustment_out
        lot = {k: getattr(line, k) for k in ("batch_number", "expiry_date") if getattr(line, k)} or None
        await stock.apply_movement(db, product_id=line.product_id, warehouse_id=data.warehouse_id, movement_type=kind,
                                   qty=abs(difference), unit_cost=line.unit_cost if difference > 0 else None,
                                   note=data.note or ("أول جرد" if first else "جرد"), created_by=user.id, ref_type=ref_type, ref_id=ref_id, lot=lot)
    await stock.mark_known(db, line.product_id, [data.warehouse_id])
    await db.execute(text("""
        UPDATE warehouse_product_status SET counted_at = COALESCE(CAST(:at AS timestamptz), now()),
               known_since = CASE WHEN :first THEN COALESCE(CAST(:at AS timestamptz), now()) ELSE known_since END
         WHERE tenant_id = :t AND product_id = :p AND warehouse_id = :w"""),
                     {"t": bound_tenant_id(), "p": line.product_id, "w": data.warehouse_id, "at": counted_at, "first": first})
    await audit_log(db, "stock", "count", user.id, user.full_name, line.product_id, said,
                    f"{'أول جرد' if first else 'جرد'} «{here.name}»: {stock._qty_text(found)}")
    return out


async def moved_since(db: AsyncSession, warehouse_id: uuid.UUID, since: dict[uuid.UUID, datetime]) -> dict[uuid.UUID, Decimal]:
    """What came into the branch, less what left it, of each product after its time in `since`. Not the
    change in its balance: goods that leave a branch that hasn't counted them are taken in first
    (stock._take_in), so there the balance stays as it was."""
    rows = (await db.execute(text("""
        SELECT v.product_id, COALESCE(SUM(CASE WHEN m.movement_type::text = ANY(:ins) THEN m.qty ELSE -m.qty END), 0) AS moved
          FROM unnest(CAST(:ids AS uuid[]), CAST(:at AS timestamptz[])) AS v(product_id, at)
          LEFT JOIN stock_movements m ON m.tenant_id = :t AND m.warehouse_id = :w AND m.product_id = v.product_id
                AND m.created_at > v.at AND m.note IS DISTINCT FROM :taken_in
         GROUP BY v.product_id"""), {"ins": list(stock.IN_TYPES), "ids": list(since), "at": list(since.values()), "t": bound_tenant_id(),
                                     "w": warehouse_id, "taken_in": stock.UNCOUNTED_NOTE})).all()
    return {r.product_id: r.moved for r in rows}


async def uncounted(db: AsyncSession, warehouse_id: uuid.UUID, *, search: str = "", page: int = 1, page_size: int = 50) -> dict:
    """What a branch still has to count: its active products that aren't counted there, without services
    and those the owner won't count; first the ones it sold most."""
    params = {"t": bound_tenant_id(), "w": warehouse_id, "like": f"%{search.strip()}%", "n": page_size, "skip": (page - 1) * page_size}
    rows = (await db.execute(text(f"""
        SELECT p.id AS product_id, p.name, p.name_en, p.is_demo, p.code, p.barcode, p.unit, COALESCE(m.sold, 0) AS sold, COUNT(*) OVER () AS total
          FROM products p
          LEFT JOIN warehouse_product_status s ON s.product_id = p.id AND s.warehouse_id = :w AND s.status = 'tracked'
          LEFT JOIN (SELECT product_id, SUM(CASE WHEN movement_type::text = 'sale' THEN qty ELSE -qty END) AS sold
                       FROM stock_movements WHERE tenant_id = :t AND warehouse_id = :w AND movement_type::text IN ('sale', 'return_in')
                      GROUP BY product_id) m ON m.product_id = p.id
         WHERE p.tenant_id = :t AND p.is_active AND p.kind <> '{stock.SERVICE}' AND NOT p.never_count AND s.product_id IS NULL
           AND (p.name ILIKE :like OR p.name_en ILIKE :like OR p.code ILIKE :like OR p.barcode ILIKE :like)
         ORDER BY sold DESC, p.name, p.id LIMIT :n OFFSET :skip"""), params)).mappings().all()
    total = rows[0]["total"] if rows else 0
    return {"items": [{k: v for k, v in r.items() if k != "total"} for r in rows], "total": total, "page": page,
            "pages": max(1, (total + page_size - 1) // page_size)}
