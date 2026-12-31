"""Purchase service — business logic for purchase orders, receiving, supplier prices."""
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from fastapi import HTTPException
from sqlalchemy import or_, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BusinessError, NotFoundError
from app.core.pagination import Page
from app.framework import idempotency
from app.framework.events import notify
from app.activities.general.modules.finance.services import accounts
from app.activities.general.modules.inventory.models.product import Product, Subcategory
from app.activities.general.modules.purchases import no_supplier, pricing
from app.activities.general.modules.purchases.models.purchase import POStatus, PurchaseOrder, PurchaseOrderItem
from app.activities.general.modules.inventory.models.stock import MovementType
from app.activities.general.modules.purchases.models.supplier_price import SupplierPrice
from app.platform.audit.service import changed, log as audit_log, with_names
from app.activities.general.modules.purchases.owed import PERSON
from app.platform.auth.models.user import User
from app.platform.permissions.branches import Branches, must_change, must_read
from app.activities.general.modules.inventory.schemas.stock import StockMovementCreate
from app.activities.general.modules.purchases.schemas.supplier_price import (
    SupplierPriceOut,
)
from app.activities.general.modules.inventory.services.stock import IN_ALL_BRANCHES, LOW_STOCK, SERVICE, lines_first, lock_many, no_stock, record_movement, settle
from app.platform.tenancy.context import bound_tenant_id

# What a supplier is owed is changed under this. A receipt or a return that has named him holds his row against FOR UPDATE, and two of
# them would wait for one another; this one lets them name him.
OWED = "SELECT 1 FROM suppliers WHERE id = :sid FOR NO KEY UPDATE"

# ── Purchase Suggestions ────────────────────────────────────────────────────

SUGGESTIONS_LIMIT = 500


async def get_purchase_suggestions(db: AsyncSession) -> list[dict[str, Any]]:
    """The products that are low (inventory/services/stock.LOW_STOCK, the one rule): the lowest stock
    across all branches first, at most 500."""
    rows = await db.execute(text(f"""
        SELECT p.id, p.name, p.name_en, p.barcode AS sku, p.cost_price, p.reorder_point, p.reorder_qty,
               COALESCE(b.qty, 0) AS total_stock, p.unit
        FROM products p {IN_ALL_BRANCHES}
        WHERE p.tenant_id = :tid AND {LOW_STOCK}
        ORDER BY total_stock ASC, p.name
        LIMIT :lim
    """), {"tid": bound_tenant_id(), "lim": SUGGESTIONS_LIMIT})
    return [dict(r._mapping) for r in rows.fetchall()]


# ── Purchase Orders CRUD ────────────────────────────────────────────────────

# An order's total from its lines: what was received (with its VAT) once received in whole or in
# part, what was ordered before. A line's received value is kept in net_amount + tax_amount from
# every receipt; lines received before those columns existed fall back to quantity × cost.
TOTAL_SQL = """ROUND(COALESCE((SELECT SUM(CASE WHEN po.status IN ('received', 'partial')
                                                 THEN COALESCE(i.net_amount + i.tax_amount, i.qty_received * i.unit_cost)
                                                 ELSE i.qty_ordered * i.unit_cost END)
                               FROM purchase_order_items i WHERE i.po_id = po.id), 0), 2)"""


FINANCE_NEEDED = "دفع مبلغ للمورد أو استلام مبلغ منه في خزنة أو محفظة يتطلب صلاحية المالية"
ORDER_NOT_FOUND = "أمر الشراء غير موجود"
THIS_ORDER = "أمر الشراء ده"
SUPPLIER_NOT_FOUND = "المورد غير موجود"
PRODUCT_NOT_FOUND = "الصنف غير موجود"
SUPPLIER_PRICE_NOT_FOUND = "سعر المورد غير موجود"
STATUSES = ("draft", "partial", "received", "cancelled")


async def order_in_reach(db: AsyncSession, po_id: uuid.UUID, user: User, reach=must_read) -> None:
    """The order, in a branch the user reads (`reach` must_change: one they work in)."""
    row = (await db.execute(select(PurchaseOrder.warehouse_id).where(PurchaseOrder.id == po_id))).first()
    if not row:
        raise NotFoundError(ORDER_NOT_FOUND)
    await reach(db, user, row.warehouse_id, missing=ORDER_NOT_FOUND, what=THIS_ORDER)


async def order_warehouse(db: AsyncSession, po_id: uuid.UUID) -> tuple[uuid.UUID, Decimal]:
    """An order's warehouse and the amount it plans to pay on receipt (for the routes' checks): the
    plan applies to a draft's first receipt only."""
    row = (await db.execute(text("SELECT warehouse_id, amount_paid, status FROM purchase_orders WHERE id = :id"),
                            {"id": po_id})).first()
    if not row:
        raise NotFoundError(ORDER_NOT_FOUND)
    planned = Decimal(str(row.amount_paid or 0)) if str(row.status).split(".")[-1] == "draft" else Decimal("0")
    return row.warehouse_id, planned


async def _check_refs(db: AsyncSession, *, warehouse_id=None, supplier_id=None, product_ids=()) -> None:
    """The order's warehouse (active), supplier and products exist in this workspace: unknown ids are a
    404, not a foreign-key error."""
    if warehouse_id is not None and not await db.scalar(
            text("SELECT 1 FROM warehouses WHERE id = :id AND is_active"), {"id": warehouse_id}):
        raise NotFoundError("المخزن غير موجود أو موقوف")
    if supplier_id is not None and not await db.scalar(text("SELECT 1 FROM suppliers WHERE id = :id AND type <> :person"),
                                                             {"id": supplier_id, "person": PERSON}):
        raise NotFoundError(SUPPLIER_NOT_FOUND)
    ids = list({*product_ids})
    if ids:
        found = (await db.execute(text("SELECT id, name, kind FROM products WHERE id = ANY(:ids)"), {"ids": ids})).all()
        if len(found) != len(ids):
            raise NotFoundError("صنف غير موجود")
        if service := next((p for p in found if p.kind == SERVICE), None):
            raise HTTPException(400, f"{no_stock(service.name)}، فمش بتتطلب في أمر شراء. سجّل تكلفتها كمصروف.")


def _one_line_per_product(items) -> None:
    """A product appears once in an order (receipts and returns count per product)."""
    seen = set()
    for i in items:
        if i.product_id in seen:
            raise HTTPException(400, "الصنف مكرر في أمر الشراء — اجمع كميته في سطر واحد")
        seen.add(i.product_id)


def _status(po) -> str:
    return str(po.status).split(".")[-1]


def list_filters(status: str | None = None, supplier_id: uuid.UUID | None = None, search: str | None = None) -> tuple[str, dict]:
    """The WHERE of an orders list (purchase_orders po, suppliers s): the page's and its Excel download's."""
    where, params = ["1=1"], {"tid": bound_tenant_id()}
    if status:
        where.append("po.status = CAST(:status AS po_status_enum)")
        params["status"] = status
    if supplier_id:
        where.append("po.supplier_id = :sid")
        params["sid"] = supplier_id
    if search:
        where.append("(po.po_number ILIKE :q OR s.name ILIKE :q)")
        params["q"] = f"%{search}%"
    return " AND ".join(where), params


async def list_purchases(db: AsyncSession, page: int = 1, page_size: int = 50, status: str | None = None,
                         supplier_id: uuid.UUID | None = None, search: str | None = None, *, branches: Branches) -> Page:
    where, params = list_filters(status, supplier_id, search)
    base_sql = """
        FROM purchase_orders po
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        LEFT JOIN warehouses w ON w.id = po.warehouse_id
        LEFT JOIN users u ON u.id = po.created_by
        WHERE po.tenant_id = :tid AND """ + where + branches.sql("po.warehouse_id", params)
    total = (await db.execute(text("SELECT COUNT(*) " + base_sql), params)).scalar()
    rows = await db.execute(text("""
        SELECT po.*, s.name as supplier_name, w.name as warehouse_name,
               u.full_name as created_by_name, """ + TOTAL_SQL + """ AS total
    """ + base_sql + " ORDER BY po.created_at DESC, po.id DESC OFFSET :offset LIMIT :limit"),
        {**params, "offset": (page - 1) * page_size, "limit": page_size},
    )
    items = [dict(r._mapping) for r in rows.fetchall()]
    return Page(items=items, total=total, page=page, size=page_size, pages=max(1, (total + page_size - 1) // page_size))


async def get_purchase(db: AsyncSession, po_id: uuid.UUID) -> dict[str, Any]:
    """The order with its lines (ordered, received, what is left), its goods receipts (each with its
    lines), its returns and the movements on the supplier's account it made (invoices, payments made
    with a receipt, returns)."""
    po_row = await db.execute(text("""
        SELECT po.*, s.name as supplier_name, w.name as warehouse_name, u.full_name AS created_by_name,
               """ + TOTAL_SQL + """ AS total,
               CASE WHEN po.supplier_id IS NULL THEN """ + no_supplier.LEFT_SQL.format(po="po") + """ ELSE 0 END AS owed_to_nobody,
               ROUND(COALESCE((SELECT SUM(i.qty_ordered * i.unit_cost) FROM purchase_order_items i
                               WHERE i.po_id = po.id), 0), 2) AS ordered_total
        FROM purchase_orders po
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        LEFT JOIN warehouses w ON w.id = po.warehouse_id
        LEFT JOIN users u ON u.id = po.created_by
        WHERE po.id = :id
    """), {"id": po_id})
    po = po_row.fetchone()
    if not po:
        raise NotFoundError(ORDER_NOT_FOUND)
    items_row = await db.execute(text("""
        SELECT poi.*, p.name as product_name, p.name_en AS product_name_en, p.barcode as sku, p.unit, p.cost_price as current_cost,
               GREATEST(poi.qty_ordered - COALESCE(poi.qty_received, 0), 0) AS qty_remaining
        FROM purchase_order_items poi
        JOIN products p ON p.id = poi.product_id
        WHERE poi.tenant_id = :tid AND poi.po_id = :po_id
        ORDER BY poi.line_no, p.name, poi.id
    """), {"tid": bound_tenant_id(), "po_id": po_id})
    receipts = (await db.execute(text("""
        SELECT r.*, u.full_name AS created_by_name, sf.name AS safe_name, pw.name AS wallet_name
        FROM purchase_receipts r
        LEFT JOIN users u ON u.id = r.created_by
        LEFT JOIN safes sf ON sf.id = r.safe_id
        LEFT JOIN payment_wallets pw ON pw.id = r.wallet_id
        WHERE r.tenant_id = :tid AND r.po_id = :po ORDER BY r.seq
    """), {"tid": bound_tenant_id(), "po": po_id})).mappings().all()
    lines = (await db.execute(text("""
        SELECT ri.*, p.name AS product_name, p.name_en AS product_name_en FROM purchase_receipt_items ri JOIN products p ON p.id = ri.product_id
        WHERE ri.tenant_id = :tid AND ri.receipt_id = ANY(:ids) ORDER BY p.name
    """), {"tid": bound_tenant_id(), "ids": [r["id"] for r in receipts]})).mappings().all()
    payments = (await db.execute(text("""
        SELECT st.id, st.type, st.amount, st.reference_doc, st.notes, st.method, st.created_at,
               sf.name AS safe_name, pw.name AS wallet_name
        FROM supplier_transactions st
        LEFT JOIN safes sf ON sf.id = st.safe_id
        LEFT JOIN payment_wallets pw ON pw.id = st.wallet_id
        WHERE st.tenant_id = :tid AND st.purchase_id = :po ORDER BY st.created_at, st.id
    """), {"tid": bound_tenant_id(), "po": po_id})).mappings().all()
    returns = (await db.execute(text("""
        SELECT r.id, r.return_number, r.total, r.tax_amount, r.refund_amount, r.notes, r.created_at,
               u.full_name AS created_by_name
        FROM purchase_returns r LEFT JOIN users u ON u.id = r.created_by
        WHERE r.tenant_id = :tid AND r.po_id = :po ORDER BY r.created_at
    """), {"tid": bound_tenant_id(), "po": po_id})).mappings().all()
    return {**dict(po._mapping), "items": [dict(r._mapping) for r in items_row.fetchall()], "waiting": [dict(r._mapping) for r in await pricing.of_order(db, po_id)],
            "receipts": [{**dict(r), "items": [dict(i) for i in lines if i["receipt_id"] == r["id"]]} for r in receipts],
            "payments": [dict(p) for p in payments], "returns": [dict(r) for r in returns]}


async def create_purchase(
    db: AsyncSession,
    data: Any,
    current_user: User,
) -> dict[str, Any]:
    from sqlalchemy import text as _text
    _one_line_per_product(data.items)
    await _check_refs(db, warehouse_id=data.warehouse_id, supplier_id=data.supplier_id,
                      product_ids=[i.product_id for i in data.items])
    if data.safe_id and data.wallet_id:
        from app.activities.general.modules.finance.services.payments import ONE_SOURCE

        raise HTTPException(400, ONE_SOURCE)
    await accounts.must_run(db, current_user, data.safe_id, data.wallet_id)
    seq = (await db.execute(_text("SELECT nextval('purchase_seq')"))).scalar()
    po_number = f"PO-{seq:06d}"
    po = PurchaseOrder(
        po_number=po_number,
        supplier_id=data.supplier_id,
        warehouse_id=data.warehouse_id,
        created_by=current_user.id,
        notes=data.notes,
        prices_include_vat=getattr(data, "prices_include_vat", None),
    )
    db.add(po)
    await db.flush()
    if data.amount_paid or data.received_by_name or data.safe_id or data.wallet_id:
        await db.execute(_text(
            "UPDATE purchase_orders SET amount_paid=:ap, received_by_name=:rbn, safe_id=:sid, wallet_id=:wid WHERE id=:id"
        ), {"ap": data.amount_paid or 0, "rbn": data.received_by_name or "", "sid": data.safe_id,
            "wid": data.wallet_id, "id": po.id})
    for n, item in enumerate(data.items, 1):
        db.add(PurchaseOrderItem(
            po_id=po.id,
            line_no=n,
            product_id=item.product_id,
            qty_ordered=item.qty,
            unit_cost=item.unit_cost,
            notes=item.notes,
        ))
    await audit_log(db, "purchase", "create", current_user.id, current_user.full_name, po.id,
                    {"po_number": po_number, "items": len(data.items), "total": str(sum(i.qty * (i.unit_cost or 0) for i in data.items))},
                    f"أمر شراء {po_number}", branch_id=po.warehouse_id)
    await db.commit()
    await db.refresh(po)
    return {"id": str(po.id), "po_number": po.po_number, "status": po.status}


async def _draft_for_change(db: AsyncSession, po_id: uuid.UUID, user: User, what: str) -> PurchaseOrder:
    """A draft order, locked, in a branch the user works in; anything else is refused."""
    po = (await db.execute(select(PurchaseOrder).where(PurchaseOrder.id == po_id).with_for_update())).scalar_one_or_none()
    if not po:
        raise NotFoundError(ORDER_NOT_FOUND)
    await must_change(db, user, po.warehouse_id, missing=ORDER_NOT_FOUND, what=THIS_ORDER)
    if _status(po) != "draft":
        raise BusinessError(f"لا {what} إلا أمر شراء في حالة المسودة — هذا الأمر "
                            + {"partial": "مستلم جزئياً", "received": "مستلم", "cancelled": "ملغي"}.get(_status(po), _status(po)))
    return po


async def update_purchase(
    db: AsyncSession,
    po_id: uuid.UUID,
    data: Any,
    current_user: User,
) -> dict[str, bool]:
    """Change a draft: supplier, branch (one the user works in), notes and lines. Audited."""
    from app.dependencies import verify_warehouse_access
    po = await _draft_for_change(db, po_id, current_user, "يُعدَّل")
    if data.items is not None:
        _one_line_per_product(data.items)
    await _check_refs(db, supplier_id=data.supplier_id, warehouse_id=data.warehouse_id,
                      product_ids=[i.product_id for i in data.items or []])

    lines = text("SELECT COUNT(*) AS items, COALESCE(SUM(qty_ordered * unit_cost), 0) AS total FROM purchase_order_items"
                 " WHERE tenant_id = :tid AND po_id = :id")
    before = {"supplier_id": po.supplier_id, "warehouse_id": po.warehouse_id, "notes": po.notes,
              **(await db.execute(lines, {"tid": bound_tenant_id(), "id": po_id})).mappings().one()}
    if data.supplier_id is not None:
        po.supplier_id = data.supplier_id
    elif data.clear_supplier:
        po.supplier_id = None
    if data.warehouse_id is not None and data.warehouse_id != po.warehouse_id:
        await verify_warehouse_access(db, current_user, data.warehouse_id)
        po.warehouse_id = data.warehouse_id
    if data.notes is not None:
        po.notes = data.notes

    if data.items is not None:
        await db.execute(text("DELETE FROM purchase_order_items WHERE tenant_id = :tid AND po_id=:id"),
                         {"tid": bound_tenant_id(), "id": po_id})
        for n, item in enumerate(data.items, 1):
            db.add(PurchaseOrderItem(
                po_id=po.id,
                line_no=n,
                product_id=item.product_id,
                qty_ordered=item.qty,
                unit_cost=item.unit_cost,
                notes=item.notes,
            ))
    await db.flush()
    after = {"supplier_id": po.supplier_id, "warehouse_id": po.warehouse_id, "notes": po.notes,
             **(await db.execute(lines, {"tid": bound_tenant_id(), "id": po_id})).mappings().one()}
    changes = await with_names(db, changed(before, after), {"supplier_id": "suppliers", "warehouse_id": "warehouses"})
    await audit_log(db, "purchase", "update", current_user.id, current_user.full_name, po.id, {"po_number": po.po_number, **changes},
                    f"تعديل أمر الشراء {po.po_number}", branch_id=po.warehouse_id)
    await db.commit()
    return {"ok": True}


async def cancel_purchase(db: AsyncSession, po_id: uuid.UUID, user: User, reason: str | None = None) -> dict:
    """Cancel a draft: it stays, marked cancelled, and can't be received. Audited."""
    po = await _draft_for_change(db, po_id, user, "يُلغى")
    po.status = POStatus.cancelled
    po.notes = (po.notes + " — " if po.notes else "") + "أُلغي" + (f": {reason}" if reason else "")
    await audit_log(db, "purchase", "cancel", user.id, user.full_name, po.id, {"reason": reason or ""},
                    f"إلغاء أمر الشراء {po.po_number}", branch_id=po.warehouse_id)
    await db.commit()
    return {"id": str(po.id), "po_number": po.po_number, "status": "cancelled"}


async def delete_purchase(db: AsyncSession, po_id: uuid.UUID, user: User) -> None:
    """Delete a draft (nothing was received or paid with it). Audited."""
    po = await _draft_for_change(db, po_id, user, "يُحذف")
    from app.framework import files

    number, branch = po.po_number, po.warehouse_id
    await db.execute(text("DELETE FROM purchase_order_items WHERE tenant_id = :tid AND po_id = :id"),
                     {"tid": po.tenant_id, "id": po.id})
    await db.execute(text("DELETE FROM purchase_orders WHERE id = :id"), {"id": po.id})
    await files.remove(db, kind="po_invoice", owner_id=str(po_id))
    await audit_log(db, "purchase", "delete", user.id, user.full_name, po_id, {"po_number": number},
                    f"حذف مسودة أمر الشراء {number}", branch_id=branch)
    await db.commit()


async def close_purchase(db: AsyncSession, po_id: uuid.UUID, user: User, reason: str | None = None) -> dict:
    """A partly received order whose rest won't come: it becomes received with what arrived (nothing
    is posted; each receipt already posted its own part). Audited."""
    po = (await db.execute(select(PurchaseOrder).where(PurchaseOrder.id == po_id).with_for_update())).scalar_one_or_none()
    if not po:
        raise NotFoundError(ORDER_NOT_FOUND)
    await must_change(db, user, po.warehouse_id, missing=ORDER_NOT_FOUND, what=THIS_ORDER)
    if _status(po) != "partial":
        raise BusinessError("يُغلق أمر الشراء المستلم جزئياً فقط — المسودة تُلغى، والمستلم بالكامل مغلق بالفعل")
    po.status = POStatus.received
    po.notes = (po.notes + " — " if po.notes else "") + "أُغلق دون استلام الباقي" + (f": {reason}" if reason else "")
    await audit_log(db, "purchase", "close", user.id, user.full_name, po.id, {"reason": reason or ""},
                    f"إغلاق أمر الشراء {po.po_number} دون استلام الباقي", branch_id=po.warehouse_id)
    await db.commit()
    return {"id": str(po.id), "po_number": po.po_number, "status": "received"}


def _qty_text(q) -> str:
    return f"{Decimal(str(q)).normalize():f}"


async def receive_purchase(
    db: AsyncSession,
    po_id: uuid.UUID,
    data: Any,
    current_user: User,
    key: str | None = None,
) -> dict[str, str]:
    """Receive what arrived of an order (PUR-4): a goods receipt (GRN-000001) with, per line, the
    quantity (what is left of the line when not given; 0 for nothing this time; never more than is
    left), its unit cost (the order's when not given), batch and expiry. Stock comes in, the supplier
    is owed the receipt's value (an order without one is paid in full, or given one here: no_supplier.py),
    what is paid with it leaves a safe or wallet, and the ledger posts it
    (`purchase.received`, one entry per receipt). The order becomes partly received, or received
    once every line has arrived in full."""
    from app.activities.general.modules.purchases.models.purchase_receipt import PurchaseReceipt, PurchaseReceiptItem
    from app.platform.archive.numbering import next_number
    sent = {"po_id": po_id, **data.model_dump(exclude={"client_id"})} if key else {}
    if (first := await idempotency.claim(db, "purchase.receive", key, sent, current_user.id)) is not None:
        return first
    result = await db.execute(select(PurchaseOrder).where(PurchaseOrder.id == po_id).with_for_update())
    po = result.scalar_one_or_none()
    if not po:
        raise NotFoundError(ORDER_NOT_FOUND)
    status_before = _status(po)
    if status_before == "received":
        raise BusinessError("أمر الشراء مستلم بالفعل (بالكامل)")
    if status_before == "cancelled":
        raise BusinessError("أمر الشراء ملغي")
    left_before = None
    if data.supplier_id and data.supplier_id != po.supplier_id:
        await _check_refs(db, supplier_id=data.supplier_id)
        left_before = await no_supplier.choose(db, po, data.supplier_id)

    items = (await db.execute(select(PurchaseOrderItem).where(PurchaseOrderItem.po_id == po_id)
                              .order_by(PurchaseOrderItem.id))).scalars().all()
    by_item = {i.item_id: i for i in data.items if i.item_id is not None}
    by_product = {i.product_id: i for i in data.items if i.item_id is None}
    known = {i.id for i in items}
    if unknown := [str(k) for k in by_item if k not in known]:
        raise HTTPException(400, f"سطر غير موجود في أمر الشراء ({len(unknown)})")
    if [p for p in by_product if p not in {i.product_id for i in items}]:
        raise HTTPException(400, "الصنف ليس ضمن أمر الشراء هذا")

    # VAT (ADR-014 D6): each line's tax from the product's code now; the order's unit costs include
    # VAT or not as the receipt (or the order) says, else as the workspace's setting says. Stock and
    # the average cost (D5) take the cost without VAT, which the workspace gets back as input VAT.
    from app.platform.settings import vat

    vat_cfg = await vat.vat_settings(db)
    inclusive = next((v for v in (data.prices_include_vat, po.prices_include_vat) if v is not None),
                     vat_cfg.prices_include_vat)
    codes = await vat.product_tax_codes(db, [i.product_id for i in items]) if vat_cfg.registered else {}
    update_cost_price = await auto_update_purchase_price(db)
    names = dict((await db.execute(select(Product.id, Product.name)
                                   .where(Product.id.in_([i.product_id for i in items] or [uuid.uuid4()])))).all())

    plan = []  # (line, qty, unit cost, override)
    for item in items:
        override = by_item.get(item.id) or by_product.get(item.product_id)
        left = max(Decimal("0"), Decimal(str(item.qty_ordered)) - Decimal(str(item.qty_received or 0)))
        qty = Decimal(str(override.qty_received)) if override is not None and override.qty_received is not None else left
        if qty > left:
            raise HTTPException(400, f"الكمية المستلمة من «{names.get(item.product_id, '')}» ({_qty_text(qty)}) أكبر من "
                                     f"المتبقي في الأمر ({_qty_text(left)}) — سجّل الزيادة بأمر شراء جديد")
        if qty <= 0:
            continue
        # 0 is free. None: nobody knows the price yet, and someone has to be owed for it later (pricing.py).
        cost = override.unit_cost if override is not None and override.unit_cost is not None \
            else None if override is not None and override.price_later else item.unit_cost
        if cost is None and not po.supplier_id:
            raise HTTPException(400, pricing.needs_a_price(names.get(item.product_id, ""), po.supplier_id))
        plan.append((item, qty, cost, override))
    if not plan:
        raise HTTPException(400, "لا توجد كميات للاستلام — أدخل كمية سطر واحد على الأقل")

    seq = int(await db.scalar(text("SELECT COALESCE(MAX(seq), 0) FROM purchase_receipts WHERE tenant_id = :tid AND po_id = :po"),
                              {"tid": bound_tenant_id(), "po": po.id}) or 0) + 1
    receipt = PurchaseReceipt(receipt_number=await next_number(db, "GRN"), po_id=po.id, seq=seq,
                              warehouse_id=po.warehouse_id, supplier_id=po.supplier_id, notes=data.notes,
                              created_by=current_user.id)
    db.add(receipt)
    await db.flush()

    products = [item.product_id for item, *_ in plan]
    await lock_many(db, po.warehouse_id, products, values=False)
    later = await lines_first(db, products)
    costs = text("SELECT id, name, ROUND(avg_cost, 4) AS avg_cost, cost_price FROM products WHERE id = ANY(:ids) ORDER BY name")
    received = {"ids": products}
    costs_before = {r["id"]: r for r in (await db.execute(costs, received)).mappings()}
    line_taxes, held, exact, paid = [], Decimal("0"), Decimal("0"), []
    for item, qty, cost, override in plan:
        if cost is None:
            tax = vat.LineTax(None, Decimal("0"), Decimal("0"), Decimal("0"))
            cost_net, worth = await pricing.came_in_at(db, item.product_id, qty)
            held += worth
        else:
            tax = vat.line_tax(qty * cost, codes.get(item.product_id), vat_cfg.registered, inclusive)
            cost_net = (tax.net / qty).quantize(Decimal("0.0001")) if vat_cfg.registered else cost
            before, exact = exact, exact + qty * cost  # without VAT, the lines' amounts add up to the receipt's total
            worth = tax.net if vat_cfg.registered else exact.quantize(Decimal("0.01")) - before.quantize(Decimal("0.01"))
        line_taxes.append(tax)
        batch = override.batch_number if override is not None else None
        expiry = override.expiry_date if override is not None else None
        db.add(PurchaseReceiptItem(receipt_id=receipt.id, po_item_id=item.id, product_id=item.product_id, qty=qty,
                                   unit_cost=cost, batch_number=batch, expiry_date=expiry, tax_code=tax.tax_code,
                                   tax_rate=tax.tax_rate, tax_amount=tax.tax, net_amount=tax.net))

        mv = StockMovementCreate(
            product_id=item.product_id,
            warehouse_id=po.warehouse_id,
            movement_type=MovementType.purchase,
            qty=qty,
            unit_cost=cost_net,
            batch_number=batch,
            expiry_date=expiry,
            note=f"استلام {receipt.receipt_number} — {po.po_number}",
        )
        await record_movement(db, mv, current_user.id, ref_id=po.id, ref_type="purchase", purchase_id=po.id, value=worth, later=later)
        # The line keeps what arrived in all its receipts: quantity, value without VAT and VAT. Its
        # unit cost stays the order's (each receipt keeps its own cost).
        item.qty_received = Decimal(str(item.qty_received or 0)) + qty
        item.tax_amount = Decimal(str(item.tax_amount or 0)) + tax.tax
        item.net_amount = Decimal(str(item.net_amount or 0)) + tax.net
        if cost is not None:
            item.tax_code, item.tax_rate = tax.tax_code, tax.tax_rate
            item.unit_cost = cost if item.unit_cost is None else item.unit_cost
            paid.append((item.product_id, cost_net.quantize(Decimal("0.01"))))
    await settle(db, later, current_user.id)
    for product_id, last_cost in paid:  # until it has its average, a product is worth what was listed before this receipt
        await pricing.price_paid(db, po, product_id, last_cost, update_cost_price, current_user)

    complete = all(Decimal(str(i.qty_received or 0)) >= Decimal(str(i.qty_ordered)) for i in items)
    po.status = POStatus.received if complete else POStatus.partial
    po.received_at = datetime.now(UTC)

    total_cost = sum((qty * (cost or 0) for _, qty, cost, _ in plan), Decimal("0")).quantize(Decimal("0.01"))
    tax_total = sum((t.tax for t in line_taxes), Decimal("0"))
    if vat_cfg.registered:
        # What the supplier is owed: each line's value without VAT plus its VAT.
        total_cost = sum((t.gross for t in line_taxes), Decimal("0"))
        po.prices_include_vat = inclusive
    po.tax_amount = Decimal(str(po.tax_amount or 0)) + tax_total if status_before == "partial" else tax_total

    # What is paid now, and where it comes from (ADR-014 D4): the receipt says, else (a draft's first
    # receipt) what the order planned. The money leaves the safe or wallet; neither may go below zero.
    planned = Decimal(str(po.amount_paid or 0)) if status_before == "draft" else Decimal("0")
    amount_paid = total_cost if data.pay_all else Decimal(str(data.amount_paid)) if data.amount_paid is not None else planned
    safe_id, wallet_id = (data.safe_id, data.wallet_id) if (data.safe_id or data.wallet_id) else (po.safe_id, po.wallet_id)
    if amount_paid > total_cost and all(cost is not None for _, _, cost, _ in plan):  # else the rest is his, until the price is known
        raise HTTPException(400, f"المبلغ المدفوع ({amount_paid} ج.م) أكبر من قيمة هذا الاستلام ({total_cost} ج.م)")
    no_supplier.someone_is_owed(po.supplier_id, total_cost, amount_paid)
    if amount_paid > 0:
        from app.activities.general.modules.finance.services import payments

        payments.check_source(safe_id, wallet_id, "حدد الخزنة أو المحفظة التي دُفع منها المبلغ المدفوع عند الاستلام")
        await accounts.must_run(db, current_user, data.safe_id, data.wallet_id)  # the order's own was chosen by who wrote it
        await payments.money_out(db, amount_paid, safe_id=safe_id, wallet_id=wallet_id, ref_type="purchase",
                                 ref_id=po.id, note=f"دفعة مشتريات {po.po_number} — {receipt.receipt_number}",
                                 user_id=current_user.id)
    else:
        safe_id = wallet_id = None
    receipt.total, receipt.tax_amount, receipt.amount_paid, receipt.held = total_cost, tax_total, amount_paid, held
    receipt.safe_id, receipt.wallet_id = safe_id, wallet_id
    receipt.prices_include_vat = inclusive if vat_cfg.registered else None
    # The order keeps what was paid with all its receipts, and the last source.
    po.amount_paid = amount_paid if status_before == "draft" else Decimal(str(po.amount_paid or 0)) + amount_paid
    if amount_paid > 0:
        po.safe_id, po.wallet_id = safe_id, wallet_id

    if po.supplier_id:
        await db.execute(text(OWED), {"sid": po.supplier_id})
        # The receipt's value as a debit (we owe them), the payment as a credit.
        await db.execute(text("""
            INSERT INTO supplier_transactions (id, supplier_id, amount, type, reference_doc, notes, purchase_id, created_by)
            VALUES (gen_random_uuid(), :sid, :amt, 'debit', :ref, :notes, :po, :uid)
        """), {"sid": po.supplier_id, "amt": total_cost, "ref": po.po_number, "po": po.id, "uid": current_user.id,
               "notes": f"فاتورة مشتريات — استلام {receipt.receipt_number}"})
        if amount_paid > 0:
            await db.execute(text("""
                INSERT INTO supplier_transactions
                    (id, supplier_id, amount, type, reference_doc, notes, purchase_id, created_by, method, safe_id, wallet_id)
                VALUES (gen_random_uuid(), :sid, :amt, 'credit', :ref, :notes, :po, :uid, :method, :safe, :wallet)
            """), {"sid": po.supplier_id, "amt": amount_paid, "ref": po.po_number, "po": po.id, "uid": current_user.id,
                   "notes": f"دفعة عند الاستلام {receipt.receipt_number}",
                   "method": "wallet" if wallet_id else "cash", "safe": safe_id, "wallet": wallet_id})
        await db.execute(text(
            "UPDATE suppliers SET balance = balance + :remaining WHERE id = :sid"
        ), {"remaining": total_cost - amount_paid, "sid": po.supplier_id})
        if left_before is not None:
            await no_supplier.owe(db, po, left_before, current_user)

    # Archive the receipt as a purchase invoice.
    from app.platform.archive.models import ArchivedDocument, DocType
    supplier_name = (await db.execute(text("SELECT name FROM suppliers WHERE id=:id"), {"id": po.supplier_id})).scalar() if po.supplier_id else None
    db.add(ArchivedDocument(
        doc_number=receipt.receipt_number,
        doc_type=DocType.purchase_invoice,
        amount=total_cost,
        ref_id=po.id,
        created_by=current_user.id,
        metadata_={  # JSON: numbers as JSON numbers, computed in Decimal
            "supplier": supplier_name or "",
            "po_number": po.po_number,
            "receipt_id": str(receipt.id),
            "warehouse_id": str(po.warehouse_id),
            "items_count": len(plan),
            "received_by": getattr(po, "received_by_name", "") or "",
            "amount_paid": float(amount_paid),
            "remaining": float(total_cost - amount_paid),
        }
    ))
    await db.flush()
    new_costs = [{"product": r["name"], **what} for r in (await db.execute(costs, received)).mappings()
                 if (what := changed(costs_before[r["id"]], r))]
    await audit_log(db, "purchase", "receive", current_user.id, current_user.full_name, po.id,
                    {"receipt": receipt.receipt_number, "lines": len(plan), "total": str(total_cost), "amount_paid": str(amount_paid),
                     "status": _status(po), **({"costs": new_costs} if new_costs else {})},
                    f"استلام {receipt.receipt_number} لأمر الشراء {po.po_number}", branch_id=po.warehouse_id)

    # The ledger posts the receipt (and what was paid with it) in this transaction (ADR-014 D3): one
    # entry per receipt, the order's first under event `receive`, the next ones `receive-2`, `receive-3`…
    await notify("purchase.received", db, user_id=current_user.id, purchase={
        "id": po.id, "tenant_id": po.tenant_id, "po_number": po.po_number, "supplier_id": po.supplier_id,
        "warehouse_id": po.warehouse_id, "total": total_cost, "tax_amount": tax_total, "amount_paid": amount_paid,
        "safe_id": safe_id, "wallet_id": wallet_id, "held": held,
        "receipt_id": receipt.id, "receipt_number": receipt.receipt_number, "receipt_seq": seq})
    answer = {"detail": "Received", "po_number": po.po_number, "receipt_number": receipt.receipt_number,
              "receipt_id": str(receipt.id), "status": _status(po), "total": total_cost}
    await idempotency.remember(db, "purchase.receive", key, answer)
    await db.commit()
    return answer


async def choose_supplier(db: AsyncSession, po_id: uuid.UUID, supplier_id: uuid.UUID, user: User) -> dict[str, Any]:
    """Puts a supplier on an order received without one: what it left unpaid goes on their account. Audited."""
    po = (await db.execute(select(PurchaseOrder).where(PurchaseOrder.id == po_id).with_for_update())).scalar_one_or_none()
    if not po:
        raise NotFoundError(ORDER_NOT_FOUND)
    await must_change(db, user, po.warehouse_id, missing=ORDER_NOT_FOUND, what=THIS_ORDER)
    if _status(po) not in ("partial", "received"):
        raise BusinessError("المورد بيتحط هنا على أمر اتستلم. المسودة بتتعدل من زرار التعديل.")
    await _check_refs(db, supplier_id=supplier_id)
    left = await no_supplier.choose(db, po, supplier_id)
    name = await no_supplier.owe(db, po, left, user)
    await db.commit()
    return {"supplier_id": supplier_id, "supplier_name": name, "added": left}


async def auto_update_purchase_price(db: AsyncSession) -> bool:
    """The purchases setting `auto_update_purchase_price` (on by default): a receipt sets the
    product's listed cost (`cost_price`) to the purchase price."""
    from app.framework.loader import registry

    try:
        value = (await registry.get_settings(db, "purchases"))["values"].get("auto_update_purchase_price", True)
    except KeyError:
        return True
    return str(value).strip().lower() not in ("false", "0", "no", "off")


async def record_supplier_transaction(db: AsyncSession, supplier_id: uuid.UUID, amount: Decimal, tx_type: str, user, *,
                                     reference_doc: str | None = None, notes: str | None = None,
                                     method: str | None = None, safe_id: uuid.UUID | None = None,
                                     wallet_id: uuid.UUID | None = None, opening: bool = False) -> dict[str, Any]:
    """A movement on a supplier's account. A debit is an amount we owe (an invoice entered by hand,
    an opening balance) and moves no money. A credit is a payment to the supplier: it must say which
    safe or wallet paid it, and the money leaves that safe or wallet (ADR-014 D4). `opening`: the debit
    is what we owed the supplier before using Mizan (the Excel import), so the ledger takes it
    against opening balance equity, not as an expense. Callers commit."""
    from app.activities.general.modules.finance.services import payments

    if tx_type not in ("debit", "credit"):
        raise HTTPException(400, "نوع الحركة يجب أن يكون debit أو credit")
    amount = Decimal(str(amount))
    if amount <= 0:
        raise HTTPException(400, "المبلغ يجب أن يكون أكبر من 0")
    supplier = (await db.execute(text("SELECT id, name FROM suppliers WHERE id = :id FOR UPDATE"), {"id": supplier_id})).first()
    if not supplier:
        raise NotFoundError(SUPPLIER_NOT_FOUND)
    if tx_type == "credit":
        await payments.chosen(db, user, safe_id, wallet_id, "حدد الخزنة أو المحفظة التي دُفع منها المبلغ للمورد")
        method = payments.method_of(safe_id, wallet_id, method)
    else:
        method, safe_id, wallet_id = None, None, None
    row = (await db.execute(text("""
        INSERT INTO supplier_transactions (id, supplier_id, amount, type, reference_doc, notes, method, safe_id, wallet_id, created_by)
        VALUES (gen_random_uuid(), :sid, :amount, :type, :ref, :notes, :method, :safe, :wallet, :uid)
        RETURNING *
    """), {"sid": supplier_id, "amount": amount, "type": tx_type, "ref": reference_doc, "notes": notes,
           "method": method, "safe": safe_id, "wallet": wallet_id, "uid": user.id})).mappings().one()
    if tx_type == "credit":
        await payments.money_out(db, amount, safe_id=safe_id, wallet_id=wallet_id, ref_type="supplier_payment",
                                 ref_id=row["id"], note=f"دفعة للمورد {supplier.name}" + (f" — {notes}" if notes else ""),
                                 user_id=user.id)
    delta = amount if tx_type == "debit" else -amount
    balance = await db.scalar(text("UPDATE suppliers SET balance = balance + :delta WHERE id = :id RETURNING balance"),
                              {"delta": delta, "id": supplier_id})
    await audit_log(db, "supplier", "payment" if tx_type == "credit" else "opening" if opening else "charge", user.id, user.full_name,
                    supplier_id, {"supplier": supplier.name, "amount": str(amount), "method": method,
                                  **changed({"balance": balance - delta}, {"balance": balance})}, notes)
    # A payment or a manual charge on the supplier's account (ADR-014 D3): the ledger posts it here.
    await notify("supplier.payment" if tx_type == "credit" else "supplier.charge", db,
                 transaction={**dict(row), "opening": opening and tx_type == "debit"}, user_id=user.id)
    return dict(row)


async def supplier_statement(db: AsyncSession, supplier_id: uuid.UUID, page: int, page_size: int,
                             newest_first: bool = False, *, branches: Branches) -> dict[str, Any]:
    """One page of a supplier's account, oldest first by default: each movement with what we owe
    after it (a debit raises it, a credit lowers it), summed over the whole account in one query. The
    account is the company's, so every line counts; one of an order outside `branches` says so
    (`other_branch`) and doesn't name the order."""
    sup = (await db.execute(text("SELECT * FROM suppliers WHERE id = :id"), {"id": supplier_id})).mappings().first()
    if not sup:
        raise NotFoundError(SUPPLIER_NOT_FOUND)
    total = await db.scalar(text("SELECT COUNT(*) FROM supplier_transactions WHERE tenant_id = :tid AND supplier_id = :id"),
                            {"tid": bound_tenant_id(), "id": supplier_id}) or 0
    order = "DESC" if newest_first else "ASC"
    params = {"tid": bound_tenant_id(), "id": supplier_id, "lim": page_size, "off": (page - 1) * page_size}
    theirs = branches.sql("po.warehouse_id", params)
    # A line from before `purchase_id` names its order by number only.
    elsewhere = f"""EXISTS (SELECT 1 FROM purchase_orders po WHERE po.tenant_id = :tid
                            AND (po.id = l.purchase_id OR (l.purchase_id IS NULL AND po.po_number = l.reference_doc))
                            AND NOT (true{theirs}))""" if theirs else "false"
    rows = (await db.execute(text(f"""
        WITH lines AS (
            SELECT st.*, CASE WHEN st.type = 'debit' THEN st.amount ELSE -st.amount END AS signed
            FROM supplier_transactions st WHERE st.tenant_id = :tid AND st.supplier_id = :id
        )
        SELECT l.id, l.created_at, l.type, l.amount, l.signed, l.reference_doc, l.notes, l.method,
               l.safe_id, l.wallet_id, l.purchase_id, sf.name AS safe_name, pw.name AS wallet_name,
               SUM(l.signed) OVER (ORDER BY l.created_at, l.id) AS balance, {elsewhere} AS other_branch
        FROM lines l
        LEFT JOIN safes sf ON sf.id = l.safe_id
        LEFT JOIN payment_wallets pw ON pw.id = l.wallet_id
        ORDER BY l.created_at {order}, l.id {order} LIMIT :lim OFFSET :off
    """), params)).mappings().all()
    unnamed = {"reference_doc": None, "notes": None, "purchase_id": None}
    rows = [{**r, **(unnamed if r["other_branch"] else {})} for r in rows]
    items = [{"id": str(r["id"]), "date": r["created_at"].isoformat() if r["created_at"] else None,
              "created_at": r["created_at"], "type": r["type"], "amount": r["amount"],
              "debit": r["amount"] if r["type"] == "debit" else Decimal("0"),
              "credit": r["amount"] if r["type"] != "debit" else Decimal("0"),
              "balance": r["balance"], "reference_doc": r["reference_doc"], "notes": r["notes"],
              "method": r["method"], "safe_id": r["safe_id"], "wallet_id": r["wallet_id"],
              "safe_name": r["safe_name"], "wallet_name": r["wallet_name"], "purchase_id": r["purchase_id"],
              "other_branch": r["other_branch"]}
             for r in rows]
    return {"supplier": dict(sup), "items": items, "total": total, "page": page, "page_size": page_size,
            "pages": max(1, (total + page_size - 1) // page_size)}


async def get_price_history(db: AsyncSession, product_id: uuid.UUID, branches: Branches) -> list[dict[str, Any]]:
    """The last 50 costs the product was bought at in these branches, newest first."""
    if not await db.scalar(select(Product.id).where(Product.id == product_id)):
        raise NotFoundError(PRODUCT_NOT_FOUND)
    params = {"tid": bound_tenant_id(), "pid": product_id}
    rows = await db.execute(text(f"""
        SELECT pph.*, s.name as supplier_name, po.po_number
        FROM purchase_price_history pph
        LEFT JOIN suppliers s ON s.id = pph.supplier_id
        LEFT JOIN purchase_orders po ON po.id = pph.po_id
        WHERE pph.tenant_id = :tid AND pph.product_id = :pid{branches.sql("po.warehouse_id", params)}
        ORDER BY pph.created_at DESC LIMIT 50
    """), params)
    return [dict(r._mapping) for r in rows.fetchall()]


async def upload_invoice_image(
    db: AsyncSession,
    po_id: uuid.UUID,
    file_content: bytes,
    filename: str,
    content_type: str,
) -> str:

    ALLOWED_UPLOAD_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp", "application/pdf"}
    MAX_UPLOAD_SIZE = 10 * 1024 * 1024

    if content_type not in ALLOWED_UPLOAD_TYPES:
        raise HTTPException(400, "نوع الملف غير مدعوم. الأنواع المسموحة: JPEG, PNG, GIF, WebP, PDF")
    if len(file_content) > MAX_UPLOAD_SIZE:
        raise HTTPException(400, "حجم الملف يتجاوز 10 ميجابايت")
    if not await db.scalar(text("SELECT 1 FROM purchase_orders WHERE id=:id"), {"id": po_id}):
        raise NotFoundError(ORDER_NOT_FOUND)
    from app.framework import files

    url = await files.store(db, file_content, kind="po_invoice", owner_id=str(po_id),
                            filename=filename or "invoice.jpg", content_type=content_type)
    await db.execute(text("UPDATE purchase_orders SET invoice_image_url=:url WHERE id=:id"), {"url": url, "id": po_id})
    await db.commit()
    return url


async def delete_invoice_image(db: AsyncSession, po_id: uuid.UUID, user: User) -> None:
    """Take the supplier's invoice off an order, file and all. The order and what it posted stay. Audited."""
    po = (await db.execute(select(PurchaseOrder).where(PurchaseOrder.id == po_id).with_for_update())).scalar_one_or_none()
    if not po:
        raise NotFoundError(ORDER_NOT_FOUND)
    await must_change(db, user, po.warehouse_id, missing=ORDER_NOT_FOUND, what=THIS_ORDER)
    cleared = await db.execute(text("UPDATE purchase_orders SET invoice_image_url = NULL WHERE id = :id AND invoice_image_url IS NOT NULL"),
                               {"id": po_id})
    if not cleared.rowcount:
        return  # someone deleted it a moment ago
    from app.framework import files

    await files.remove(db, kind="po_invoice", owner_id=str(po_id))
    await audit_log(db, "purchase", "delete_invoice", user.id, user.full_name, po_id, {"po_number": po.po_number},
                    f"مسح صورة فاتورة المورد من أمر الشراء {po.po_number}", branch_id=po.warehouse_id)
    await db.commit()


async def quick_add_product(
    db: AsyncSession,
    data: Any,
    current_user: User,
) -> dict[str, Any]:
    """Create a new product inline during purchase entry."""
    # If subcategory_id is provided, use it
    if data.subcategory_id:
        sub = await db.scalar(select(Subcategory).where(Subcategory.id == data.subcategory_id))
        if not sub:
            raise NotFoundError("التصنيف الفرعي غير موجود")
    else:
        # Try to find a default subcategory named "عام" or "متنوع"
        sub = await db.scalar(
            select(Subcategory).where(
                or_(
                    Subcategory.name.ilike("عام"),
                    Subcategory.name.ilike("متنوع"),
                    Subcategory.name.ilike("general"),
                    Subcategory.name.ilike("miscellaneous")
                )
            ).limit(1)
        )
        # If no default found, use first subcategory
        if not sub:
            sub = await db.scalar(select(Subcategory).limit(1))
            if not sub:
                raise BusinessError("لا توجد تصنيفات — أضف تصنيف أولاً")

    p = Product(
        name=data.name,
        unit=data.unit or "عدد",
        cost_price=data.cost_price,
        retail_price=data.retail_price,
        wholesale_price=data.wholesale_price,
        company=data.company or "",
        subcategory_id=sub.id,
        category_id=sub.category_id,
    )
    db.add(p)
    await db.commit()
    await db.refresh(p)
    return {
        "id": str(p.id),
        "name": p.name,
        "unit": p.unit,
        "cost_price": p.cost_price,
        "retail_price": p.retail_price,
        "wholesale_price": p.wholesale_price,
        "barcode": p.barcode,
    }


# ── Supplier Prices ────────────────────────────────────────────────────────

async def get_product_supplier_prices(db: AsyncSession, product_id: uuid.UUID) -> dict[str, Any]:
    """Get all supplier prices for a product with comparison."""
    prod = await db.scalar(select(Product).where(Product.id == product_id))
    if not prod:
        raise NotFoundError(PRODUCT_NOT_FOUND)

    rows = await db.execute(
        text(
            """
            SELECT sp.id, sp.supplier_id, sp.product_id, sp.price, sp.currency, sp.min_qty,
                   sp.last_purchase_date, sp.notes, sp.is_active, sp.created_at, sp.updated_at,
                   s.name AS supplier_name
            FROM supplier_prices sp
            JOIN suppliers s ON s.id = sp.supplier_id
            WHERE sp.tenant_id = :tid AND sp.product_id = :pid AND sp.is_active = true
            ORDER BY sp.price ASC
            """
        ),
        {"tid": bound_tenant_id(), "pid": product_id},
    )

    suppliers = [dict(r._mapping) for r in rows.fetchall()]
    return {
        "product_id": product_id,
        "product_name": prod.name,
        "suppliers": suppliers,
    }


async def create_supplier_price(
    db: AsyncSession,
    data: Any,
    current_user: User,
) -> SupplierPriceOut:
    """Create or update supplier price."""
    await _check_refs(db, supplier_id=data.supplier_id, product_ids=[data.product_id])
    stmt = pg_insert(SupplierPrice).values(**data.model_dump())
    stmt = stmt.on_conflict_do_update(
        constraint="uq_supplier_product",
        set_={
            "price": data.price,
            "currency": data.currency,
            "min_qty": data.min_qty,
            "notes": data.notes,
            "is_active": True,
        }
    )
    await db.execute(stmt)
    await db.commit()
    existing = await db.scalar(
        select(SupplierPrice).where(
            SupplierPrice.supplier_id == data.supplier_id,
            SupplierPrice.product_id == data.product_id
        )
    )
    return existing


async def update_supplier_price(
    db: AsyncSession,
    price_id: uuid.UUID,
    data: Any,
) -> SupplierPriceOut:
    """Update supplier price."""
    sp = await db.scalar(select(SupplierPrice).where(SupplierPrice.id == price_id))
    if not sp:
        raise NotFoundError(SUPPLIER_PRICE_NOT_FOUND)

    for k, v in data.model_dump(exclude_none=True).items():
        setattr(sp, k, v)

    await db.commit()
    await db.refresh(sp)
    return sp


async def delete_supplier_price(
    db: AsyncSession,
    price_id: uuid.UUID,
) -> None:
    """Soft-delete supplier price."""
    sp = await db.scalar(select(SupplierPrice).where(SupplierPrice.id == price_id))
    if not sp:
        raise NotFoundError(SUPPLIER_PRICE_NOT_FOUND)

    sp.is_active = False
    await db.commit()


# ── Purchase returns (ADR-014 D3, step 3) ───────────────────────────────────

async def _po_quantities(db: AsyncSession, po_id: uuid.UUID) -> dict[uuid.UUID, dict[str, Decimal]]:
    """Per product of a purchase order: what was received (in all its receipts), its average cost on
    that order, and what has already gone back to the supplier. `priced`, `priced_returned`: of those, the pieces with a price
    (`waiting` for one: the rest that is still here), which is all that `unit_cost`, `net` and `tax` are about."""
    received = (await db.execute(text("""
        SELECT product_id, SUM(qty_received) AS qty, SUM(qty_received * unit_cost) AS value,
               SUM(COALESCE(net_amount, qty_received * unit_cost)) AS net, SUM(tax_amount) AS tax,
               MAX(tax_code) AS tax_code, MAX(tax_rate) AS tax_rate
        FROM purchase_order_items WHERE tenant_id = :tid AND po_id = :po GROUP BY product_id HAVING SUM(qty_received) > 0
    """), {"tid": bound_tenant_id(), "po": po_id})).all()
    returned = {r.product_id: Decimal(str(r.qty)) for r in (await db.execute(text("""
        SELECT i.product_id, SUM(i.qty) AS qty FROM purchase_return_items i
        JOIN purchase_returns r ON r.id = i.return_id
        WHERE i.tenant_id = :tid AND r.po_id = :po GROUP BY i.product_id
    """), {"tid": bound_tenant_id(), "po": po_id})).all()}
    not_priced = {r.product_id: r for r in (await db.execute(text("""
        SELECT i.product_id, COALESCE(SUM(i.qty - i.sent_back) FILTER (WHERE i.unit_cost IS NULL), 0) AS waiting, SUM(i.sent_back) AS sent_back
          FROM purchase_receipt_items i JOIN purchase_receipts r ON r.id = i.receipt_id
         WHERE i.tenant_id = :tid AND r.po_id = :po GROUP BY i.product_id HAVING bool_or(i.unit_cost IS NULL) OR SUM(i.sent_back) > 0
    """), {"tid": bound_tenant_id(), "po": po_id})).all()}
    out = {}
    for r in received:
        waits = not_priced.get(r.product_id)
        waiting, sent_back = (waits.waiting, waits.sent_back) if waits else (Decimal("0"), Decimal("0"))
        whole, back = Decimal(str(r.qty or 0)), returned.get(r.product_id, Decimal("0"))
        qty = whole - waiting - sent_back
        vat = r.tax_code is not None  # received with VAT data (ADR-014 D6): costs are without VAT
        # What the receipts brought in without VAT (several receipts may each have had their own
        # cost); lines received before net_amount was kept fall back to quantity × cost.
        value = Decimal(str(r.net or 0))
        cost = (value / qty).quantize(Decimal("0.01")) if qty > 0 else Decimal("0")
        out[r.product_id] = {"received": whole, "returned": back, "priced": qty, "priced_returned": back - sent_back, "waiting": waiting, "unit_cost": cost,
                             "vat": vat, "net": value, "tax": Decimal(str(r.tax or 0)), "tax_code": r.tax_code,
                             "tax_rate": Decimal(str(r.tax_rate or 0))}
    return out


async def list_purchase_returns(db: AsyncSession, po_id: uuid.UUID) -> dict[str, Any]:
    """The returns of a purchase order, and per product how much can still be returned."""
    if not await db.scalar(text("SELECT 1 FROM purchase_orders WHERE id = :id"), {"id": po_id}):
        raise NotFoundError(ORDER_NOT_FOUND)
    rets = (await db.execute(text(
        "SELECT * FROM purchase_returns WHERE tenant_id = :tid AND po_id = :po ORDER BY created_at DESC"),
        {"tid": bound_tenant_id(), "po": po_id})).mappings().all()
    items = (await db.execute(text("""
        SELECT i.*, p.name AS product_name FROM purchase_return_items i JOIN products p ON p.id = i.product_id
        WHERE i.tenant_id = :tid AND i.return_id = ANY(:ids)
    """), {"tid": bound_tenant_id(), "ids": [r["id"] for r in rets]})).mappings().all()
    names = {r["id"]: r for r in (await db.execute(text(
        "SELECT p.id, p.name, p.name_en FROM products p WHERE p.id IN "
        "(SELECT product_id FROM purchase_order_items WHERE tenant_id = :tid AND po_id = :po)"), {"tid": bound_tenant_id(), "po": po_id})).mappings().all()}
    quantities = await _po_quantities(db, po_id)
    return {
        "returns": [{**dict(r), "items": [dict(i) for i in items if i["return_id"] == r["id"]]} for r in rets],
        "returnable": [{"product_id": pid, "product_name": names[pid]["name"] if pid in names else None,
                        "product_name_en": names[pid]["name_en"] if pid in names else None, "unit_cost": q["unit_cost"],
                        "unit_tax": (q["tax"] / q["priced"]).quantize(Decimal("0.01")) if q["priced"] > 0 else Decimal("0"), "waiting": q["waiting"],
                        "received": q["received"], "returned": q["returned"],
                        "returnable": max(Decimal("0"), q["received"] - q["returned"])}
                       for pid, q in quantities.items()],
    }


async def create_purchase_return(db: AsyncSession, po_id: uuid.UUID, data: Any, current_user: User,
                                 key: str | None = None) -> dict[str, Any]:
    """Send goods of a received (or partly received) purchase order back to the supplier: at most what
    its receipts brought in and wasn't returned yet. Each line leaves the warehouse at
    the cost it came in at (movement return_out) and cannot exceed what was received and not yet
    returned. What the goods were worth lowers the supplier's balance, except the part the supplier
    pays back now into a safe or wallet (`refund_amount`). Callers commit through this function."""
    from app.activities.general.modules.finance.services import payments
    from app.activities.general.modules.inventory.services.small_unit import units_of
    from app.activities.general.modules.inventory.services.stock import apply_movement
    from app.activities.general.modules.purchases.models.purchase_return import PurchaseReturn, PurchaseReturnItem

    sent = {"po_id": po_id, **data.model_dump(exclude={"client_id"})} if key else {}
    if (first := await idempotency.claim(db, "purchase.return", key, sent, current_user.id)) is not None:
        return first
    po = (await db.execute(select(PurchaseOrder).where(PurchaseOrder.id == po_id).with_for_update())).scalar_one_or_none()
    if not po:
        raise NotFoundError(ORDER_NOT_FOUND)
    if _status(po) not in ("received", "partial"):
        raise BusinessError("لا يمكن إرجاع بضاعة من أمر شراء لم يُستلم بعد")

    wanted: dict[uuid.UUID, Decimal] = {}
    for item in data.items:
        wanted[item.product_id] = wanted.get(item.product_id, Decimal("0")) + Decimal(str(item.qty))
    quantities = await _po_quantities(db, po_id)
    from app.platform.settings.vat import portion

    lines = []  # (product, qty, unit cost without VAT, value without VAT, tax, tax code, tax rate)
    not_priced = []  # (line that waits for its price, pieces of it)
    for product_id, qty in sorted(wanted.items(), key=lambda kv: str(kv[0])):
        q = quantities.get(product_id)
        if q is None:
            raise HTTPException(400, "الصنف ليس ضمن أمر الشراء هذا")
        left = q["received"] - q["returned"]
        if qty > left:
            raise HTTPException(400, f"الكمية المرتجعة ({qty}) أكبر من المتاح للإرجاع ({left}) من هذا الصنف")
        if q["waiting"]:
            taken = await pricing.take_back(db, [ln for ln in await pricing.of_order(db, po_id, lock=True) if ln.product_id == product_id], qty)
            not_priced += taken
            qty -= sum((pieces for _, pieces in taken), Decimal("0"))
            if not qty:
                continue
        if q["vat"]:
            # The order's own value and VAT, in proportion (ADR-014 D6): never the product's code today.
            value = portion(q["net"], q["priced_returned"], qty, q["priced"])
            tax = portion(q["tax"], q["priced_returned"], qty, q["priced"])
            lines.append((product_id, qty, (value / qty).quantize(Decimal("0.0001")), value, tax, q["tax_code"], q["tax_rate"]))
        else:
            lines.append((product_id, qty, q["unit_cost"], (qty * q["unit_cost"]).quantize(Decimal("0.01")), Decimal("0"),
                          None, Decimal("0")))
    tax_total = sum((ln[4] for ln in lines), Decimal("0"))
    total = sum((ln[3] for ln in lines), Decimal("0")) + tax_total

    refund = Decimal(str(data.refund_amount or 0))
    if refund > total:
        raise HTTPException(400, f"المبلغ المستردّ ({refund} ج.م) أكبر من قيمة المرتجع ({total} ج.م)")
    if not po.supplier_id and refund != total:
        raise HTTPException(400, "أمر شراء بلا مورد: يجب أن يُسترد كامل قيمة المرتجع نقداً في خزنة أو محفظة")
    if refund > 0:
        await payments.chosen(db, current_user, data.safe_id, data.wallet_id, "حدد الخزنة أو المحفظة التي استُلم فيها المبلغ المستردّ")
    else:
        data.safe_id = data.wallet_id = None

    # Products first, then balances: the same lock order as a receipt (see inventory stock._movement_cost).
    here = await lock_many(db, po.warehouse_id, list(wanted))
    units = await units_of(db, wanted)
    for product_id, qty in wanted.items():
        if here[product_id].balance < units[product_id].stock(qty):
            raise HTTPException(400, f"رصيد «{here[product_id].name}» في المخزن ({here[product_id].balance}) أقل من الكمية المرتجعة ({qty})")

    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"purchase_returns:{po.tenant_id}"})
    last = await db.scalar(text(
        "SELECT COALESCE(MAX(CAST(substring(return_number FROM 5) AS integer)), 0) FROM purchase_returns "
        "WHERE tenant_id = :t AND return_number ~ '^PRT-[0-9]+$'"), {"t": po.tenant_id})
    ret = PurchaseReturn(return_number=f"PRT-{int(last) + 1:06d}", po_id=po.id, supplier_id=po.supplier_id,
                         warehouse_id=po.warehouse_id, total=total, tax_amount=tax_total, refund_amount=refund,
                         safe_id=data.safe_id,
                         held=sum(((n * ln.held_cost).quantize(Decimal("0.01")) for ln, n in not_priced if not ln.first), Decimal("0")),
                         first_cost=sum(((n * ln.held_cost).quantize(Decimal("0.01")) for ln, n in not_priced if ln.first), Decimal("0")),
                         wallet_id=data.wallet_id, notes=data.notes, created_by=current_user.id)
    db.add(ret)
    await db.flush()
    for ln, pieces in not_priced:
        db.add(PurchaseReturnItem(return_id=ret.id, product_id=ln.product_id, qty=pieces, unit_cost=None, net_amount=0))
        await apply_movement(db, product_id=ln.product_id, warehouse_id=po.warehouse_id, movement_type=MovementType.return_out,
                             qty=units[ln.product_id].stock(pieces), unit_cost=ln.held_cost,
                             value=(pieces * ln.held_cost).quantize(Decimal("0.01")),
                             created_by=current_user.id, ref_id=ret.id, ref_type="purchase_return", purchase_id=po.id,
                             note=f"مرتجع مشتريات {ret.return_number} — {po.po_number}")
    for product_id, qty, cost, value, tax, code, rate in lines:
        db.add(PurchaseReturnItem(return_id=ret.id, product_id=product_id, qty=qty, unit_cost=cost.quantize(Decimal("0.01")),
                                  tax_code=code, tax_rate=rate, tax_amount=tax, net_amount=value))
        await apply_movement(db, product_id=product_id, warehouse_id=po.warehouse_id,
                             movement_type=MovementType.return_out, qty=units[product_id].stock(qty), unit_cost=cost, value=value,
                             created_by=current_user.id, ref_id=ret.id, ref_type="purchase_return",
                             purchase_id=po.id, note=f"مرتجع مشتريات {ret.return_number} — {po.po_number}")
    if refund > 0:
        await payments.money_in(db, refund, safe_id=data.safe_id, wallet_id=data.wallet_id, ref_type="purchase_return",
                                ref_id=ret.id, note=f"استرداد من مورد — مرتجع {ret.return_number}", user_id=current_user.id)
    owed_less = total - refund
    if po.supplier_id and owed_less > 0:
        await db.execute(text(OWED), {"sid": po.supplier_id})
        await db.execute(text("""
            INSERT INTO supplier_transactions (id, supplier_id, amount, type, reference_doc, notes, purchase_id, created_by)
            VALUES (gen_random_uuid(), :sid, :amt, 'credit', :ref, 'مرتجع مشتريات', :po, :uid)
        """), {"sid": po.supplier_id, "amt": owed_less, "ref": ret.return_number, "po": po.id, "uid": current_user.id})
        await db.execute(text("UPDATE suppliers SET balance = balance - :amt WHERE id = :sid"),
                         {"amt": owed_less, "sid": po.supplier_id})
    await notify("purchase.returned", db, user_id=current_user.id, purchase_return={
        "id": ret.id, "tenant_id": ret.tenant_id, "return_number": ret.return_number, "supplier_id": ret.supplier_id,
        "warehouse_id": ret.warehouse_id, "total": total, "tax_amount": tax_total, "refund_amount": refund,
        "safe_id": ret.safe_id, "held": ret.held, "first_cost": ret.first_cost,
        "wallet_id": ret.wallet_id})
    answer = {"id": str(ret.id), "return_number": ret.return_number, "total": total, "tax_amount": tax_total,
              "refund_amount": refund,
              "supplier_balance_change": -owed_less if po.supplier_id else Decimal("0")}
    await idempotency.remember(db, "purchase.return", key, answer)
    await db.commit()
    return answer
