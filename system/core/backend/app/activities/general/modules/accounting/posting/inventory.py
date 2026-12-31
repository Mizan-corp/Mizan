"""Posting rules for stock adjustments and damage (ADR-014 D3, step 3), and opening stock.

Stock adjusted (source 'stock_movement', event 'adjust'), dated today, valued at the movement's
unit cost (the product's average cost when none was given, see inventory stock._movement_cost):
    written off (adjustment out, damage): Dr inventory shortage and damage / Cr inventory
    lost on a transfer:                   Dr goods lost in transfer / Cr inventory
    written up (adjustment in):           Dr inventory / Cr other income
    opening stock entered after the ledger's opening entry: Dr inventory / Cr opening balance equity
    a first count that found less than was recorded: Dr opening balance equity / Cr inventory
    (before it, the opening entry itself takes the stock in at average cost, so nothing is posted)
The difference in the cost of goods sold before they came in, or gone back since (`stock.sold_cost_changed`, source 'sold_cost', id: the movement's.
A source of its own, as only one entry of a source can be reversed): what they cost more than they were sold at,
    Dr cost of goods sold / Cr inventory (the other way when they cost less)
What rounding left in the stock, once a night for the shop, a line pair for each branch (`stock.cost_rounded`, source 'cost_rounding', id: the
night's): Dr cost of goods sold / Cr inventory, or the other way. Not before the opening entry, which takes the stock at what it is worth.
The first cost of a product that had none (`product.cost_found`): one entry, see on_cost_found.
A typed cost changed on stock valued at it (`product.cost_changed`, source 'cost_change', id: the save's), on what each branch holds that day:
    worth more: Dr inventory / Cr opening balance equity (the other way when it is worth less)
Movements made together (a count of many products) share one entry.
Not posted here: purchases and sales (posted with their documents), purchase returns (with the
return), transfers between branches (one inventory account).

A stock reset (`stock.resetting`) is refused once any of the warehouse's movements is in the ledger,
under its own id or as a part of the entry of a product's first cost, or the ledger has its opening entry (the stock is then part of the books).
"""
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.accounting.posting.common import AHEAD, opening_entry, role, tenant_of
from app.activities.general.modules.accounting.services.posting import cr, dr, post, today
from app.core.exceptions import ConflictError

# The other side of a typed cost that changed after the stock was counted: a balance account, so no profit moves. An income or expense
# account instead is one role here (to confirm with an accountant).
COST_CHANGED_AGAINST = "opening_equity"

KINDS = {"adjustment_in": "زيادة جرد", "adjustment_out": "نقص جرد", "damage": "بضاعة تالفة",
         "opening_stock": "رصيد افتتاحي للمخزون"}
# Goods received after a count that already had them go out again (inventory/transfers): off what it was posted to.
COUNTED = {"transfer_first_count": "opening_equity", "transfer_counted": "other_income", "transfer_lost": "transfer_loss"}
CREDIT_ROLE = {"adjustment_in": "other_income", "opening_stock": "opening_equity"}


def _written_off(mv) -> str:
    """What a write-off is posted to. A first count that found less than was recorded puts the opening stock right."""
    return "opening_equity" if mv.first_count else COUNTED.get(mv.ref_type, "inventory_loss")


async def on_stock_adjusted(db: AsyncSession, *, movements, user_id=None, **_) -> None:
    """One entry for movements made together in one branch, a line pair per kind; its source is the first
    of them that it values."""
    posted, values = [], {}
    for mv in movements:
        kind = str(mv.movement_type).split(".")[-1]
        value = (Decimal(str(mv.qty or 0)) * Decimal(str(mv.unit_cost or 0))).quantize(Decimal("0.01"), ROUND_HALF_UP)
        if kind in KINDS and value > 0:
            posted.append((mv, kind, value))
    if not posted:
        return
    tid = tenant_of(posted[0][0])
    against = {mv.id: CREDIT_ROLE.get(kind) or _written_off(mv) for mv, kind, _ in posted}
    at_opening = [p for p in posted if against[p[0].id] == "opening_equity"]
    if at_opening and await opening_entry(db, tid) is None:
        posted = [p for p in posted if p not in at_opening]
        if not posted:
            return
    for mv, kind, value in posted:
        key = kind, against[mv.id]
        values[key] = values.get(key, Decimal("0")) + value
    inventory, lines = await role(db, tid, "inventory"), []
    for (kind, name), value in values.items():
        other = await role(db, tid, name)
        lines += [dr(inventory, value), cr(other, value)] if kind in CREDIT_ROLE else [dr(other, value), cr(inventory, value)]
    first, notes = posted[0][0], {mv.note for mv, _, _ in posted}
    memo = [" + ".join(dict.fromkeys(KINDS["opening_stock" if name == "opening_equity" else kind] for kind, name in values)), *(n for n in notes if n and len(notes) == 1)]
    if len(posted) > 1:
        memo.append(f"عدد الأصناف: {len(posted)}")
    await post(db, tid, "stock_movement", first.id, "adjust", today(), lines, memo=" — ".join(memo),
               warehouse_id=first.warehouse_id, user_id=user_id or first.created_by)


async def on_sold_cost_changed(db: AsyncSession, *, movements, user_id=None, **_) -> None:
    tid = tenant_of(movements[0])
    cogs, inventory = await role(db, tid, "cogs"), await role(db, tid, "inventory")
    for mv in movements:
        change = Decimal(str(mv.sold_cost_change))
        lines = [dr(cogs, change), cr(inventory, change)] if change > 0 else [dr(inventory, -change), cr(cogs, -change)]
        await post(db, tid, "sold_cost", mv.id, "confirm", today(), lines, memo="فرق تكلفة بضاعة اتباعت قبل ما تدخل المخزون",
                   warehouse_id=mv.warehouse_id, user_id=user_id or mv.created_by)


async def on_cost_rounded(db: AsyncSession, *, night_id, rows, user_id=None, **_) -> None:
    tid = tenant_of(rows[0])
    if await opening_entry(db, tid) is None:
        return  # it takes the stock in at what it is worth
    cogs, inventory = await role(db, tid, "cogs"), await role(db, tid, "inventory")
    lines = []
    for r in rows:
        amount, by = Decimal(str(r.amount)), {"warehouse_id": r.warehouse_id}
        lines += [dr(cogs, amount, **by), cr(inventory, amount, **by)] if amount > 0 else [dr(inventory, -amount, **by), cr(cogs, -amount, **by)]
    await post(db, tid, "cost_rounding", night_id, "confirm", today(), lines, memo="فروق تقريب تكلفة البضاعة", user_id=user_id)


async def on_cost_found(db: AsyncSession, *, costs, movements, on_hand, user_id=None, at=None, source=None, **_) -> None:
    """Products that moved without a cost got one: one entry, dated today, brings the ledger to where it would
    be had the cost been known. Per branch, at that cost:
        Dr  inventory: what is on hand, and what left for a record that has no invoice yet (reports.goods_out)
        Dr  cost of goods sold: what was sold, less what came back, on invoices the ledger has
        Dr  inventory shortage and damage, goods lost in transfer / Cr other income: what was written off or up since the books began
        Cr  opening balance equity: all of that, which is what was there without a cost
    Before the ledger's opening entry the sales and write-offs come out of inventory instead: that entry
    takes the stock in at its new cost. Its source is one of the movements (event 'cost').
    `at`: found then, and entered now (posting/later.py): what was sold since had its cost, and went out of inventory with it."""
    tid = tenant_of()
    opened = await opening_entry(db, tid)
    then = {"t": tid, "at": at, "opened": opened and opened.created_at}
    kept_since = await db.scalar(text("SELECT MIN(created_at) FROM acc_accounts WHERE tenant_id = :t"), {"t": tid})
    # Its document is in the books, or will be when the days accounting was off are posted (services/gap.py).
    booked = ("(COALESCE(s.received_at, s.created_at) > CAST(:opened AS timestamptz) OR EXISTS (SELECT 1 FROM acc_entries e "
              "WHERE e.tenant_id = :t AND e.source_type IN ('sale', 'sale_return') AND e.source_id = s.id))")
    since = "(COALESCE(s.received_at, s.created_at) > CAST(:at AS timestamptz))"
    invoiced = dict((await db.execute(text(f"SELECT s.id, {booked} FROM sales s WHERE s.tenant_id = :t AND s.id = ANY(:ids) AND {since} IS NOT TRUE"),
                                      {**then, "ids": list({m.sale_id for m in movements if m.sale_id})})).tuples().all())
    orders = {o.id: o for o in (await db.execute(text(
        f"SELECT o.id, o.status = 'completed' AND NOT EXISTS (SELECT 1 FROM sales s WHERE s.tenant_id = :t AND s.order_id = o.id AND {since}) AS completed, "
        f"EXISTS (SELECT 1 FROM sales s WHERE s.tenant_id = :t AND s.order_id = o.id AND {since} IS NOT TRUE AND {booked} AND (s.status::text = 'confirmed' "
        "OR EXISTS (SELECT 1 FROM audit_log a WHERE a.tenant_id = :t AND a.entity_type = 'sale' AND a.action_type = 'cancel' AND a.entity_id = s.id "
        "AND a.created_at > CAST(:at AS timestamptz)))) AS posted FROM storefront_orders o WHERE o.tenant_id = :t AND o.id = ANY(:ids)"),
        {**then, "ids": list({m.ref_id for m in movements if m.ref_type in AHEAD})}))}
    sums: dict[tuple, Decimal] = {}

    def add(name: str, branch, amount: Decimal) -> None:
        sums[branch, name] = sums.get((branch, name), Decimal("0")) + amount

    for m in movements:
        value = Decimal(str(m.qty)) * Decimal(str(costs[m.product_id]))
        later = opened is not None and m.created_at > opened.created_at
        # Not the opening stock taken in with an uncounted sale, though it carries the invoice's id too.
        if m.kind in ("sale", "return_in"):
            out = value if m.kind == "sale" else -value
            order = orders.get(m.ref_id) if m.ref_type in AHEAD else None
            if m.sale_id in invoiced and (invoiced[m.sale_id] or later) or (order and order.posted):
                add("cogs", m.warehouse_id, out)
            elif opened is not None and m.ref_type in AHEAD and m.sale_id not in invoiced and not (order and order.completed):
                add("inventory", m.warehouse_id, out)
        elif kept_since is None or m.created_at < kept_since:
            continue
        elif m.kind in ("adjustment_out", "damage"):
            if (name := _written_off(m)) != "opening_equity":
                add(name, m.warehouse_id, value)
        elif m.kind == "adjustment_in":
            add("other_income", m.warehouse_id, -value)
    if opened is not None:
        for b in on_hand:
            add("inventory", b.warehouse_id, Decimal(str(b.qty)) * Decimal(str(costs[b.product_id])))
    lines, against = [], "opening_equity" if opened is not None else "inventory"
    for branch in sorted({b for b, _ in sums}, key=str):
        left = Decimal("0")
        for name in ("inventory", "cogs", "inventory_loss", "transfer_loss", "other_income"):
            amount = sums.get((branch, name), Decimal("0")).quantize(Decimal("0.01"))
            left -= amount
            lines.append(_line(await role(db, tid, name), amount, branch))
        lines.append(_line(await role(db, tid, against), left, branch))
    names = (await db.execute(text("SELECT name FROM products WHERE tenant_id = :t AND id = ANY(:ids)"), {"t": tid, "ids": list(costs)})).scalars().all()
    await post(db, tid, "stock_movement", source or min(m.id for m in movements), "cost", today(), lines,
               memo="أول تكلفة لبضاعة اتحركت من غيرها — " + (names[0] if len(names) == 1 else f"عدد الأصناف: {len(names)}"), user_id=user_id)


def _line(account, amount: Decimal, branch):
    return (dr if amount >= 0 else cr)(account, abs(amount), warehouse_id=branch)


async def first_cost_shares(db: AsyncSession, tid, movement_ids) -> list:
    """What each of these movements has in the entry of its product's first cost (on_cost_found), which holds everything the product
    did without one and can't be reversed for one of them. `opened`: the movement came after the opening entry in force then.
    One found since the opening entry has it, or will when the days accounting was off are posted."""
    opened = await opening_entry(db, tid)
    return (await db.execute(text("""
        SELECT m.id, m.warehouse_id, m.movement_type::text AS kind, m.qty * m.unit_cost AS value, m.cost_found_at,
               EXISTS (SELECT 1 FROM acc_entries o WHERE o.tenant_id = :t AND o.source_type = 'opening' AND o.event = 'opening' AND o.created_at < m.created_at
                       AND NOT EXISTS (SELECT 1 FROM acc_entries r WHERE r.reverses_id = o.id AND r.created_at < m.cost_found_at)) AS opened
          FROM stock_movements m
         WHERE m.tenant_id = :t AND m.id = ANY(:ids) AND (m.cost_found_at > CAST(:opened AS timestamptz) OR EXISTS (
               SELECT 1 FROM acc_entries c WHERE c.tenant_id = :t AND c.source_type = 'stock_movement' AND c.event = 'cost' AND c.created_at = m.cost_found_at))
         ORDER BY m.id"""), {"t": tid, "ids": list(movement_ids), "opened": opened and opened.created_at})).all()


async def on_cost_changed(db: AsyncSession, *, changes, user_id=None, **_) -> None:
    """`changes`: product_cost_changes rows. What was sold keeps its cost, so the profit doesn't change. Before the opening entry there is
    nothing to correct: it takes the stock in at its cost of then."""
    tid = tenant_of(changes[0])
    if await opening_entry(db, tid) is None:
        return
    inventory, against = await role(db, tid, "inventory"), await role(db, tid, COST_CHANGED_AGAINST)
    names = dict((await db.execute(text("SELECT id, name FROM products WHERE tenant_id = :t AND id = ANY(:ids)"),
                                   {"t": tid, "ids": list({c.product_id for c in changes})})).all())
    for save in dict.fromkeys(c.change_id for c in changes):
        rows = [c for c in changes if c.change_id == save]
        lines = [line for c in rows for line in (_line(inventory, c.value_change, c.warehouse_id), _line(against, -c.value_change, c.warehouse_id))]
        await post(db, tid, "cost_change", save, "confirm", today(), lines, user_id=user_id or rows[0].changed_by,
                   memo=f"تغيير تكلفة صنف — {names.get(rows[0].product_id, '')}: من {_plain(rows[0].cost_before)} لـ {_plain(rows[0].cost_after)}")


def _plain(cost) -> str:
    return f"{Decimal(str(cost)).normalize():f}"


async def on_stock_resetting(db: AsyncSession, *, warehouse_id, movement_ids, **_) -> None:
    tid = tenant_of()
    if movement_ids and await db.scalar(text(
            "SELECT 1 FROM acc_entries WHERE tenant_id = :t AND source_type IN ('stock_movement', 'sold_cost') AND source_id = ANY(:ids) "
            # Theirs in the entry of a product's first cost, which may be under another branch's movement.
            "UNION ALL SELECT 1 FROM stock_movements m JOIN acc_entries c ON c.tenant_id = :t AND c.source_type = 'stock_movement' AND c.event = 'cost' "
            "AND c.created_at = m.cost_found_at JOIN acc_lines l ON l.tenant_id = :t AND l.entry_id = c.id AND l.warehouse_id = :w "
            "WHERE m.tenant_id = :t AND m.id = ANY(:ids) LIMIT 1"), {"t": tid, "ids": list(movement_ids), "w": warehouse_id}):
        raise ConflictError("لا يمكن تصفير مخزون هذا المخزن: بعض حركاته مُرحّلة في الدفاتر — "
                            "استخدم تسوية المخزون لتصحيح الكميات")
    if movement_ids and await opening_entry(db, tid) is not None:
        raise ConflictError("لا يمكن تصفير مخزون هذا المخزن بعد القيد الافتتاحي للدفاتر — "
                            "استخدم تسوية المخزون لتصحيح الكميات")
