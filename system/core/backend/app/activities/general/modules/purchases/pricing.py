"""Goods that arrive before anyone knows their price. They come in at what the product costs that day, and the supplier is owed nothing for
them yet: the receipt keeps what they came in at (`held`), which the books have in an account of its own. Typed later, their price is a receipt
too, dated that day and with no goods in it (`prices_only`): the supplier is owed it, `held` goes back, and the difference is the cost of what is
left of them and of what was sold (stock.price_known). What goes back to the supplier before that leaves at what it came in at.
"""
import uuid
from decimal import Decimal
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.services.stock import cost_today, lock_held, price_known, type_costs
from app.activities.general.modules.purchases.models.purchase import PurchaseOrder, PurchaseOrderItem
from app.activities.general.modules.purchases.models.purchase_receipt import PurchaseReceipt, PurchaseReceiptItem
from app.core.exceptions import NotFoundError
from app.framework import idempotency
from app.framework.events import notify
from app.platform.audit.service import log as audit_log
from app.platform.auth.models.user import User
from app.platform.permissions.branches import Branches
from app.platform.tenancy.context import bound_tenant_id

CENT = Decimal("0.01")
ZERO = Decimal("0")


def needs_a_price(name: str, supplier_id) -> str:
    return f"اكتب سعر «{name}»، أو 0 لو ببلاش (هدية من المورد)" + ("" if supplier_id else ". من غير مورد لازم السعر يتكتب دلوقتي")


async def came_in_at(db: AsyncSession, product_id, qty: Decimal) -> tuple[Decimal | None, Decimal]:
    """(what a piece comes in at while its price isn't known, what all of them are worth). None: the product has no cost yet."""
    cost = await cost_today(db, product_id)
    return cost, (qty * (cost or ZERO)).quantize(CENT)


async def waiting(db: AsyncSession, branches: Branches) -> dict[str, Any]:
    """The receipts with goods whose price isn't typed yet, the oldest first, and what those goods are counted at until then."""
    params: dict[str, Any] = {"tid": bound_tenant_id()}
    rows = (await db.execute(text(f"""
        SELECT r.id AS receipt_id, r.po_id AS purchase_id, r.receipt_number, r.created_at, po.po_number, s.name AS supplier_name, w.name AS warehouse_name,
               COUNT(*) AS products, COALESCE(SUM(ROUND((i.qty - i.sent_back) * COALESCE(m.unit_cost, 0), 2)), 0) AS worth
          FROM purchase_receipt_items i JOIN purchase_receipts r ON r.id = i.receipt_id JOIN purchase_orders po ON po.id = r.po_id
          LEFT JOIN suppliers s ON s.id = r.supplier_id LEFT JOIN warehouses w ON w.id = r.warehouse_id
          LEFT JOIN stock_movements m ON m.tenant_id = :tid AND m.purchase_id = r.po_id AND m.product_id = i.product_id
                                     AND m.movement_type::text = 'purchase' AND m.created_at = r.created_at
         WHERE i.tenant_id = :tid AND i.unit_cost IS NULL AND i.qty > i.sent_back{branches.sql("r.warehouse_id", params)}
         GROUP BY r.id, po.po_number, s.name, w.name ORDER BY r.created_at, r.id"""), params)).mappings().all()
    return {"receipts": len(rows), "worth": sum((r["worth"] for r in rows), ZERO), "items": [dict(r) for r in rows]}


async def of_order(db: AsyncSession, po_id: uuid.UUID, lock: bool = False) -> list:
    """An order's lines that still wait for a price, a row for each receipt: the pieces that are still here, and what a piece came in at,
    by the movement of that receipt (a product is on an order once)."""
    return (await db.execute(text(f"""
        SELECT i.id, i.product_id, i.po_item_id, r.id AS receipt_id, r.receipt_number, r.created_at AS received_at, i.qty - i.sent_back AS qty,
               COALESCE(m.unit_cost, 0) AS held_cost, m.cost_found_at IS NOT NULL AS first, p.name AS product_name, p.name_en AS product_name_en, p.unit
          FROM purchase_receipt_items i JOIN purchase_receipts r ON r.id = i.receipt_id JOIN products p ON p.id = i.product_id
          LEFT JOIN stock_movements m ON m.tenant_id = :tid AND m.purchase_id = r.po_id AND m.product_id = i.product_id
                                     AND m.movement_type::text = 'purchase' AND m.created_at = r.created_at
         WHERE i.tenant_id = :tid AND i.unit_cost IS NULL AND i.qty > i.sent_back AND r.po_id = :po ORDER BY r.seq, p.name, i.id{" FOR UPDATE OF i" if lock else ""}"""),
        {"tid": bound_tenant_id(), "po": po_id})).all()


async def take_back(db: AsyncSession, lines: list, qty: Decimal) -> list[tuple[Any, Decimal]]:
    """Of `qty` pieces that go back to the supplier, those with no price yet go first: he is owed nothing for them. [(line, pieces)]"""
    out = []
    for line in lines:
        if (pieces := min(qty, line.qty)) > 0:
            await db.execute(text("UPDATE purchase_receipt_items SET sent_back = sent_back + :q WHERE tenant_id = :tid AND id = :id"),
                             {"q": pieces, "tid": bound_tenant_id(), "id": line.id})
            out.append((line, pieces))
            qty -= pieces
    return out


async def set_prices(db: AsyncSession, po_id: uuid.UUID, data: Any, user: User, key: str | None = None) -> dict[str, Any]:
    """The prices of goods an order brought without one; lines left out still wait. Callers commit through this function."""
    from app.activities.general.modules.purchases.service import ORDER_NOT_FOUND, auto_update_purchase_price
    from app.platform.archive.models import ArchivedDocument, DocType
    from app.platform.archive.numbering import next_number
    from app.platform.settings import vat

    sent = {"po_id": po_id, **data.model_dump(exclude={"client_id"})} if key else {}
    if (first := await idempotency.claim(db, "purchase.prices", key, sent, user.id)) is not None:
        return first
    po = (await db.execute(select(PurchaseOrder).where(PurchaseOrder.id == po_id).with_for_update())).scalar_one_or_none()
    if not po:
        raise NotFoundError(ORDER_NOT_FOUND)
    lines, typed = {line.id: line for line in await of_order(db, po_id, lock=True)}, {i.item_id: i.unit_cost for i in data.items}
    if len(typed) != len(data.items) or set(typed) - set(lines):
        raise HTTPException(409, "سعر الأصناف دي اتكتب قبل كده، أو البضاعة رجعت للمورد. حدّث الصفحة.")

    cfg = await vat.vat_settings(db)
    inclusive = next((v for v in (data.prices_include_vat, po.prices_include_vat) if v is not None), cfg.prices_include_vat)
    codes = await vat.product_tax_codes(db, [lines[i].product_id for i in typed]) if cfg.registered else {}
    update_cost_price = await auto_update_purchase_price(db)
    seq = int(await db.scalar(text("SELECT MAX(seq) FROM purchase_receipts WHERE tenant_id = :tid AND po_id = :po"), {"tid": bound_tenant_id(), "po": po_id})) + 1
    receipt = PurchaseReceipt(receipt_number=await next_number(db, "GRN"), po_id=po.id, seq=seq, warehouse_id=po.warehouse_id, supplier_id=po.supplier_id,
                              prices_include_vat=inclusive if cfg.registered else None, prices_only=True, created_by=user.id)
    db.add(receipt)
    await db.flush()
    await lock_held(db, {lines[i].product_id for i in typed})  # in every branch, before the first is priced: a sale of two of them waits here
    total = tax_total = held = first_cost = sold = ZERO
    for line_id, cost in typed.items():
        line = lines[line_id]
        tax = vat.line_tax(line.qty * cost, codes.get(line.product_id), cfg.registered, inclusive)
        known = await price_known(db, purchase_id=po.id, product_id=line.product_id, received_at=line.received_at, qty=line.qty, value=tax.net,
                                  change_id=receipt.id, user_id=user.id)
        total, tax_total, sold = total + tax.gross, tax_total + tax.tax, sold + known.sold
        held, first_cost = (held, first_cost + known.held) if known.first else (held + known.held, first_cost)
        db.add(PurchaseReceiptItem(receipt_id=receipt.id, po_item_id=line.po_item_id, product_id=line.product_id, qty=line.qty, unit_cost=cost,
                                   tax_code=tax.tax_code, tax_rate=tax.tax_rate, tax_amount=tax.tax, net_amount=tax.net))
        await db.execute(text("UPDATE purchase_receipt_items SET unit_cost = :c WHERE tenant_id = :tid AND id = :id"),
                         {"c": cost, "tid": bound_tenant_id(), "id": line_id})
        item = await db.get(PurchaseOrderItem, line.po_item_id)
        item.unit_cost = cost if item.unit_cost is None else item.unit_cost
        item.tax_code, item.tax_rate = tax.tax_code, tax.tax_rate
        item.tax_amount, item.net_amount = Decimal(str(item.tax_amount or 0)) + tax.tax, Decimal(str(item.net_amount or 0)) + tax.net
        await price_paid(db, po, line.product_id, (tax.net / line.qty).quantize(CENT), update_cost_price, user)
    receipt.total, receipt.tax_amount, receipt.held, receipt.first_cost, receipt.sold_cost_change = total, tax_total, -held, first_cost, sold
    if cfg.registered:
        po.prices_include_vat = inclusive
    po.tax_amount = Decimal(str(po.tax_amount or 0)) + tax_total

    if total > 0:
        supplier = await db.scalar(text("UPDATE suppliers SET balance = balance + :amt WHERE id = :sid RETURNING name"), {"amt": total, "sid": po.supplier_id})
        await db.execute(text("""
            INSERT INTO supplier_transactions (id, supplier_id, amount, type, reference_doc, notes, purchase_id, created_by)
            VALUES (gen_random_uuid(), :sid, :amt, 'debit', :ref, :notes, :po, :uid)
        """), {"sid": po.supplier_id, "amt": total, "ref": po.po_number, "po": po.id, "uid": user.id,
               "notes": f"سعر بضاعة اتستلمت قبل ما يتعرف {receipt.receipt_number}"})
        db.add(ArchivedDocument(doc_number=receipt.receipt_number, doc_type=DocType.purchase_invoice, amount=total, ref_id=po.id, created_by=user.id,
                                metadata_={"supplier": supplier or "", "po_number": po.po_number, "receipt_id": str(receipt.id),
                                           "warehouse_id": str(po.warehouse_id), "items_count": len(typed), "received_by": "", "amount_paid": 0.0,
                                           "remaining": float(total)}))
    await db.flush()
    await notify("purchase.received", db, user_id=user.id, purchase={
        "id": po.id, "tenant_id": po.tenant_id, "po_number": po.po_number, "supplier_id": po.supplier_id, "warehouse_id": po.warehouse_id,
        "total": total, "tax_amount": tax_total, "amount_paid": ZERO, "held": -held, "first_cost": first_cost, "sold_cost_change": sold,
        "receipt_id": receipt.id, "receipt_number": receipt.receipt_number, "receipt_seq": seq, "prices_only": True})
    await audit_log(db, "purchase", "prices", user.id, user.full_name, po.id,
                    {"po_number": po.po_number, "receipt": receipt.receipt_number, "lines": len(typed), "total": str(total)},
                    f"سعر بضاعة {receipt.receipt_number} لأمر الشراء {po.po_number}", branch_id=po.warehouse_id)
    answer = {"receipt_number": receipt.receipt_number, "receipt_id": str(receipt.id), "total": total, "waiting": len(lines) - len(typed)}
    await idempotency.remember(db, "purchase.prices", key, answer)
    await db.commit()
    return answer


async def price_paid(db: AsyncSession, po, product_id, last_cost: Decimal, update_cost_price: bool, user: User) -> None:
    """The product's listed cost becomes the last price it was bought at, without VAT (unless the workspace switched `auto_update_purchase_price`
    off); goods that came for nothing leave it. The price history records either."""
    old = await db.scalar(text("SELECT cost_price FROM products WHERE id = :id"), {"id": product_id})
    if update_cost_price and last_cost:
        await type_costs(db, {product_id: last_cost}, user.id)
    await db.execute(text("INSERT INTO purchase_price_history (product_id, po_id, supplier_id, old_cost, new_cost) VALUES (:pid, :po, :sid, :old, :new)"),
                     {"pid": product_id, "po": po.id, "sid": po.supplier_id, "old": old, "new": last_cost})
