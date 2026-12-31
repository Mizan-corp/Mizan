"""Counting a branch's products (stocktaking).

What is found is compared with what is recorded, line by line:

- The first count of a product in a branch makes its balance known. What is found beyond the record was
  there all along: opening stock at its cost, never a gain.
- So does the first count of a balance the shop only said it had (imported, typed as opening stock, or the examples'):
  what is missing of that was never there. Only what is missing beyond it is a shortage (stock.Opening).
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
from app.activities.general.modules.inventory.schemas.stock import CountIn
from app.activities.general.modules.inventory.services import stock
from app.activities.general.modules.inventory.services.small_unit import InStock, units_of
from app.core.exceptions import BusinessError, NotFoundError
from app.platform.audit.service import log_many as audit_log_many
from app.platform.permissions.access import can
from app.platform.tenancy.context import bound_tenant_id

APPROVE = "inventory:approve_count"
SAVED, NEEDS_APPROVAL, ALREADY_COUNTED = "saved", "needs_approval", "already_counted"


async def count(db: AsyncSession, data: CountIn, user, *, ref_type: str = "count", ref_id: uuid.UUID | None = None,
                counted_at: dict[uuid.UUID, datetime] | None = None, openings: dict[uuid.UUID, stock.Opening] | None = None,
                kept: bool = False, later: stock.Later | None = None) -> list[dict]:
    """Save a count, in the order sent; the caller checks access to the branch and commits. A mistake in
    the list (an unknown product, a service, one twice) refuses all of it before anything is saved.

    Each `qty` is what is on hand now, in the product's own unit; `kept`: in the unit its stock is kept in (small_unit.py),
    which is also how the answer says it. For a document that posts a count made earlier (a stocktake's
    approval): `ref_type` and `ref_id` go on its movements (left out, they share an id of their own), and `counted_at` says when each product was
    counted, so a sale made offline is placed before or after that and not the approval (stock.missed_by_count).
    Its `qty` is what was counted plus `moved_since`. `openings`: for more of a count already posted, what is left of the
    opening stock it put right (looked up when None). `later`: the document settles what this changes in money, at its own end.

    What differs is told from the balances under their lock, which is held to the end: no sale of this branch comes in between."""
    warehouse = (await db.execute(select(Warehouse).where(Warehouse.id == data.warehouse_id))).scalar_one_or_none()
    if warehouse is None:
        raise NotFoundError("المخزن غير موجود")
    if not warehouse.is_active:
        raise BusinessError(f"المخزن «{warehouse.name}» موقوف")
    ids = [line.product_id for line in data.items]
    if len(set(ids)) < len(ids):
        raise BusinessError("فيه صنف مكتوب مرتين في الجرد. اكتب كل صنف مرة واحدة بكميته كلها.")
    products = await stock.lock_many(db, data.warehouse_id, ids, values=False)
    if len(products) < len(ids):
        raise NotFoundError("الصنف غير موجود")
    for here in products.values():
        if here.kind == stock.SERVICE:
            raise BusinessError(stock.no_stock(here.name))

    units = {} if kept else await units_of(db, ids)
    if openings is None:
        openings = await stock.never_counted_openings(db, data.warehouse_id, ids)

    may_approve = can(user, APPROVE)
    out, history, differences, saved = [], [], [], {}
    for line in data.items:
        here = products[line.product_id]
        recorded, first = here.balance, not here.counted
        found = InStock(line.qty) if kept else units[line.product_id].stock(line.qty)
        difference = found - recorded
        answer = {"product_id": line.product_id, "status": SAVED, "first": first, "counted": found,
                  "before": None if first else recorded, "difference": None if first else difference}
        out.append(answer)
        if data.first_only and not first:
            answer["status"] = ALREADY_COUNTED
            continue
        said = {"product_id": str(line.product_id), "product": here.name, "warehouse_id": str(data.warehouse_id), "first": first,
                "recorded": str(recorded), "counted": str(found)}
        if (difference < 0 if first else difference != 0) and not may_approve:
            answer["status"] = NEEDS_APPROVAL
            history.append(("count_refused", line.product_id, said,
                            f"جرد «{here.name}» محتاج اعتماد: المسجل {stock._qty_text(recorded)} والموجود {stock._qty_text(found)}"))
            continue
        # Nothing recorded, or a number the shop only said: opening stock. Otherwise a surplus or a shortage.
        opening = stock.Opening(abs(difference)) if first else openings.get(line.product_id)
        up = MovementType.adjustment_in if difference > 0 else MovementType.adjustment_out
        for kind, qty, right in opening.shares(difference) if opening else [(up, abs(difference), False)] if difference else []:
            differences.append(stock.Difference(
                line.product_id, kind, InStock(qty), line.unit_cost if difference > 0 else None, data.note or ("أول جرد" if opening else "جرد"),
                {k: getattr(line, k) for k in ("batch_number", "expiry_date") if getattr(line, k)} or None,
                first=right and kind == MovementType.adjustment_out))
        saved[line.product_id] = (counted_at or {}).get(line.product_id)
        history.append(("count", line.product_id, said, f"{'أول جرد' if first else 'جرد'} «{here.name}»: {stock._qty_text(found)}"))
    money = later or await stock.lines_first(db, [d.product_id for d in differences])
    await stock.apply_differences(db, data.warehouse_id, differences, created_by=user.id, ref_type=ref_type, ref_id=ref_id or uuid.uuid4(), later=money)
    await stock.mark_counted(db, data.warehouse_id, saved, first=[p for p in saved if p in openings])
    await audit_log_many(db, "stock", history, user.id, user.full_name, branch_id=data.warehouse_id)
    if later is None:
        await stock.settle(db, money, user.id)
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
