import uuid
from dataclasses import replace
from datetime import UTC
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import BusinessError, Refusal
from app.framework import idempotency
from app.platform.tenancy.clock import local_date
from app.platform.tenancy.context import bound_tenant_id
from app.activities.general.modules.sales.models.sale import Sale, SaleItem, SaleStatus
from app.activities.general.modules.pos.models import DrawerTransaction, DrawerTxType, Shift
from app.activities.general.modules.inventory.models.stock import MovementType
from app.activities.general.modules.finance.services import accounts
from app.activities.general.modules.finance.services.access import sees_balances
from app.framework.events import always, notify
from app.framework.hooks import emit
from app.activities.general.modules.inventory.services import stock
from app.activities.general.modules.sales.services import checks

if TYPE_CHECKING:
    from app.activities.general.modules.sales.services.record import Recorded


async def _sale_event(db, event: str, sale, lines, **extra) -> list:
    """Webhooks for community modules subscribed to sales (ADR-007), recorded with the change."""
    from app.platform.community.events import publish

    status = getattr(sale.status, "value", sale.status)
    if event == "sale.confirmed" and status != "confirmed":
        return []
    # Modules of the workspace that follow sales (the ledger, ADR-014 D3), in this transaction.
    await notify(event, db, sale=sale, lines=lines, **extra)
    data = {"id": str(sale.id), "invoice_number": sale.invoice_number,
            "customer_id": str(sale.customer_id) if sale.customer_id else None,
            "branch_id": str(sale.warehouse_id) if sale.warehouse_id else None,
            "total": str(sale.total) if sale.total is not None else None,
            "net_total": str(sale.net_total) if sale.net_total is not None else None,
            "is_credit": bool(sale.is_credit),
            "lines": [{"product_id": str(i.product_id), "qty": str(i.qty), "unit_price": str(i.unit_price),
                       "discount": str(getattr(i, "discount", 0) or 0)} for i in lines]}
    if "returned" in extra:
        ret = extra.pop("returned")
        data["return"] = {"id": str(ret.id), "invoice_number": ret.invoice_number,
                          "total": str(ret.net_total if ret.net_total is not None else ret.total)}
    if "returned_total" in extra:
        data["return"] = {"total": str(extra.pop("returned_total"))}
    return await publish(db, event, data)


def _send(ids: list) -> None:
    from app.platform.community.events import deliver_soon

    deliver_soon(ids)


async def _invoice_number(db) -> str:
    """The workspace's next invoice number (PLAT-6: counted per workspace, under a row lock)."""
    from app.platform.archive.numbering import next_number

    return await next_number(db, "INV")


async def _quotation_number(db) -> str:
    from app.platform.archive.numbering import next_number

    return await next_number(db, "QUO")


async def _draft_number(db) -> str:
    """Drafts have numbers of their own: an invoice number is given only when one is confirmed
    (SAL-4: drafts used to take one, and another on confirming)."""
    from app.platform.archive.numbering import next_number

    return await next_number(db, "DRF")


async def _audit(db, actor, entity_type: str, action: str, entity_id, changes: dict | None, note: str, branch_id=None) -> None:
    """The audit row, in the document's own transaction (SAL-5: rows written after the
    service's commit were never committed)."""
    from app.platform.audit.service import log as audit_log

    await audit_log(db, entity_type, action, actor.id, getattr(actor, "full_name", None), entity_id, changes, note, branch_id=branch_id)


def _price_changes(other_prices: list[dict], discount) -> dict:
    """What a sale's audit row says of its prices: the lines not sold at their price
    (checks.check_prices), and everything taken off them."""
    return {**({"discount": str(discount)} if discount else {}), **({"other_prices": other_prices} if other_prices else {})}


def _discount(sale: Sale) -> Decimal:
    """What was taken off the invoice's prices: the lines' discounts and its own."""
    return sum((_d(i.discount) for i in sale.items), _d(sale.discount_amount))


async def _check_stock(db, items, warehouse_id, actor, sold_at=None, missing: dict | None = None) -> bool:
    """What the branch has counted is in stock there for all the lines that sell it (every product's balance is locked,
    stock.lock_balances; a service, a product not counted yet and goods sold before a count that missed them have no number to
    go below), unless the server allows selling below it (SAL-1: never a flag from the client). A shortage that is
    allowed is recorded in the audit log. Returns whether one was allowed: the stock path
    (inventory's apply_movement, which knows only the workspace setting) is then told so.
    With `missing` the sale waited on a till (short.py): a shortage is always allowed, and what was missing of each
    product is put there."""
    allowed = None
    wanted: dict[uuid.UUID, Decimal] = {}
    for item in items:
        wanted[item.product_id] = wanted.get(item.product_id, Decimal("0")) + _d(item.qty)
    balances = await stock.lock_balances(db, warehouse_id, set(wanted))
    for product_id, qty in sorted(wanted.items(), key=lambda w: str(w[0])):
        here = await stock.branch_state(db, product_id, warehouse_id)  # after the lock: a count may just have ended
        if here.kind == stock.SERVICE or not here.counted or stock.missed_by_count(here, sold_at) is not None:
            continue
        balance = balances[product_id]
        if balance >= qty:
            continue
        name = here.name
        if allowed is None:
            allowed = await checks.negative_stock_allowed(db, actor)
        if not allowed and missing is not None:
            missing[product_id] = qty - max(balance, Decimal("0"))
            continue
        if not allowed:
            raise BusinessError(f"المخزون غير كافي لـ {name} ({await stock.for_sale_words(db, product_id, warehouse_id, balance)})")
        await _audit(db, actor, "product", "inventory_discrepancy", product_id, {
            "product_name": name, "warehouse_id": str(warehouse_id), "balance_before": float(balance),
            "sold_qty": float(qty), "deficit": float(qty - balance),
        }, f"بيع بأكثر من الرصيد المتاح لـ {name}", warehouse_id)
    return bool(allowed or missing)


_CENT = Decimal("0.01")


def _d(v) -> Decimal:
    return Decimal(str(v or 0))


def _qty(v) -> str:
    """A quantity as people write it: 567, not 567.000."""
    return f"{_d(v).normalize():f}"


async def _apply_vat(db, sale: Sale, items, amounts=None, inclusive: bool | None = None) -> None:
    """The VAT of each line and of the sale (ADR-014 D6), from the products' tax codes now and the
    workspace's settings (app/platform/settings/vat.py): each line gets its code, rate, tax and value
    without VAT, the sale its tax_amount, and net_total becomes what the customer pays. With prices
    including VAT (the default) or no VAT registration that is the same total as before; with prices
    excluding VAT the tax is added on top. Discounts come first (the invoice discount is shared over
    the lines). `inclusive`: the VAT is inside these prices, whatever the workspace's setting; a website order also
    gives its lines' own `amounts`."""
    from app.platform.settings import vat

    settings = await vat.vat_settings(db)
    codes = await vat.product_tax_codes(db, [i.product_id for i in items]) if settings.registered else {}
    if amounts is None:
        amounts = [_d(i.qty) * _d(i.unit_price) - _d(i.discount) for i in items]
    taxes = vat.document_taxes([(a, codes.get(i.product_id)) for a, i in zip(amounts, items, strict=True)],
                               _d(sale.discount_amount), settings, inclusive=inclusive)
    for item, t in zip(items, taxes, strict=True):
        item.tax_code, item.tax_rate, item.tax_amount, item.net_amount = t.tax_code, t.tax_rate, t.tax, t.net
    sale.tax_amount = sum((t.tax for t in taxes), Decimal("0"))
    if items:
        sale.net_total = sum((t.gross for t in taxes), Decimal("0"))


async def _add_delivery(db, sale: Sale, fee: Decimal) -> None:
    """What the customer pays to have it brought, beside the goods and with its VAT inside it."""
    from app.platform.settings import vat

    line = vat.line_tax(fee, "standard", (await vat.vat_settings(db)).registered, True)
    sale.delivery_fee, sale.delivery_tax = line.gross, line.tax
    sale.net_total += line.gross
    sale.tax_amount += line.tax


async def _add_payment(db, sale_id, method: str, amount: Decimal, wallet_id=None, safe_id=None, at=None, repays: accounts.Place | None = None) -> uuid.UUID:
    """One line of how a sale was paid (or, on a return document, refunded), now or `at`. `repays`: the payment a refund is of,
    when it came out of another place than that one went into. Returns its id."""
    payment_id = uuid.uuid4()
    await db.execute(text(
        "INSERT INTO sale_payments (id, sale_id, method, amount, wallet_id, safe_id, created_at, of_method, of_wallet_id, of_safe_id) "
        "VALUES (:id, :sid, :m, :amt, :wid, :safe, COALESCE(CAST(:at AS timestamptz), now()), :om, :ow, :os)"
    ), {"id": payment_id, "sid": sale_id, "m": method, "amt": amount, "wid": wallet_id, "safe": safe_id, "at": at,
        "om": repays.method if repays else None, "ow": repays.wallet_id if repays else None, "os": repays.safe_id if repays else None})
    return payment_id


async def _change_customer_balance(db, customer_id, delta: Decimal) -> None:
    """What the customer owes: + for a credit sale, - when it is returned or cancelled. Never
    clamped at zero (SAL-8): below zero we owe the customer, and the ledger's receivables say the
    same."""
    if not customer_id or not delta:
        return
    await db.execute(text("UPDATE customers SET balance = COALESCE(balance,0) + :amt WHERE id = :cid"),
                     {"amt": delta, "cid": customer_id})


async def _lock_account(db, customer_id=None, *, sale_id=None) -> None:
    """The customer's row (that of the sale's customer, if it is on credit), before the sale's and its
    stock's: a payment holds it while it settles his invoices (contacts/settlements.py), so any other
    order could leave the two waiting for each other."""
    if sale_id:
        customer_id = await db.scalar(select(Sale.customer_id).where(Sale.id == sale_id, Sale.is_credit))
    if customer_id:
        await db.execute(text("SELECT 1 FROM customers WHERE id = :id FOR NO KEY UPDATE"), {"id": customer_id})


async def _lock_money(db, wallets=(), safes=()) -> None:
    """The wallets and then the safes the money goes into or comes out of, in one order: stock.lock_balances says when."""
    if ids := {w for w in wallets if w}:
        await db.execute(text("SELECT 1 FROM payment_wallets WHERE tenant_id = :t AND id = ANY(:ids) ORDER BY id FOR NO KEY UPDATE"),
                         {"t": bound_tenant_id(), "ids": list(ids)})
    if ids := {s for s in safes if s}:
        await db.execute(text("SELECT 1 FROM safes WHERE tenant_id = :t AND id = ANY(:ids) ORDER BY id FOR NO KEY UPDATE"),
                         {"t": bound_tenant_id(), "ids": list(ids)})


async def _check_credit_limit(db, customer_id, amount: Decimal, *, work_done: bool = False) -> Decimal | None:
    """Refuse what takes the customer past his credit limit; once the work is done, say by how much instead."""
    # The lock _lock_account took, no stronger: another document of his being saved holds his row too.
    c = (await db.execute(text("SELECT credit_limit, balance FROM customers WHERE id=:id FOR NO KEY UPDATE"),
                          {"id": customer_id})).one_or_none()
    if c and c.credit_limit is not None:
        if _d(c.balance) + amount > _d(c.credit_limit):
            if work_done:
                return _d(c.balance) + amount - _d(c.credit_limit)
            remaining = _d(c.credit_limit) - _d(c.balance)
            raise BusinessError(f"تجاوز حد الائتمان (الحد: {c.credit_limit:.2f}, المتبقي: {remaining:.2f})")


# A gap below this between what is due and what was received is rounding (small change). A till accepts
# it offline by the same rule, so a change here is one there too (pos/lib.ts, ROUNDING_BELOW).
ROUNDING_BELOW = Decimal("1")


async def _accept_gap(db, sale: Sale, items, payments=None, paid_amount=None, inclusive: bool | None = None) -> None:
    """A sale that isn't on credit and was paid less than its total: a few piastres become a rounding
    discount, outside the cashier's own limit, and the sale costs what was received; more is refused.
    No amount, or 0, means the exact total."""
    if sale.is_credit or sale.delivery_fee or any(p.method == "credit" for p in payments or []):
        return
    received = sum((_d(p.amount) for p in payments), Decimal("0")) if payments else _d(paid_amount or 0)
    received = received.quantize(_CENT)
    due = _d(sale.net_total)
    gap = due - received
    if received <= 0 or gap <= 0:
        return
    if gap >= ROUNDING_BELOW:
        raise BusinessError(f"المدفوع ({received}) أقل من إجمالي الفاتورة ({due}): سجّل الباقي آجل على عميل، أو اعمل الفرق خصم")
    # With prices excluding VAT the discount comes off before the VAT: its part of the gap, then what
    # rounding the tax leaves, on the largest line.
    goods = sum((_d(i.qty) * _d(i.unit_price) - _d(i.discount) for i in items), Decimal("0")) - _d(sale.discount_amount)
    sale.rounding_amount = (gap * min(goods / due, Decimal("1"))).quantize(_CENT)
    sale.discount_amount = _d(sale.discount_amount) + sale.rounding_amount
    await _apply_vat(db, sale, items, inclusive=inclusive)
    left = received - _d(sale.net_total)
    if left:
        max(items, key=lambda i: _d(i.net_amount)).net_amount += left
        sale.net_total = received


async def _record_payments(db, sale: Sale, user_id, payments=None, paid_amount=None, work_done: bool = False, safe_id=None) -> None:
    """The money side of a sale being confirmed (POS sale or a draft): its sale_payments lines, the
    cash in the shift's drawer, wallet balances and the customer's balance for the part on credit. `safe_id`: the bank account of
    a sale paid whole by a transfer or a cheque. A sale a till sends later may name none (record.py)."""
    net_total = _d(sale.net_total)
    shift_id = sale.shift_id
    # On credit and paid in full can't both be so. Only the cashier knows which one is: taken as cash,
    # the drawer may wait for money that never came; taken as credit, a customer who paid may owe.
    paid_now = sum((_d(p.amount) for p in payments if p.method != "credit"), Decimal("0")) if payments else _d(paid_amount or 0)
    if sale.is_credit and paid_now and paid_now >= net_total:
        raise BusinessError("الفاتورة آجل والمبلغ المدفوع يغطيها كلها: اختر الدفع نقدًا، أو اكتب المقدّم فقط")
    if payments:
        pmt_sum = sum((_d(p.amount) for p in payments), Decimal("0"))
        if pmt_sum != net_total:
            raise BusinessError(f"مجموع المدفوعات ({pmt_sum}) لا يساوي إجمالي الفاتورة ({net_total})")
        sale.is_credit = any(p.method == "credit" for p in payments)
        sale.payment_method = payments[0].method
        lines = [(p.method, _d(p.amount), p.wallet_id, getattr(p, "safe_id", None)) for p in payments]
    else:
        wallet_id = sale.wallet_id
        if sale.is_credit:
            # A credit sale may take a first payment in cash; the rest goes on the customer's account.
            down = paid_now
            lines = ([("cash", down, None, None)] if down > 0 else []) + (
                [("credit", net_total - down, None, None)] if net_total - down > 0 else [])
        elif wallet_id:
            lines = [("wallet", net_total, wallet_id, None)]
        else:
            lines = [(sale.payment_method or "cash", net_total, None, safe_id)]
    paid = Decimal("0")
    for method, amount, wallet_id, safe_id in lines:
        if method == "wallet" and not wallet_id:
            raise BusinessError("يجب اختيار المحفظة")
        if method == "credit" and not sale.customer_id:
            raise BusinessError("البيع الآجل يتطلب اختيار عميل")
        await _add_payment(db, sale.id, method, amount, wallet_id, safe_id, at=sale.sold_offline_at)
        if safe_id:
            from app.activities.general.modules.finance.services import payments as money

            paid += amount
            await money.money_in(db, amount, safe_id=safe_id, wallet_id=None, ref_type="sale", ref_id=sale.id,
                                 note=f"بيع - {sale.invoice_number}", user_id=user_id, at=sale.sold_offline_at)
        elif method == "cash":
            paid += amount
            if shift_id:
                db.add(DrawerTransaction(
                    shift_id=shift_id, type=DrawerTxType.sale, amount=amount, ref_id=sale.id, created_by=user_id,
                    note=f"قسط نقدي - {sale.invoice_number}" if len(lines) > 1 else None,
                    **({"created_at": sale.sold_offline_at} if sale.sold_offline_at else {}),
                ))
        elif method == "wallet":
            paid += amount
            from app.activities.general.modules.finance.services.wallets import record_wallet_tx
            await record_wallet_tx(db, wallet_id, amount, "sale", sale.id,
                                   f"{'قسط محفظة' if len(lines) > 1 else 'بيع'} - {sale.invoice_number}", user_id, at=sale.sold_offline_at)
        elif method == "credit":
            sale.over_credit_limit = await _check_credit_limit(db, sale.customer_id, amount, work_done=work_done)
            await _change_customer_balance(db, sale.customer_id, amount)
        else:  # a transfer or a cheque a till took offline with no account to name, and held: paid before the bill (services/held.py)
            paid += amount
    sale.paid_amount = paid


async def create_quotation(db: AsyncSession, data, cashier_id: uuid.UUID, actor=None) -> Sale:
    """Create a quotation (عرض سعر) — no stock deduction, status=quotation. No money moves, so it
    belongs to no shift; its prices follow the same rules as a sale's."""
    actor = await checks.load_actor(db, cashier_id, actor)
    await checks.check_references(db, warehouse_id=data.warehouse_id, customer_id=data.customer_id)
    other_prices = await checks.check_prices(db, data.items, data.sale_mode, data.discount_amount, actor)
    gross_total, net_total, _ = checks.totals(data.items, data.discount_amount)

    sale = Sale(
        invoice_number=await _quotation_number(db),
        customer_id=data.customer_id,
        warehouse_id=data.warehouse_id,
        cashier_id=cashier_id,
        shift_id=None,
        sale_mode=data.sale_mode,
        discount_amount=data.discount_amount,
        total=Decimal(str(gross_total)),
        net_total=Decimal(str(net_total)),
        notes=data.notes,
        status=SaleStatus.quotation,
        created_by=cashier_id,
    )
    db.add(sale)
    await db.flush()
    lines = [SaleItem(sale_id=sale.id, product_id=item.product_id, qty=item.qty,
                      unit_price=item.unit_price, unit_cost=item.unit_cost, discount=item.discount) for item in data.items]
    db.add_all(lines)
    await _apply_vat(db, sale, lines)
    # Auto-archive within same transaction
    from app.platform.archive.models import ArchivedDocument, DocType
    db.add(ArchivedDocument(doc_number=sale.invoice_number, doc_type=DocType.quotation,
                            ref_id=sale.id, created_by=cashier_id,
                            metadata_={"items_count": len(data.items), "mode": data.sale_mode}))
    await _audit(db, actor, "quotation", "create", sale.id,
                 {"invoice_number": sale.invoice_number, "net_total": str(net_total),
                  **_price_changes(other_prices, gross_total - net_total)},
                 f"عرض سعر {sale.invoice_number}", sale.warehouse_id)
    await db.commit()
    result = await db.execute(select(Sale).options(selectinload(Sale.items)).where(Sale.id == sale.id))
    return result.scalar_one()


async def update_quotation(db: AsyncSession, sale_id: uuid.UUID, data, user_id: uuid.UUID | None = None,
                           actor=None) -> None:
    """Edit a quotation or a draft (nothing taken or paid yet). Only what the request contains
    changes: leaving out items, notes or the customer keeps them (it used to clear them). Lines
    sent without a price take the product's price now; totals and prices follow
    create_quotation(). Commits, with its audit row."""
    from app.core.exceptions import NotFoundError

    from app.platform.audit.service import changed

    row = (await db.execute(text("SELECT status, sale_mode, discount_amount, invoice_number, warehouse_id FROM sales "
                                 "WHERE id = :id FOR UPDATE"), {"id": sale_id})).first()
    if row is None:
        raise NotFoundError("المستند غير موجود")
    if row.status not in ("quotation", "draft"):
        raise BusinessError("لا يُعدَّل إلا عرض السعر أو المسودة — الفاتورة المؤكدة تُلغى أو تُرتجع")
    kind = "عرض السعر" if row.status == "quotation" else "المسودة"
    actor = await checks.load_actor(db, user_id or (actor.id if actor else None), actor)
    sent = data.model_fields_set
    kept = text("SELECT net_total, discount_amount, customer_id, notes FROM sales WHERE id = :id")
    before = (await db.execute(kept, {"id": sale_id})).mappings().one()
    other_prices: list[dict] = []
    if "customer_id" in sent:
        await checks.check_references(db, customer_id=data.customer_id)
    if "items" in sent or "discount_amount" in sent:
        if "items" in sent:
            if not data.items:
                raise BusinessError(f"{kind}: يلزم صنف واحد على الأقل")
            await checks.fill_listed_prices(db, data.items, row.sale_mode)
            other_prices = await checks.check_prices(
                db, data.items, row.sale_mode, data.discount_amount if "discount_amount" in sent else row.discount_amount, actor)
            await db.execute(text("DELETE FROM sale_items WHERE tenant_id = :tid AND sale_id = :id"),
                             {"tid": bound_tenant_id(), "id": sale_id})
            for item in data.items:
                db.add(SaleItem(sale_id=sale_id, product_id=item.product_id, qty=item.qty, unit_price=item.unit_price,
                                unit_cost=item.unit_cost, discount=item.discount))
            await db.flush()
        rows = (await db.execute(text("SELECT si.qty, si.unit_price, si.discount, p.name FROM sale_items si "
                                      "JOIN products p ON p.id = si.product_id WHERE si.tenant_id = :tid AND si.sale_id = :id"),
                                 {"tid": bound_tenant_id(), "id": sale_id})).all()
        gross = sum((Decimal(r.qty) * Decimal(r.unit_price) for r in rows), Decimal("0"))
        line_discounts = sum((Decimal(r.discount or 0) for r in rows), Decimal("0"))
        invoice_discount = data.discount_amount if "discount_amount" in sent else Decimal(row.discount_amount or 0)
        if "items" not in sent:
            from app.activities.general.modules.sales.services import discounts

            await discounts.check(db, [(r.name, Decimal(r.qty) * Decimal(r.unit_price), Decimal(r.discount or 0)) for r in rows],
                                  invoice_discount, actor)
        net = gross - line_discounts - invoice_discount
        if net < 0:
            raise BusinessError("الخصم أكبر من إجمالي الفاتورة")
        await db.execute(text("UPDATE sales SET total = :t, net_total = :n, discount_amount = :d WHERE id = :id"),
                         {"t": gross, "n": net, "d": invoice_discount, "id": sale_id})
        sale = (await db.execute(select(Sale).options(selectinload(Sale.items)).where(Sale.id == sale_id)
                                 .execution_options(populate_existing=True))).scalar_one()
        await _apply_vat(db, sale, sale.items)
        await db.flush()
    if "notes" in sent:
        await db.execute(text("UPDATE sales SET notes = :v WHERE id = :id"), {"v": data.notes, "id": sale_id})
    if "customer_id" in sent:
        await db.execute(text("UPDATE sales SET customer_id = :v WHERE id = :id"), {"v": data.customer_id, "id": sale_id})
    await _audit(db, actor, "quotation" if row.status == "quotation" else "sale",
                 "update" if row.status == "quotation" else "update_draft", sale_id,
                 {"fields": sorted(sent), **_price_changes(other_prices, None),
                  **changed(before, dict((await db.execute(kept, {"id": sale_id})).mappings().one()), private=("customer_id", "notes"))},
                 f"تعديل {kind} {row.invoice_number}", row.warehouse_id)
    await db.commit()


async def delete_draft_or_quotation(db: AsyncSession, sale_id: uuid.UUID, user_id: uuid.UUID, actor=None) -> None:
    """Delete a draft or a quotation (nothing was taken or paid); confirmed documents are
    cancelled or returned, never deleted. Commits, with its audit row."""
    from app.core.exceptions import NotFoundError

    sale = (await db.execute(select(Sale).where(Sale.id == sale_id).with_for_update())).scalar_one_or_none()
    if not sale:
        raise NotFoundError("الفاتورة غير موجودة")
    if sale.status not in (SaleStatus.draft, SaleStatus.quotation):
        raise BusinessError("لا يُحذف إلا المسودات وعروض الأسعار — الفاتورة المؤكدة تُلغى أو تُرتجع")
    actor = await checks.load_actor(db, user_id, actor)
    await _audit(db, actor, "quotation" if sale.status == SaleStatus.quotation else "sale", "delete", sale_id,
                 {"invoice_number": sale.invoice_number, "status": str(sale.status), "net_total": str(sale.net_total)},
                 f"حذف {sale.invoice_number}", sale.warehouse_id)
    await db.execute(text("DELETE FROM archived_documents WHERE tenant_id = :tid AND ref_id=:id"
                          " AND doc_type IN ('sale_invoice','quotation')"), {"tid": sale.tenant_id, "id": sale_id})
    await db.delete(sale)
    await db.commit()


async def _sold_now(db: AsyncSession, sale: Sale) -> None:
    """A quotation or a draft is sold the moment it is confirmed: every report, the VAT return and the plan's
    invoices go by that day, and the day it was written stays in `drafted_at`. Before its stock leaves, as in
    create_sale."""
    now = await db.scalar(select(func.now()))
    sale.drafted_at, sale.created_at = sale.created_at, now


async def confirm_quotation(db: AsyncSession, sale_id: uuid.UUID, user_id: uuid.UUID,
                            destination: str = "drawer", safe_id: uuid.UUID | None = None, actor=None,
                            wallet_id: uuid.UUID | None = None) -> Sale:
    """Convert a quotation to a confirmed sale — deducts stock and records where the money went:
    the user's own open shift in the quotation's branch, a safe (through the finance safes
    service), a payment wallet, or the customer's account."""
    if destination == "credit":
        await _lock_account(db, await db.scalar(select(Sale.customer_id).where(Sale.id == sale_id)))
    result = await db.execute(select(Sale).options(selectinload(Sale.items)).where(Sale.id == sale_id).with_for_update())
    sale = result.scalar_one_or_none()
    if not sale:
        from app.core.exceptions import NotFoundError
        raise NotFoundError("عرض السعر غير موجود")
    if sale.status != SaleStatus.quotation:
        raise BusinessError("لا يُؤكَّد بهذه الطريقة إلا عرض السعر")
    actor = await checks.load_actor(db, user_id, actor)
    quotation_number = sale.invoice_number
    await _sold_now(db, sale)
    if destination == "wallet":
        if not wallet_id:
            raise BusinessError("يجب اختيار المحفظة")
        await checks.check_references(db, wallet_ids=[wallet_id], chosen_by=actor)

    sorted_items = sorted(sale.items, key=lambda i: str(i.product_id))
    await checks.check_document_priced(db, sorted_items, sale.sale_mode, actor)
    allow_neg = await _check_stock(db, sorted_items, sale.warehouse_id, actor)
    new_inv = await _invoice_number(db)
    await _lock_money(db, [wallet_id], [safe_id])

    await emit("pos.before_confirm", db, sale=sale, lines=sorted_items)
    for item in sorted_items:
        await _take_stock(db, item, sale.warehouse_id, sale.id, user_id, allow_negative=allow_neg)
    await emit("pos.after_confirm", db, sale=sale, lines=sorted_items)

    sale.status = SaleStatus.confirmed
    sale.invoice_number = new_inv
    await _apply_vat(db, sale, sale.items)  # the invoice's VAT is the codes' at the time it is issued
    from app.platform.archive.models import ArchivedDocument, DocType
    doc = ArchivedDocument(
        doc_type=DocType.sale_invoice,
        doc_number=sale.invoice_number,
        amount=sale.net_total,
        ref_id=sale.id,
        created_by=user_id,
    )
    db.add(doc)

    # ── Cash destination: drawer (user's open shift) or safe ─────────────
    net_total = _d(sale.net_total)

    async def in_their_shift() -> None:
        """On credit or to a wallet, it is in the user's shift like any sale, if they have one open: who
        confirms in the office may not. A safe's is in none: its money is kept as cash, and never was in a drawer."""
        sale.shift_id = await checks.sale_shift(db, user_id, sale.warehouse_id, None, cash=False, require_setting=False)

    if destination == "credit":
        sale.is_credit = True
        sale.payment_method = "credit"
    if net_total and sale.is_credit:
        if not sale.customer_id:
            raise BusinessError("البيع الآجل يتطلب اختيار عميل")
        await _check_credit_limit(db, sale.customer_id, net_total)
        await _add_payment(db, sale.id, "credit", net_total)
        await _change_customer_balance(db, sale.customer_id, net_total)
        await in_their_shift()
        sale.paid_amount = Decimal("0")
    elif net_total:
        if destination == "safe":
            if not safe_id:
                raise BusinessError("يجب اختيار خزنة لإيداع المقبوضات")
            await accounts.must_reach(db, actor, safe_id)
            active = (await db.execute(text("SELECT is_active FROM safes WHERE id=:id"), {"id": safe_id})).scalar()
            if not active:
                raise BusinessError("الخزنة غير موجودة")
            from app.activities.general.modules.finance.services import safes as safe_service
            from app.platform.auth.models.user import User

            user = await db.get(User, user_id)
            await safe_service.deposit(db, safe_id, net_total, user, shift_id=sale.shift_id,
                                       warehouse_id=sale.warehouse_id,
                                       notes=f"تأكيد عرض سعر {sale.invoice_number}")
            await _add_payment(db, sale.id, "cash", net_total, safe_id=safe_id)
        elif destination == "wallet":
            from app.activities.general.modules.finance.services.wallets import record_wallet_tx

            await record_wallet_tx(db, wallet_id, net_total, "sale", sale.id,
                                   f"تأكيد عرض سعر - {sale.invoice_number}", user_id)
            await _add_payment(db, sale.id, "wallet", net_total, wallet_id=wallet_id)
            sale.payment_method = "wallet"
            sale.wallet_id = wallet_id
            await in_their_shift()
        else:
            # drawer → user's own open shift in this warehouse (SAL-3)
            shift_id = await checks.sale_shift(db, user_id, sale.warehouse_id, None, cash=True)
            db.add(DrawerTransaction(
                shift_id=shift_id, type=DrawerTxType.sale,
                amount=net_total, ref_id=sale.id, created_by=user_id,
                note=f"تأكيد عرض سعر {sale.invoice_number}",
            ))
            await _add_payment(db, sale.id, "cash", net_total)
            sale.shift_id = shift_id
        sale.paid_amount = net_total

    await _audit(db, actor, "quotation", "confirm", sale.id,
                 {"quotation": quotation_number, "invoice_number": sale.invoice_number, "destination": destination,
                  "net_total": str(sale.net_total), **_price_changes([], _discount(sale))},
                 f"تأكيد عرض السعر {quotation_number} — فاتورة {sale.invoice_number}", sale.warehouse_id)
    _hooks = await _sale_event(db, "sale.confirmed", sale, sorted_items)
    await db.commit()
    _send(_hooks)
    await db.refresh(sale)
    return sale


async def create_draft_sale(db: AsyncSession, data, cashier_id: uuid.UUID, actor=None) -> Sale:
    """Create a draft sale — no stock deduction, status=draft, no archive. It takes a draft number
    (DRF-…); the invoice number comes when it is confirmed. Its money goes, when confirmed, into
    the confirming user's own open shift."""
    actor = await checks.load_actor(db, cashier_id, actor)
    await checks.check_references(db, warehouse_id=data.warehouse_id, customer_id=data.customer_id,
                                  wallet_ids=[data.wallet_id], chosen_by=actor)
    if data.shift_id:
        await checks.sale_shift(db, cashier_id, data.warehouse_id, data.shift_id, cash=False, require_setting=False)
    other_prices = await checks.check_prices(db, data.items, data.sale_mode, data.discount_amount, actor)
    gross_total, net_total, _ = checks.totals(data.items, data.discount_amount)

    sale = Sale(
        invoice_number=await _draft_number(db),
        customer_id=data.customer_id,
        warehouse_id=data.warehouse_id,
        cashier_id=cashier_id,
        shift_id=data.shift_id,
        sale_mode=data.sale_mode,
        discount_amount=data.discount_amount,
        total=Decimal(str(gross_total)),
        net_total=Decimal(str(net_total)),
        paid_amount=Decimal("0"),
        notes=data.notes,
        is_credit=data.is_credit,
        payment_method=data.payment_method,
        wallet_id=data.wallet_id,
        status=SaleStatus.draft,
        created_by=cashier_id,
    )
    db.add(sale)
    await db.flush()
    lines = [SaleItem(sale_id=sale.id, product_id=item.product_id, qty=item.qty, unit_price=item.unit_price,
                      unit_cost=item.unit_cost, discount=item.discount) for item in data.items]
    db.add_all(lines)
    await _apply_vat(db, sale, lines)
    await _audit(db, actor, "sale", "create_draft", sale.id,
                 {"draft_number": sale.invoice_number, "net_total": str(sale.net_total),
                  **_price_changes(other_prices, gross_total - net_total)}, f"مسودة {sale.invoice_number}", sale.warehouse_id)
    await db.commit()
    result = await db.execute(select(Sale).options(selectinload(Sale.items)).where(Sale.id == sale.id))
    return result.scalar_one()


async def confirm_draft_sale(db: AsyncSession, sale_id: uuid.UUID, user_id: uuid.UUID, actor=None) -> Sale:
    """Convert a draft sale to confirmed — assigns real invoice number, deducts stock. The money
    goes into the confirming user's own open shift in the draft's branch (SAL-3), not the shift
    the draft was saved in (it may be closed, or someone else's)."""
    from app.core.exceptions import NotFoundError
    from app.platform.archive.models import ArchivedDocument, DocType
    await _lock_account(db, sale_id=sale_id)
    result = await db.execute(select(Sale).options(selectinload(Sale.items)).where(Sale.id == sale_id).with_for_update())
    sale = result.scalar_one_or_none()
    if not sale:
        raise NotFoundError("المسودة غير موجودة")
    if sale.status != SaleStatus.draft:
        raise BusinessError("لا يُؤكَّد بهذه الطريقة إلا المسودة")
    actor = await checks.load_actor(db, user_id, actor)
    draft_number = sale.invoice_number
    await _sold_now(db, sale)
    sale.shift_id = await checks.sale_shift(
        db, user_id, sale.warehouse_id, None,
        cash=checks.cash_involved(is_credit=sale.is_credit, wallet_id=sale.wallet_id, payment_method=sale.payment_method))

    sorted_items = sorted(sale.items, key=lambda i: str(i.product_id))
    await checks.check_document_priced(db, sorted_items, sale.sale_mode, actor)
    allow_neg = await _check_stock(db, sorted_items, sale.warehouse_id, actor)
    new_inv = await _invoice_number(db)
    safe_id = None
    if sale.payment_method in accounts.INTO_BANK and not sale.is_credit and not sale.wallet_id:
        safe_id = await accounts.into(db, sale.payment_method, None, None, sale.warehouse_id)
        await accounts.check(db, sale.payment_method, safe_id)
    await _lock_money(db, [sale.wallet_id], [safe_id])

    await emit("pos.before_confirm", db, sale=sale, lines=sorted_items)
    for item in sorted_items:
        await _take_stock(db, item, sale.warehouse_id, sale.id, user_id, allow_negative=allow_neg)
    await emit("pos.after_confirm", db, sale=sale, lines=sorted_items)

    sale.status = SaleStatus.confirmed
    sale.invoice_number = new_inv
    await _apply_vat(db, sale, sale.items)  # the invoice's VAT is the codes' at the time it is issued
    # The money is taken now, as for a POS sale (it used to confirm with nothing recorded).
    await _record_payments(db, sale, user_id, safe_id=safe_id)
    db.add(ArchivedDocument(doc_number=new_inv, doc_type=DocType.sale_invoice,
                            amount=sale.net_total, ref_id=sale.id, created_by=user_id,
                            metadata_={"items_count": len(sale.items)}))
    await _audit(db, actor, "sale", "confirm_draft", sale.id,
                 {"draft_number": draft_number, "invoice_number": new_inv, "net_total": str(sale.net_total),
                  **_price_changes([], _discount(sale))},
                 f"تأكيد مسودة {draft_number} — فاتورة {new_inv}", sale.warehouse_id)
    _hooks = await _sale_event(db, "sale.confirmed", sale, sorted_items)
    await db.commit()
    _send(_hooks)
    await db.refresh(sale)
    return sale


def _return_lots(item, qty: Decimal, skip: Decimal = Decimal("0")) -> list[tuple[Decimal, dict]]:
    """Returned stock goes back into the batches the line was sold from (in order, after `skip`
    already returned); lines without batches return plain stock."""
    extra = item.extra or {}
    lots = extra.get("batches") or ([{"batch_number": extra["batch_number"], "expiry_date": extra.get("expiry_date"),
                                      "qty": float(item.qty)}] if extra.get("batch_number") else [])
    if not lots:
        return [(qty, {})]
    out, left = [], qty
    for lot in lots:
        room = Decimal(str(lot["qty"]))
        used = min(room, skip)
        skip -= used
        part = min(room - used, left)
        if part > 0:
            out.append((part, {"batch_number": lot["batch_number"], "expiry_date": lot.get("expiry_date")}))
            left -= part
    if left > 0:
        out.append((left, {"batch_number": lots[-1]["batch_number"], "expiry_date": lots[-1].get("expiry_date")}))
    return out


async def _take_stock(db: AsyncSession, item, warehouse_id, sale_id, user_id, allow_negative: bool = False, sold_at=None,
                      sold_on=None, waited: bool = False) -> list:
    """A sale line leaves stock through the one stock path (apply_movement), at the product's
    average cost. A service has no stock and costs nothing here. The batches it came from (if the workspace tracks batches) are kept on the
    line's extra values."""
    if await stock.is_service(db, item.product_id):
        item.unit_cost = Decimal("0")
        return []
    mv, lots = await stock.apply_movement(
        db, product_id=item.product_id, warehouse_id=warehouse_id, movement_type=MovementType.sale,
        qty=item.qty, unit_price=item.unit_price, created_by=user_id,
        ref_id=sale_id, ref_type="sale", sale_id=sale_id, allow_negative=allow_negative, happened_at=sold_at,
        sold_on=sold_on, waited=waited,
    )
    # The cost of the line is the product's average cost now, never what the client sent (D5).
    item.unit_cost = mv.unit_cost
    if lots and hasattr(item, "extra"):
        first = lots[0]
        item.extra = {**(item.extra or {}), "batch_number": first.get("batch_number"),
                      "expiry_date": first.get("expiry_date"),
                      **({"batches": [{"batch_number": x.get("batch_number"), "expiry_date": x.get("expiry_date"),
                                       "qty": float(x["qty"])} for x in lots]} if len(lots) > 1 else {})}
    return lots


@always
async def on_cost_found(db: AsyncSession, *, costs, **_) -> None:
    """A product that had no cost got its first: the lines it was sold and returned on at none take it, so
    those sales' profit is right. So do the website orders whose goods already left, for the invoice they
    become here (a line of an order not taken on has no cost yet, NULL)."""
    found = {"t": bound_tenant_id(), "ids": list(costs), "costs": list(costs.values())}
    for table in ("sale_items", "storefront_order_items"):
        await db.execute(text(f"""
            UPDATE {table} i SET unit_cost = v.cost FROM unnest(CAST(:ids AS uuid[]), CAST(:costs AS numeric[])) AS v(id, cost)
             WHERE i.tenant_id = :t AND i.product_id = v.id AND i.unit_cost = 0"""), found)


async def _sale_with_items(db, sale_id) -> Sale:
    return (await db.execute(select(Sale).options(selectinload(Sale.items)).where(Sale.id == sale_id))).scalar_one()


async def create_sale(db: AsyncSession, data, cashier_id: uuid.UUID, actor=None) -> Sale:
    """`till_sale`, for who needs only the sale."""
    return (await till_sale(db, data, cashier_id, actor)).sale


class RecordedOtherwise(Refusal):
    """What a till sent under the id of a sale that was recorded with other lines or another total (`first`): it isn't
    recorded, and the till is told which sale was."""

    def __init__(self, first: "Recorded"):
        number = first.sale.invoice_number
        super().__init__(409, f"البيعة دي اتسجّلت قبل كده برقم {number}، بأصناف أو إجمالي غير اللي اتبعت دلوقتي. اللي اتبعت دلوقتي ما اتسجّلش: "
                         "راجع الفاتورة، ولو فيه حاجة ناقصة منها سجّلها في فاتورة جديدة.",
                         f"This sale was recorded before as {number}, with other items or another total than what was sent now. What was sent now wasn’t "
                         "recorded: check the invoice, and put anything it lacks on a new one.")
        self.first = first


def _as_kept(items, discount) -> tuple:
    """A sale's lines, in no order, and its discount, as its rows keep them: to the gram and the piastre."""
    def cents(v) -> Decimal:
        return _d(v).quantize(_CENT, ROUND_HALF_UP)

    return sorted((str(i.product_id), _d(i.qty).quantize(Decimal("0.001"), ROUND_HALF_UP), cents(i.unit_price), cents(i.discount)) for i in items), cents(discount)


async def sent_before(db: AsyncSession, data, user) -> "Recorded | None":
    """The sale a till sent with this id, and how it was paid, whatever became of it since. Only for the cashier whose sale it is,
    or who may send it for him; and only when it says again what was recorded. Otherwise it is refused, as a till that
    is answered throws away what it sent."""
    from app.activities.general.modules.pos.stopped_till import stand_in
    from app.activities.general.modules.sales.services import record

    first = await record.of_request(db, data.local_id, None) if data.local_id else None
    if first is None:
        return None
    seller = data.sold_by or user.id
    if first.cashier_id != seller:
        raise Refusal(409, "رقم البيعة دي متسجّل على بيعة لموظف تاني، فما اتسجّلتش. خلّي المدير يراجعها.",
                      "This sale’s number is on another employee’s sale, so it wasn’t recorded. Ask the manager to look into it.")
    if seller != user.id:
        await stand_in(db, user, seller)
    done = record.Recorded(first, new=False, payments=await record.payments_of(db, first))
    # The rounding of cash is the server's own, kept within the discount.
    was = _as_kept(first.items, _d(first.discount_amount) - _d(first.rounding_amount))
    if first.warehouse_id != data.warehouse_id or was != _as_kept(data.items, data.discount_amount):
        raise RecordedOtherwise(done)
    return done


async def till_sale(db: AsyncSession, data, cashier_id: uuid.UUID, actor=None) -> "Recorded":
    """A confirmed sale (POS), recorded where every sale is (services/record.py). The server decides everything
    the client used to (SAL-1): prices, discounts and stock follow the workspace's settings and the user's
    permissions; the money goes into the user's own open shift in the sale's branch (SAL-3). A sale sent again
    with the same `local_id` (the POS's offline queue, a retry) is the sale recorded the first time (SAL-2), and
    the answer says so, with how that one was paid.
    `actor` is someone else only when a manager sends a stopped cashier's sale (pos/stopped_till.py)."""
    from app.activities.general.modules.pos.offline import saved_at
    from app.activities.general.modules.sales.services import record
    from app.platform.tenancy.context import current_tenant_id

    actor = await checks.load_actor(db, actor.id if actor is not None else cashier_id, actor)
    if not current_tenant_id.get() and actor.tenant_id:
        current_tenant_id.set(actor.tenant_id)
    done = await record.record_sale(
        db, user=actor, seller=cashier_id, branch=data.warehouse_id, customer=data.customer_id, lines=data.items, discount=data.discount_amount,
        payments=[record.Payment(p.method, p.amount, p.wallet_id, getattr(p, "safe_id", None)) for p in data.payments or []], sale_mode=data.sale_mode, notes=data.notes, request=data.local_id, shift=data.shift_id,
        till_time=data.created_at, kept_at=saved_at(data), sent_later=getattr(data, "saved_seconds_ago", None) is not None, extra=getattr(data, "extra", None),
        till=record.TillMoney(getattr(data, "payment_method", None) or "cash", getattr(data, "wallet_id", None),
                              getattr(data, "paid_amount", None), data.is_credit, getattr(data, "safe_id", None)))
    await db.commit()
    return replace(done, sale=await _sale_with_items(db, done.sale.id))


# ── Returns and cancellations (ADR-014 D4) ────────────────────────────────────────────────────
# A return is its own document: a Sale with status 'returned', number RET-…, `return_of` pointing to
# the sale, its own lines, totals and refund lines (sale_payments). The sale itself stays
# 'confirmed' and its returns_total grows. Cancelling keeps every payment row and reverses the money.


async def _payment_lines(db, sale: Sale) -> list[tuple[str, Decimal, uuid.UUID | None, uuid.UUID | None]]:
    """How a sale was paid: (method, amount, wallet_id, safe_id) from its sale_payments lines, or,
    for sales from before those were kept, what the sale's own fields say."""
    rows = (await db.execute(text(
        "SELECT method, wallet_id, safe_id, SUM(amount) AS amt FROM sale_payments "
        "WHERE tenant_id = :tid AND sale_id = :sid GROUP BY method, wallet_id, safe_id ORDER BY method"
    ), {"tid": bound_tenant_id(), "sid": sale.id})).all()
    lines = [(r.method, _d(r.amt), r.wallet_id, r.safe_id) for r in rows if _d(r.amt) > 0]
    if lines:
        return lines
    net = _d(sale.net_total)
    if not net:
        return []
    if sale.is_credit:
        return [("credit", net, None, None)]
    if sale.wallet_id:
        return [("wallet", net, sale.wallet_id, None)]
    return [(sale.payment_method or "cash", net, None, None)]


async def returned_by_line(db, sale: Sale) -> dict[uuid.UUID, Decimal]:
    """How much of each of the sale's lines came back so far. A return names the line it takes back; one from
    before that was kept names only the product, and counts on its lines in order."""
    rows = (await db.execute(text(
        "SELECT si.return_of_item_id AS line, si.product_id, SUM(si.qty) AS qty FROM sale_items si JOIN sales r ON r.id = si.sale_id "
        "WHERE si.tenant_id = :tid AND r.return_of = :sid AND r.status = 'returned' GROUP BY si.return_of_item_id, si.product_id"
    ), {"tid": bound_tenant_id(), "sid": sale.id})).all()
    named = {r.line: _d(r.qty) for r in rows if r.line}
    unnamed = {r.product_id: _d(r.qty) for r in rows if not r.line}
    out = {}
    for i in _in_order(sale.items):
        out[i.id] = named.get(i.id, Decimal("0"))
        more = min(_d(i.qty) - out[i.id], unnamed.get(i.product_id, Decimal("0")))
        out[i.id] += more
        unnamed[i.product_id] = unnamed.get(i.product_id, Decimal("0")) - more
    return out


def _in_order(items) -> list:
    return sorted(items, key=lambda i: (str(i.product_id), str(i.id)))


async def _refunded(db, sale_id) -> dict[tuple, Decimal]:
    """What a sale's returns gave back of each payment of it, wherever it came out of."""
    rows = (await db.execute(text(
        "SELECT COALESCE(sp.of_method, sp.method) AS method, CASE WHEN sp.of_method IS NULL THEN sp.wallet_id ELSE sp.of_wallet_id END AS wallet_id, "
        "CASE WHEN sp.of_method IS NULL THEN sp.safe_id ELSE sp.of_safe_id END AS safe_id, SUM(sp.amount) AS amt FROM sale_payments sp "
        "JOIN sales r ON r.id = sp.sale_id "
        "WHERE sp.tenant_id = :tid AND r.return_of = :sid AND r.status = 'returned' GROUP BY 1, 2, 3"
    ), {"tid": bound_tenant_id(), "sid": sale_id})).all()
    return {(r.method, r.wallet_id, r.safe_id): _d(r.amt) for r in rows}


def _of_the_same_way(paid_by: dict[tuple, Decimal], refunded: dict[tuple, Decimal]) -> dict[tuple, Decimal]:
    """What was refunded of each payment. A return made before 30 Dec 2026 named no safe, though the sale's cash was in
    one: it counts against the payment of its method, so that nothing is refunded twice."""
    out = {key: refunded.get(key, Decimal("0")) for key in paid_by}
    for place, amount in refunded.items():
        for key, paid in paid_by.items() if place not in paid_by else ():
            if key[:2] == place[:2] and (step := min(amount, paid - out[key])) > 0:
                out[key] += step
                amount -= step
    return out


async def _delivery_left(db, orig: Sale) -> tuple[Decimal, Decimal, Decimal]:
    """Of a sale's delivery fee, what no return refunded yet, and the VAT in it; and the value of the goods
    returned so far."""
    r = (await db.execute(text(
        "SELECT COALESCE(SUM(delivery_fee), 0) AS fee, COALESCE(SUM(delivery_tax), 0) AS tax, "
        "COALESCE(SUM(net_total - delivery_fee), 0) AS goods FROM sales "
        "WHERE tenant_id = :tid AND return_of = :sid AND status = 'returned'"),
        {"tid": bound_tenant_id(), "sid": orig.id})).one()
    return _d(orig.delivery_fee) - _d(r.fee), _d(orig.delivery_tax) - _d(r.tax), _d(r.goods)


async def _open_shift_for_refund(db, user_id, wanted, sale: Sale):
    """The drawer cash refunds come out of: the user's own open shift in the sale's branch (the one
    asked for must be that). Never another cashier's shift (SAL-7), never a closed one."""
    if wanted:
        shift = (await db.execute(select(Shift).where(Shift.id == wanted).with_for_update(read=True))).scalar_one_or_none()
        if shift is None:
            from app.core.exceptions import NotFoundError
            raise NotFoundError("الوردية غير موجودة")
        if shift.cashier_id != user_id or shift.status != "open" or shift.warehouse_id != sale.warehouse_id:
            raise BusinessError("يُصرف المرتجع من ورديتك المفتوحة في فرع الفاتورة فقط")
        return shift.id
    return (await db.execute(
        select(Shift.id).where(Shift.cashier_id == user_id, Shift.warehouse_id == sale.warehouse_id,
                               Shift.status == "open")
        .order_by(Shift.started_at.desc()).limit(1).with_for_update(read=True)
    )).scalar_one_or_none()


async def _give_back(db, sale: Sale, method: str, amount: Decimal, user_id, *, wallet_id=None, safe_id=None, shift_id=None,
                     ref_id, kind: str, note: str) -> None:
    """One payment of `sale`, or a share of it, goes back the way it came: for a return and for a cancellation alike.
    A transfer or a cheque that was in no account is only recorded on the document; cash without a drawer or a safe never went
    through one."""
    if method == "wallet" and wallet_id:
        from app.activities.general.modules.finance.services.wallets import record_wallet_tx

        await record_wallet_tx(db, wallet_id, -amount, kind, ref_id, note, user_id)
    elif method == "credit":
        await _change_customer_balance(db, sale.customer_id, -amount)
    elif safe_id:
        from app.activities.general.modules.finance.services import payments as money

        await money.money_out(db, amount, safe_id=safe_id, wallet_id=None, ref_type=kind, ref_id=ref_id, note=note, user_id=user_id)
    elif method == "cash" and shift_id:
        db.add(DrawerTransaction(shift_id=shift_id, type=DrawerTxType.return_, amount=amount, ref_id=ref_id, created_by=user_id, note=note))
    elif method == "held":
        from app.activities.general.modules.sales.services import held

        await held.put_back(db, sale, amount, ref_id, user_id)


async def may_pay_from_elsewhere(db: AsyncSession, user, took: list[tuple]) -> None:
    """Money goes back from another place than each (wallet, safe, amount) it went into: `finance` may choose that; who makes
    returns may when the account can't pay it."""
    if checks.can(user, "finance"):
        return
    cannot = await accounts.stuck(db, took, user)
    if not checks.can(user, "sales:return") or any((wallet or safe) not in cannot for wallet, safe, _ in took):
        raise Refusal(403, *accounts.NOT_YOURS, code="account_not_yours")


async def _other_places(db: AsyncSession, refunds: dict[tuple, Decimal], instead: dict[uuid.UUID, accounts.Place], shift_id, user) -> dict[tuple, accounts.Place]:
    """Which shares of a return leave from another place, and which: `instead` names it by the safe, bank account or wallet the
    money went into. Cash with no safe named leaves the drawer of the returner's open shift, which has to hold it."""
    if instead.keys() - {wallet or safe for _, wallet, safe in refunds}:
        raise Refusal(400, "الفاتورة دي متدفعتش في المكان ده. حدّث الصفحة وراجعها.", "This invoice wasn’t paid into this account. Refresh the page and check it.",
                      code="account_unknown")
    out = {}
    for key, amount in refunds.items():
        place = instead.get(key[1] or key[2])
        if place is None or amount <= 0 or place == accounts.Place(key[0], key[2], key[1]):
            continue
        await _can_pay_from(db, place, user)
        out[key] = place
    if drawer := sum((refunds[key] for key, place in out.items() if place == accounts.DRAWER), Decimal("0")):
        await drawer_must_hold(db, shift_id, drawer, user)
    return out


async def _can_pay_from(db: AsyncSession, place: accounts.Place, user) -> None:
    if place.method not in ("cash", "wallet", "bank") or place.method == "bank" and not place.safe_id:
        raise Refusal(400, "اختار الخزنة أو المحفظة أو الحساب البنكي اللي الفلوس هتطلع منه.",
                      "Choose the safe, wallet or bank account the money comes out of.", "instead", code="account_missing")
    await accounts.check(db, place.method, place.safe_id, place.wallet_id)
    await accounts.must_run(db, user, place.safe_id, place.wallet_id)


async def _drawer_cash(db: AsyncSession, shift_id) -> Decimal:
    from app.activities.general.modules.pos.service import compute_summary

    return _d((await compute_summary(db, shift_id))["expected_balance"])


async def drawer_must_hold(db: AsyncSession, shift_id, amount: Decimal, user) -> None:
    if not shift_id:
        raise Refusal(400, "مفيش وردية مفتوحة ليك في فرع الفاتورة. افتح وردية، أو اختار مكان تاني.",
                      "You have no open shift in the invoice’s branch. Open one, or choose another place.", code="account_missing")
    if (cash := await _drawer_cash(db, shift_id)) < amount:
        why = ((f"فيه {cash:,.2f} ج.م والمرتجع {amount:,.2f} ج.م", f"has EGP {cash:,.2f} and the return is EGP {amount:,.2f}") if sees_balances(user) else
               ("مفيهوش كفاية للمرتجع ده", "doesn’t have enough for this return"))
        raise Refusal(400, f"درجك {why[0]}. اختار مكان تاني.", f"Your drawer {why[1]}. Choose another place.", code="account_short")


async def _out_of_one(db: AsyncSession, refunds: dict[tuple, Decimal], out_of: accounts.Place | None, shift_id, user) -> dict[tuple, accounts.Place]:
    """A return of a table's shares (held.OVER_ONCE_BILLED): each was paid in its own way, so all of it but the customer's
    account leaves from one place. The first is the returner's own open drawer; with none, or one that hasn't enough, he picks
    another, and another while the drawer could pay takes `finance`. With none said, the refusal has what each part comes to."""
    going = [key for key, amount in refunds.items() if amount > 0 and key[0] not in ("credit", "cod")]
    amount = sum((refunds[key] for key in going), Decimal("0"))
    if out_of is None:
        account = sum((v for (method, *_), v in refunds.items() if method == "credit"), Decimal("0"))
        raise Refusal(400, "الفاتورة دي اتدفعت على كذا مرة. اختار المكان اللي المرتجع هيطلع منه.",
                      "This invoice was paid in shares. Choose where the return comes out of.", code="choose_place",
                      about={"amount": str(amount), "off_account": str(account)})
    await _can_pay_from(db, out_of, user)
    if out_of == accounts.DRAWER:
        await drawer_must_hold(db, shift_id, amount, user)
    elif not checks.can(user, "finance"):
        if not checks.can(user, "sales:return"):
            raise Refusal(403, *accounts.NOT_YOURS, code="account_not_yours")
        if shift_id and await _drawer_cash(db, shift_id) >= amount:
            raise Refusal(403, "درجك فيه كفاية للمرتجع ده، فرجّعه منه. مكان تاني محتاج حد معاه صلاحية المالية.",
                          "Your drawer has enough for this return, so pay it from there. Another place takes someone with the finance permission.",
                          code="account_not_yours")
    return {key: out_of for key in going if out_of != accounts.Place(key[0], key[2], key[1])}


async def places_to_return_from(db: AsyncSession, warehouse_id, user) -> dict:
    """The safes, bank accounts and wallets he may take money out of, the sale's branch's first, and his own open drawer there.
    What each holds, his drawer too, is only for who sees balances: a shop may have its cashier count his drawer without being
    told the figure."""
    seen = sees_balances(user)
    rows = [{**r, "kind": "wallet" if wallets else "bank" if r["safe_type"] == "bank" else "safe"} for wallets in (False, True)
            for r in await accounts.offered(db, user, warehouse_id, wallets=wallets, people=not wallets) if r["theirs"]]
    shift = await db.scalar(select(Shift.id).where(Shift.cashier_id == user.id, Shift.warehouse_id == warehouse_id, Shift.status == "open")
                            .order_by(Shift.started_at.desc()).limit(1))
    drawer = {"cash": None} if shift else None
    if shift and seen:
        from app.activities.general.modules.pos.service import compute_summary

        drawer = {"cash": str(_d((await compute_summary(db, shift))["expected_balance"]))}
    return {"accounts": [{"id": str(r["id"]), "name": r["name"], "kind": r["kind"], "balance": None if r["balance"] is None else str(r["balance"])} for r in rows],
            "drawer": drawer}


async def _make_return(db, orig: Sale, wanted: dict[str, Decimal] | None, user_id, shift_id=None, *,
                       reason: str | None = None, instead: dict[uuid.UUID, accounts.Place] | None = None, out_of: accounts.Place | None = None,
                       actor=None) -> tuple[Sale, bool]:
    """Return `wanted` (a line's id, or a product's for whichever of its lines → qty) of a confirmed sale, or
    everything not returned yet when `wanted` is None. Creates the return document, puts the stock back at the cost it left at,
    refunds each payment method in proportion (the last return refunds exactly what is left) and
    adds to the sale's returns_total. The delivery fee is refunded only with everything (`wanted` None). Returns (the return document, whether the sale is now fully
    returned). `instead`: another place for what went into an account, by the account's id (_other_places). `out_of`: the one
    place a return of shares leaves from (_out_of_one); a sale with none of them doesn't use it."""
    from app.activities.general.modules.sales.services import held
    from app.platform.archive.models import ArchivedDocument, DocType

    if orig.return_of is not None or orig.status != SaleStatus.confirmed:
        raise BusinessError("لا يمكن إرجاع إلا فاتورة مؤكدة")

    returned = await returned_by_line(db, orig)
    left_wanted = dict(wanted) if wanted is not None else None
    lines: list[tuple[SaleItem, Decimal, Decimal]] = []  # (sale line, qty returned now, qty returned before)
    fully = True
    for oi in _in_order(orig.items):
        before = returned[oi.id]
        room = _d(oi.qty) - before
        qty = room if left_wanted is None else Decimal("0")
        for key in [str(oi.id), str(oi.product_id)] if left_wanted else []:
            take = min(room - qty, left_wanted.get(key, Decimal("0")))
            if take > 0:
                left_wanted[key] -= take
                qty += take
        if qty > 0:
            lines.append((oi, qty, before))
        if room - qty > 0:
            fully = False
    for key, rest in (left_wanted or {}).items():
        if rest > 0:
            asked = [i for i in orig.items if key in (str(i.id), str(i.product_id))]
            pid = asked[0].product_id if asked else key
            name = (await db.execute(text("SELECT name FROM products WHERE id = CAST(:id AS uuid)"), {"id": str(pid)})).scalar() or key
            room = sum((_d(i.qty) - returned[i.id] for i in asked), Decimal("0"))
            raise BusinessError(f"الكمية المرتجعة ({_qty(wanted[key])}) تتجاوز المتبقي القابل للإرجاع ({_qty(room)}) للمنتج {name}")
    fee, fee_tax, goods_before = await _delivery_left(db, orig)
    if wanted is not None:
        fee = fee_tax = Decimal("0")
    if not lines and not fee:
        raise BusinessError("أُرجعت كل أصناف هذه الفاتورة من قبل")

    # Amounts on net: each line's own discount pro rata, then its share of the invoice discount.
    gross = sum((q * _d(oi.unit_price) for oi, q, _ in lines), Decimal("0"))
    line_disc = sum(((_d(oi.discount) * q / _d(oi.qty)).quantize(_CENT) for oi, q, _ in lines), Decimal("0"))
    before_invoice_discount = _d(orig.total) - sum((_d(i.discount) for i in orig.items), Decimal("0"))
    inv_share = Decimal("0")
    if _d(orig.discount_amount) and before_invoice_discount > 0:
        inv_share = (_d(orig.discount_amount) * (gross - line_disc) / before_invoice_discount).quantize(_CENT)
    net = gross - line_disc - inv_share
    # A sale issued with VAT data (ADR-014 D6): each returned line takes its part of what the original
    # line cost and of its tax, in proportion to the quantity (never the product's code today), so
    # returning everything gives back exactly the sale's total and its VAT.
    vat_doc = any(oi.tax_code is not None for oi in orig.items)
    from app.platform.settings.vat import portion

    taxes: list[tuple[Decimal, Decimal]] = []  # (tax, value without VAT) per returned line
    if vat_doc:
        for oi, q, before in lines:
            pay = portion(_d(oi.net_amount) + _d(oi.tax_amount), before, q, _d(oi.qty))
            tax = portion(_d(oi.tax_amount), before, q, _d(oi.qty))
            taxes.append((tax, pay - tax))
        net = sum((t + n for t, n in taxes), Decimal("0"))
    elif fully:
        # The last return refunds exactly what is left of the sale (no rounding drift).
        net = _d(orig.net_total) - _d(orig.delivery_fee) - goods_before
        inv_share = gross - line_disc - net
    if net < 0:
        net = Decimal("0")
    net += fee

    # Refund each way the sale was paid, in proportion.
    paid_by: dict[tuple, Decimal] = {}
    for method, amt, wallet_id, safe_id in await _payment_lines(db, orig):
        paid_by[(method, wallet_id, safe_id)] = paid_by.get((method, wallet_id, safe_id), Decimal("0")) + amt
    refunded = _of_the_same_way(paid_by, await _refunded(db, orig.id))
    ratio = net / _d(orig.net_total) if _d(orig.net_total) > 0 else Decimal("0")
    refunds: dict[tuple, Decimal] = {}
    for key, amt in paid_by.items():
        left = max(amt - refunded.get(key, Decimal("0")), Decimal("0"))
        refunds[key] = left if fully else min(left, (amt * ratio).quantize(_CENT))
    diff = net - sum(refunds.values(), Decimal("0"))
    if diff and refunds:
        for key in sorted(refunds, key=lambda k: paid_by[k], reverse=True):
            left = paid_by[key] - refunded.get(key, Decimal("0")) - refunds[key]
            step = min(diff, left) if diff > 0 else max(diff, -refunds[key])
            refunds[key] += step
            diff -= step
            if not diff:
                break

    # The shares of a table that paid: nothing is held for it any more, so theirs is paid out.
    shares = orig.from_module in held.OVER_ONCE_BILLED and any(m == "held" and v > 0 for (m, *_), v in refunds.items())
    # Cash that went into a safe comes out of that safe, whatever shift is open.
    cash_refund = sum((v for (m, _, safe), v in refunds.items() if m == "cash" and not safe), Decimal("0"))
    target_shift = await _open_shift_for_refund(db, user_id, shift_id, orig)
    # Cash that went through a drawer comes back out of one; a sale made without a shift
    # recorded no drawer cash, so its refund records none either.
    if cash_refund > 0 and not target_shift and orig.shift_id and not shares:
        raise BusinessError("لا توجد وردية مفتوحة لك في فرع الفاتورة لصرف المبلغ النقدي للمرتجع — افتح وردية أولاً")

    actor = await checks.load_actor(db, user_id, actor)
    other = await (_out_of_one(db, refunds, out_of, target_shift, actor) if shares else _other_places(db, refunds, instead or {}, target_shift, actor))
    from app.platform.archive.numbering import next_number

    places = {key: other.get(key) or accounts.Place(key[0], key[2], key[1]) for key in refunds}
    first = next((places[k] for k, v in refunds.items() if v > 0), None)
    why = f": {reason}" if reason else ""
    ret = Sale(
        invoice_number=await next_number(db, "RET"), return_of=orig.id,
        customer_id=orig.customer_id, warehouse_id=orig.warehouse_id, cashier_id=user_id, created_by=user_id,
        buyer_name=orig.buyer_name, buyer_phone=orig.buyer_phone, buyer_national_id=orig.buyer_national_id,
        shift_id=target_shift or orig.shift_id, sale_mode=orig.sale_mode, status=SaleStatus.returned,
        total=gross, discount_amount=inv_share, net_total=net, paid_amount=net, returns_total=Decimal("0"),
        tax_amount=sum((t for t, _ in taxes), fee_tax), delivery_fee=fee, delivery_tax=fee_tax, source=orig.source,
        is_credit=any(m == "credit" and v > 0 for (m, *_), v in refunds.items()),
        payment_method=first.method if first else (orig.payment_method or "cash"),
        wallet_id=next((places[k].wallet_id for k, v in refunds.items() if places[k].method == "wallet" and v > 0), None),
        notes=f"مرتجع {'كامل' if fully and not any(b for _, _, b in lines) else 'جزئي'} من {orig.invoice_number}{why}",
    )
    db.add(ret)
    await db.flush()

    for n, (oi, qty, before) in enumerate(lines):
        tax, value = taxes[n] if vat_doc else (Decimal("0"), None)
        service = await stock.is_service(db, oi.product_id)
        db.add(SaleItem(sale_id=ret.id, return_of_item_id=oi.id, note=oi.note, product_id=oi.product_id, qty=qty, unit_price=oi.unit_price,
                        unit_cost=Decimal("0") if service else oi.unit_cost, discount=(_d(oi.discount) * qty / _d(oi.qty)).quantize(_CENT),
                        tax_code=oi.tax_code, tax_rate=_d(oi.tax_rate), tax_amount=tax, net_amount=value))
        # Back into stock at the cost the line left at, into the batches it came from.
        for part, lot in [] if service else _return_lots(oi, qty, skip=before):
            await stock.apply_movement(db, product_id=oi.product_id, warehouse_id=orig.warehouse_id,
                                       movement_type=MovementType.return_in, qty=part, unit_cost=oi.unit_cost,
                                       unit_price=oi.unit_price, created_by=user_id, ref_id=ret.id,
                                       ref_type="return", sale_id=ret.id, lot=lot or None)

    note = f"مرتجع {ret.invoice_number} من {orig.invoice_number}{why}"
    await _lock_money(db, [w for _, w, _ in refunds] + [p.wallet_id for p in other.values()], [s for *_, s in refunds] + [p.safe_id for p in other.values()])
    if other and not shares:
        await may_pay_from_elsewhere(db, actor, [(w, s, refunds[m, w, s]) for m, w, s in other])
    await accounts.can_give_back(db, [(p.wallet_id, p.safe_id, refunds[key]) for key, p in places.items()], actor)
    gone: dict[accounts.Place, Decimal] = {}
    for key, amount in refunds.items():
        if amount <= 0:
            continue
        place = places[key]
        await _add_payment(db, ret.id, place.method, amount, place.wallet_id, place.safe_id,
                           repays=accounts.Place(key[0], key[2], key[1]) if key in other else None)
        gone[place] = gone.get(place, Decimal("0")) + amount
    for place, amount in gone.items():
        await _give_back(db, orig, place.method, amount, user_id, wallet_id=place.wallet_id, safe_id=place.safe_id, shift_id=target_shift, ref_id=ret.id,
                         kind="return", note=note)

    orig.returns_total = _d(orig.returns_total) + net
    if fully:
        orig.from_live = False
    if orig.is_credit:
        # What was paid at the counter and given back is no longer paid, so what is left to pay is what he owes.
        orig.paid_amount = _d(orig.paid_amount) - sum((v for (m, *_), v in refunds.items() if m != "credit"), Decimal("0"))
    db.add(ArchivedDocument(doc_number=ret.invoice_number, doc_type=DocType.sale_invoice, amount=net,
                            ref_id=ret.id, created_by=user_id,
                            metadata_={"original_invoice": orig.invoice_number, "type": "return"}))
    return ret, fully


async def _in_and_out(db: AsyncSession, return_id: uuid.UUID) -> dict:
    """For the audit trail, of a return paid from another place than the sale's money went into: that account's name, the one
    it came out of ("drawer": sales/audited.py names it), and whether the first had the money, so another was a choice. The first
    place of a return of shares is the returner's own drawer."""
    rows = (await db.execute(text("""
        SELECT COALESCE(iw.name, i.name) AS paid_into, COALESCE(ow.name, o.name) AS paid_from, p.of_method,
               COALESCE(iw.is_active, i.is_active) AND COALESCE(iw.balance, i.balance) >= p.amount AS chosen FROM sale_payments p
        LEFT JOIN payment_wallets iw ON iw.id = p.of_wallet_id LEFT JOIN safes i ON i.id = p.of_safe_id
        LEFT JOIN payment_wallets ow ON ow.id = p.wallet_id LEFT JOIN safes o ON o.id = p.safe_id
        WHERE p.tenant_id = :tid AND p.sale_id = :id AND p.of_method IS NOT NULL ORDER BY 1"""), {"tid": bound_tenant_id(), "id": return_id})).all()
    if not rows:
        return {}
    if any(r.of_method == "held" for r in rows):
        if (place := rows[0].paid_from) is None:
            return {}  # his drawer, as any return in cash
        went = (await db.execute(text("""
            SELECT COALESCE(SUM(p.amount) FILTER (WHERE p.method <> 'credit'), 0) AS paid_out, SUM(p.amount) FILTER (WHERE p.method = 'credit') AS off_account,
                   (SELECT s.id FROM sales r JOIN shifts s ON s.id = r.shift_id AND s.cashier_id = r.created_by AND s.status = 'open'
                     WHERE r.tenant_id = :tid AND r.id = :id) AS shift
            FROM sale_payments p WHERE p.tenant_id = :tid AND p.sale_id = :id"""), {"tid": bound_tenant_id(), "id": return_id})).one()
        return {"out_of": place, "paid_out": str(went.paid_out), **({"off_account": str(went.off_account)} if went.off_account else {}),
                **({"own_drawer": "had_it"} if went.shift and await _drawer_cash(db, went.shift) >= went.paid_out else {})}
    into, out = (list(dict.fromkeys(names)) for names in ([r.paid_into or "" for r in rows], [r.paid_from for r in rows]))
    return {"paid_into": "، ".join(into), "paid_from": "drawer" if out == [None] else "، ".join(x or "درج الكاشير" for x in out),
            **({"first_place": "had_it"} if any(r.chosen for r in rows) else {})}


async def return_sale(db: AsyncSession, sale_id: uuid.UUID, user_id: uuid.UUID, shift_id: uuid.UUID | None = None,
                      actor=None, instead: dict[uuid.UUID, accounts.Place] | None = None, out_of: accounts.Place | None = None) -> dict:
    """Full return: everything on the sale not returned yet goes into one return document."""
    await _lock_account(db, sale_id=sale_id)
    sale = (await db.execute(select(Sale).options(selectinload(Sale.items)).where(Sale.id == sale_id)
                             .with_for_update())).scalar_one_or_none()
    if not sale:
        from app.core.exceptions import NotFoundError
        raise NotFoundError("الفاتورة غير موجودة")
    actor = await checks.load_actor(db, user_id, actor)
    ret, _hooks = await return_all(db, sale, actor, shift_id=shift_id, instead=instead, out_of=out_of)
    await db.commit()
    _send(_hooks)
    return {"detail": "تم إرجاع الفاتورة", "invoice_number": sale.invoice_number, "amount": ret.net_total,
            "doc_number": ret.invoice_number, "sale_id": str(ret.id)}


async def return_all(db: AsyncSession, sale: Sale, actor, *, shift_id=None, reason: str | None = None,
                     instead: dict[uuid.UUID, accounts.Place] | None = None, out_of: accounts.Place | None = None) -> tuple[Sale, list]:
    """Everything on `sale` (locked, with its lines) not returned yet comes back, in the caller's transaction:
    (the return document, the webhooks to send once it is committed)."""
    ret, _ = await _make_return(db, sale, None, actor.id, shift_id, reason=reason, instead=instead, out_of=out_of, actor=actor)
    await _audit(db, actor, "sale", "return", sale.id,
                 {"return": ret.invoice_number, "amount": str(ret.net_total), **({"reason": reason} if reason else {}), **await _in_and_out(db, ret.id)},
                 f"إرجاع فاتورة {sale.invoice_number} — {ret.invoice_number}", sale.warehouse_id)
    return ret, await _sale_event(db, "sale.returned", sale, [], returned=ret)


async def partial_return_sale(db: AsyncSession, sale_id: uuid.UUID, data: dict, current_user_id: uuid.UUID,
                              actor=None, instead: dict[uuid.UUID, accounts.Place] | None = None,
                              out_of: accounts.Place | None = None, key: str | None = None) -> dict:
    """`key` is the attempt's (app/framework/idempotency.py): sent again, it gets the first answer."""
    sent = {"sale_id": sale_id, **data, "instead": sorted((str(k), repr(v)) for k, v in (instead or {}).items()),
            **({"out_of": repr(out_of)} if out_of else {})} if key else {}
    if (first := await idempotency.claim(db, "sale.partial_return", key, sent, current_user_id)) is not None:
        return first
    await _lock_account(db, sale_id=sale_id)
    orig = (await db.execute(select(Sale).options(selectinload(Sale.items)).where(Sale.id == sale_id)
                             .with_for_update())).scalar_one_or_none()
    if not orig:
        from app.core.exceptions import NotFoundError
        raise NotFoundError("الفاتورة غير موجودة")
    wanted: dict[str, Decimal] = {}
    for i in data.get("items", []):
        line = str(i.get("line_id") or i["product_id"])
        wanted[line] = wanted.get(line, Decimal("0")) + _d(i["qty"])
    if not wanted:
        raise BusinessError("اختر صنفاً واحداً على الأقل للإرجاع")
    actor = await checks.load_actor(db, current_user_id, actor)
    ret, _ = await _make_return(db, orig, wanted, current_user_id, data.get("shift_id"), instead=instead, out_of=out_of, actor=actor)
    await _audit(db, actor, "sale", "partial_return", orig.id,
                 {"return": ret.invoice_number, "amount": str(ret.net_total),
                  "items": {k: str(v) for k, v in wanted.items()}, **await _in_and_out(db, ret.id)},
                 f"مرتجع جزئي {ret.invoice_number} من {orig.invoice_number}", orig.warehouse_id)
    _hooks = await _sale_event(db, "sale.returned", orig, [], returned=ret)
    answer = {"doc_number": ret.invoice_number, "sale_id": str(ret.id), "total": float(ret.net_total),
              "original": orig.invoice_number}
    await idempotency.remember(db, "sale.partial_return", key, answer)
    await db.commit()
    _send(_hooks)
    return answer


async def cancel_sale(db: AsyncSession, sale_id: uuid.UUID, user_id: uuid.UUID, actor=None, *,
                      of_order: bool = False) -> Sale:
    """Cancel a confirmed sale. Nothing is deleted: the sale becomes 'cancelled', its stock comes
    back, its drawer rows are cancelled (taking the cash out of the shift), wallet and safe
    payments are paid back out and the part on credit comes off the customer's balance. Its
    sale_payments and customer_payments rows stay (reports only count confirmed sales).

    A website order's invoice is cancelled by taking the order back (`of_order`, services/orders.py), in the
    order's transaction: its goods left with the order and come back with it, not here."""
    from datetime import datetime


    await _lock_account(db, sale_id=sale_id)
    sale = (await db.execute(select(Sale).where(Sale.id == sale_id).with_for_update())).scalar_one_or_none()
    if not sale:
        from app.core.exceptions import NotFoundError
        raise NotFoundError("الفاتورة غير موجودة")
    if sale.status != SaleStatus.confirmed or sale.return_of is not None:
        raise BusinessError("لا يُلغى إلا فاتورة مؤكدة")
    if sale.order_id is not None and not of_order:
        raise BusinessError("هذه فاتورة طلب من الموقع: أرجِع الطلب خطوة من «طلبات الموقع» فتُلغى فاتورته معه")
    if sale.from_module and not of_order:
        raise BusinessError("الفاتورة دي جاية من شغل متسجّل في شاشة تانية، فما تتلغيش من هنا. لو فيها غلط، اعملها مرتجع.")
    if sale.returns_total and Decimal(str(sale.returns_total)) > 0:
        raise BusinessError("تم إرجاع أجزاء من هذه الفاتورة مسبقاً — لا يمكن إلغاء الفاتورة")
    from app.activities.general.modules.finance.services.periods import is_closed

    sold_on = local_date(sale.created_at)
    if await is_closed(db, bound_tenant_id(), sold_on):  # cancelling would take it out of that month's reports
        raise BusinessError(f"الفاتورة {sale.invoice_number} من شهر {sold_on:%Y-%m}، وهو مغلق، فمش هتتلغي. "
                            "اعمل لها مرتجع، وهيتسجل بتاريخ النهارده.")

    closed_msg = ("لا يمكن إلغاء فاتورة تابعة لوردية مغلقة. يرجى استخدام مرتجع المبيعات بدلاً من الإلغاء "
                  "للحفاظ على السجل المالي للوردية")
    # BIZ-02: a closed shift's history is never changed.
    if sale.shift_id:
        shift = await db.get(Shift, sale.shift_id)
        if shift and shift.status == "closed":
            raise BusinessError(closed_msg)
    drawer_rows = (await db.execute(select(DrawerTransaction).where(
        DrawerTransaction.ref_id == sale_id, DrawerTransaction.cancelled_at.is_(None)))).scalars().all()
    for row in drawer_rows:
        shift = await db.get(Shift, row.shift_id)
        if shift and shift.status == "closed":
            raise BusinessError(closed_msg)

    sale.status, sale.from_live = SaleStatus.cancelled, False
    note = f"إلغاء فاتورة {sale.invoice_number}"

    # Stock back, at the cost each line left at.
    items = [] if of_order else (await db.execute(
        select(SaleItem).where(SaleItem.sale_id == sale_id).order_by(SaleItem.product_id))).scalars().all()
    for item in items:
        if await stock.is_service(db, item.product_id):
            continue
        extra = item.extra or {}
        # Back into the batches the line was taken from (pharmacies), else plain stock.
        lots = extra.get("batches") or ([{"batch_number": extra["batch_number"], "expiry_date": extra.get("expiry_date"),
                                          "qty": item.qty}] if extra.get("batch_number") else [None])
        for lot in lots:
            await stock.apply_movement(db, product_id=item.product_id, warehouse_id=sale.warehouse_id,
                                       movement_type=MovementType.return_in, qty=lot["qty"] if lot else item.qty,
                                       unit_cost=item.unit_cost, unit_price=item.unit_price, ref_id=sale_id,
                                       ref_type="sale_cancel", sale_id=sale_id, created_by=user_id, lot=lot)

    # Cash in a drawer: its rows are cancelled, so the shift no longer expects that cash.
    now = datetime.now(UTC)
    for row in drawer_rows:
        row.cancelled_at = now
        row.cancelled_by = user_id

    paid = await _payment_lines(db, sale)
    await _lock_money(db, [w for _, _, w, _ in paid], [s for *_, s in paid])
    actor = await checks.load_actor(db, user_id, actor)
    await accounts.can_give_back(db, [(w, s, amount) for _, amount, w, s in paid], actor, ("اعمل لها مرتجع واختار مكان تاني", "Return it instead and choose another place"))
    for method, amount, wallet_id, safe_id in paid:
        # Cash through a drawer went back above, with its rows.
        await _give_back(db, sale, method, amount, user_id, wallet_id=wallet_id, safe_id=safe_id, ref_id=sale.id, kind="sale_cancelled", note=note)

    await _audit(db, actor, "sale", "cancel", sale.id,
                 {"invoice_number": sale.invoice_number, "net_total": str(sale.net_total)}, note, sale.warehouse_id)
    await notify("sale.cancelled", db, sale=sale, user_id=user_id)
    if of_order:
        return sale
    await db.commit()
    await db.refresh(sale)
    return sale


_NO_EDIT = "لا يمكن تعديل فاتورة مؤكدة — لتصحيحها استخدم المرتجع (الجزئي أو الكامل) أو ألغِ الفاتورة"


async def _refuse_item_edit(db: AsyncSession, sale_id: uuid.UUID, item_id: uuid.UUID, other_msg: str):
    """Confirmed sales are not edited (ADR-014 D4): a change to what was sold is a return."""
    from app.core.exceptions import ConflictError, NotFoundError

    status = (await db.execute(text(
        "SELECT s.status FROM sale_items si JOIN sales s ON s.id = si.sale_id WHERE si.id = :iid AND si.sale_id = :sid"
    ), {"iid": item_id, "sid": sale_id})).scalar()
    if status is None:
        raise NotFoundError("البند غير موجود")
    if status == "confirmed":
        raise ConflictError(_NO_EDIT)
    raise BusinessError(other_msg)


async def update_sale_item_qty(db: AsyncSession, sale_id: uuid.UUID, item_id: uuid.UUID, data, current_user_id: uuid.UUID, current_user_full_name: str) -> dict:
    """Refused: a confirmed sale's quantities are corrected with a return; quotations are edited
    with PUT /sales/{id}."""
    await _refuse_item_edit(db, sale_id, item_id, "لا يمكن تعديل فاتورة ملغاة أو مرتجعة")


async def delete_sale_item(db: AsyncSession, sale_id: uuid.UUID, item_id: uuid.UUID, current_user_id: uuid.UUID) -> dict:
    """Refused: removing a line from a confirmed sale is a partial return."""
    await _refuse_item_edit(db, sale_id, item_id, "لا يمكن حذف بند من فاتورة ملغاة أو مرتجعة")
