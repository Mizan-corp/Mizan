"""Posting rules for purchases, supplier accounts and purchase returns (ADR-014 D3, step 3).

Purchase received (source 'purchase', the order), one entry per goods receipt, dated today: the
order's first receipt under event 'receive', the next ones 'receive-2', 'receive-3'… (PUR-4):
    Dr inventory (the lines at their unit cost, without VAT), Dr VAT input (the order's tax_amount,
    ADR-014 D6) / Cr payables (party: the supplier) for the whole invoice
    and, for the amount paid at receipt: Dr payables (party) / Cr the safe or wallet it left from
    Goods whose price isn't known yet (purchases/pricing.py) come in at what they cost that day: Dr inventory / Cr goods with no price yet
    Their price, a receipt with no goods in it: Dr goods with no price yet for the same / Cr payables (party) for the price, and the
    difference to inventory for what is left and to cost of goods sold for what was sold. Where the first cost of the product valued them
    meanwhile, that is in opening balance equity (inventory.py, on_cost_found) and leaves it instead
Supplier payment (source 'supplier_tx', event 'payment'): Dr payables (party) / Cr the safe or wallet
Owed to someone by a module (source 'supplier_tx', event 'charge', on the line's own day): Dr its category's
    account / Cr payables (party), or the opposite for less owed
Supplier charge, a debit entered by hand (source 'supplier_tx', event 'charge'): "we owe more"
    without goods (an invoice for a service, a fee): Dr other expenses / Cr payables (party);
    an opening balance (`opening`, the Excel import, ADR-019): Dr opening balance equity / Cr payables
Purchase return (source 'purchase_return', event 'confirm'), at the cost the goods came in at:
    Dr payables (party) for what lowers the supplier's balance, and Dr the safe or wallet for what
    the supplier paid back / Cr inventory (without VAT), Cr VAT input (the return's tax_amount)
    Goods whose price wasn't known go back at what they came in at: Dr goods with no price yet / Cr inventory
A purchase order with no supplier posts its payables with no party. A supplier put on it later (source 'purchase',
    event 'supplier') takes over what was left unpaid: Dr payables (no party) / Cr payables (party); an order received
    before the ledger started isn't in its payables: Dr opening balance equity / Cr payables (party)
"""
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.accounting.posting.common import role, source_account, tenant_of
from app.activities.general.modules.accounting.services.chart import category_account
from app.activities.general.modules.accounting.services.posting import cr, dr, find, post, today


def _party(supplier_id) -> dict:
    return {"party_type": "supplier", "party_id": supplier_id} if supplier_id else {}


def _by(account, amount: Decimal, **more):
    return dr(account, amount, **more) if amount > 0 else cr(account, -amount, **more)


async def _unpriced(db: AsyncSession, tid, held: Decimal, first_cost: Decimal, wh) -> list:
    """The other side of goods with no price: `held` leaves the account they wait in (comes to it, when negative)."""
    return [_by(await role(db, tid, name), amount, warehouse_id=wh)
            for name, amount in (("goods_unpriced", held), ("opening_equity", first_cost)) if amount]


async def on_purchase_received(db: AsyncSession, *, purchase: dict, user_id=None, **_) -> None:
    tid = tenant_of(purchase)
    total, held, first_cost, sold = (Decimal(str(purchase.get(k) or 0)) for k in ("total", "held", "first_cost", "sold_cost_change"))
    paid = Decimal(str(purchase.get("amount_paid") or 0))
    if not (total or held or first_cost or paid):
        return
    payables = await role(db, tid, "payables")
    party = _party(purchase.get("supplier_id"))
    wh = purchase.get("warehouse_id")
    tax = Decimal(str(purchase.get("tax_amount") or 0))
    lines = await _unpriced(db, tid, -held, first_cost, wh)
    if goods := total - tax + held - first_cost - sold:
        lines.append(_by(await role(db, tid, "inventory"), goods, warehouse_id=wh))
    if total:
        lines.append(cr(payables, total, warehouse_id=wh, **party))
    if sold:
        lines.append(_by(await role(db, tid, "cogs"), sold, warehouse_id=wh))
    if tax:
        lines.append(dr(await role(db, tid, "vat_input"), tax, warehouse_id=wh))
    if paid > 0:
        money = await source_account(db, tid, safe_id=purchase.get("safe_id"), wallet_id=purchase.get("wallet_id"))
        lines += [dr(payables, paid, warehouse_id=wh, **party), cr(money, paid, warehouse_id=wh)]
    seq = int(purchase.get("receipt_seq") or 1)
    memo = f"فاتورة مشتريات {purchase['po_number']}"
    if purchase.get("receipt_number"):
        memo += f" — استلام {purchase['receipt_number']}"
    await post(db, tid, "purchase", purchase["id"], receipt_event(seq), today(), lines,
               memo=memo, warehouse_id=wh, user_id=user_id)


async def on_supplier_chosen(db: AsyncSession, *, purchase: dict, user_id=None, **_) -> None:
    tid, wh = tenant_of(purchase), purchase.get("warehouse_id")
    left, payables = Decimal(str(purchase["left"])), await role(db, tid, "payables")
    posted = await find(db, tid, "purchase", purchase["id"], receipt_event(1))
    await post(db, tid, "purchase", purchase["id"], "supplier", today(),
               [dr(payables if posted else await role(db, tid, "opening_equity"), left, warehouse_id=wh),
                cr(payables, left, warehouse_id=wh, **_party(purchase["supplier_id"]))],
               memo=f"الباقي من أمر الشراء {purchase['po_number']} على حساب المورد", warehouse_id=wh, user_id=user_id)


def receipt_event(seq: int) -> str:
    """The event of an order's receipt number `seq` (the first is 'receive', as before PUR-4)."""
    return "receive" if seq <= 1 else f"receive-{seq}"


async def on_supplier_payment(db: AsyncSession, *, transaction: dict, user_id=None, **_) -> None:
    tid = tenant_of(transaction)
    amount = Decimal(str(transaction["amount"] or 0))
    if amount <= 0:
        return
    money = await source_account(db, tid, safe_id=transaction.get("safe_id"), wallet_id=transaction.get("wallet_id"))
    party = _party(transaction["supplier_id"])
    await post(db, tid, "supplier_tx", transaction["id"], "payment", today(),
               [dr(await role(db, tid, "payables"), amount, **party), cr(money, amount)],
               memo="دفعة لمورد" + (f" — {transaction['notes']}" if transaction.get("notes") else ""),
               user_id=user_id)


async def on_supplier_charge(db: AsyncSession, *, transaction: dict, user_id=None, **_) -> None:
    tid = tenant_of(transaction)
    amount = Decimal(str(transaction["amount"] or 0))
    if amount <= 0:
        return
    party = _party(transaction["supplier_id"])
    # An opening balance (what we owed before using Mizan) is equity, not this period's expense.
    opening = bool(transaction.get("opening"))
    await post(db, tid, "supplier_tx", transaction["id"], "charge", today(),
               [dr(await role(db, tid, "opening_equity" if opening else "other_expenses"), amount),
                cr(await role(db, tid, "payables"), amount, **party)],
               memo=("رصيد افتتاحي لمورد" if opening else "مستحق لمورد (قيد يدوي)")
               + (f" — {transaction['notes']}" if transaction.get("notes") else ""),
               user_id=user_id)


async def on_supplier_owed(db: AsyncSession, *, line: dict, day, user_id=None, **_) -> None:
    tid = tenant_of(line)
    cost, due, party = await category_account(db, tid, line["category_id"], "expense"), await role(db, tid, "payables"), _party(line["supplier_id"])
    entry = [dr(cost, line["amount"]), cr(due, line["amount"], **party)] if line["type"] == "debit" \
        else [dr(due, line["amount"], **party), cr(cost, line["amount"])]
    await post(db, tid, "supplier_tx", line["id"], "charge", day, entry, memo=line["notes"], warehouse_id=line["warehouse_id"], user_id=user_id)


async def on_purchase_returned(db: AsyncSession, *, purchase_return: dict, user_id=None, **_) -> None:
    tid = tenant_of(purchase_return)
    total, held, first_cost = (Decimal(str(purchase_return.get(k) or 0)) for k in ("total", "held", "first_cost"))
    if not (total or held or first_cost):
        return
    refund = Decimal(str(purchase_return.get("refund_amount") or 0))
    wh = purchase_return.get("warehouse_id")
    tax = Decimal(str(purchase_return.get("tax_amount") or 0))
    lines = [cr(await role(db, tid, "inventory"), total - tax + held + first_cost, warehouse_id=wh), *await _unpriced(db, tid, held, first_cost, wh)]
    if tax:
        lines.append(cr(await role(db, tid, "vat_input"), tax, warehouse_id=wh))
    if refund > 0:
        money = await source_account(db, tid, safe_id=purchase_return.get("safe_id"),
                                     wallet_id=purchase_return.get("wallet_id"))
        lines.append(dr(money, refund, warehouse_id=wh))
    if total - refund > 0:
        lines.append(dr(await role(db, tid, "payables"), total - refund, warehouse_id=wh,
                        **_party(purchase_return.get("supplier_id"))))
    await post(db, tid, "purchase_return", purchase_return["id"], "confirm", today(), lines,
               memo=f"مرتجع مشتريات {purchase_return['return_number']}", warehouse_id=wh, user_id=user_id)
