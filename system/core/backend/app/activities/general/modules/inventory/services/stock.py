import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from types import SimpleNamespace

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BusinessError, ConflictError
from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.inventory.models.stock import MovementType, ProductCostChange, StockMovement
from app.activities.general.modules.inventory.models.stock_balance import StockBalance
from app.activities.general.modules.inventory.models.warehouse_product_status import WarehouseProductStatus
from app.activities.general.modules.inventory.services.small_unit import in_stock, moves, units_of
from app.platform.tenancy.context import bound_tenant_id


async def get_balance(db: AsyncSession, product_id: uuid.UUID, warehouse_id: uuid.UUID, for_update: bool = False) -> Decimal:
    """Get current stock balance — O(1) read from maintained stock_balances table."""
    if for_update:
        # Lock the stock_balances row for update (creates row if not exists)
        result = await db.execute(text("""
            INSERT INTO stock_balances (product_id, warehouse_id, qty)
            VALUES (:pid, :wid, 0)
            ON CONFLICT (product_id, warehouse_id) DO NOTHING
            RETURNING qty
        """), {"pid": product_id, "wid": warehouse_id})
        row = result.fetchone()
        if row:
            return row.qty
        # Fallback: row was just created by another transaction
        result = await db.execute(
            select(StockBalance.qty).where(
                StockBalance.product_id == product_id,
                StockBalance.warehouse_id == warehouse_id,
            ).with_for_update()
        )
        return result.scalar_one_or_none() or Decimal("0")
    else:
        # Simple read from maintained table
        result = await db.execute(
            select(StockBalance.qty).where(
                StockBalance.product_id == product_id,
                StockBalance.warehouse_id == warehouse_id,
            )
        )
        return result.scalar_one_or_none() or Decimal("0")


async def _update_stock_balance(db: AsyncSession, product_id: uuid.UUID, warehouse_id: uuid.UUID, delta: Decimal):
    """Atomically update stock_balances by delta (can be positive or negative). Never clamped: the
    balance is always the sum of the movements (an out-movement is checked before, see
    _check_available)."""
    await db.execute(text("""
        INSERT INTO stock_balances (product_id, warehouse_id, qty, updated_at)
        VALUES (:pid, :wid, :delta, now())
        ON CONFLICT (product_id, warehouse_id) DO UPDATE SET
            qty = stock_balances.qty + :delta,
            updated_at = now()
    """), {"pid": product_id, "wid": warehouse_id, "delta": delta})


IN_TYPES = ("opening_stock", "purchase", "return_in", "adjustment_in", "transfer_in")
OUT_TYPES = ("sale", "damage", "adjustment_out", "transfer_out", "return_out")


def _qty_text(q) -> str:
    return f"{Decimal(str(q)).normalize():f}"


# ── What a branch knows of a product's stock (v177) ─────────────────────────────────────────────
# A service (`products.kind`) has none. A product is counted per branch: its warehouse_product_status row
# says 'tracked' and its balance there is known, zero included. Anywhere else it is "not counted yet": it
# sells freely and no quantity is claimed for it. `products.stock_status` follows: 'tracked' once a branch
# has counted it. SQL that adds up stock reads COUNTED_BALANCES (binding `:tid`), never stock_balances alone.
SERVICE = "service"
COUNTED_BALANCES = """(SELECT sb.* FROM stock_balances sb JOIN warehouse_product_status st
               ON st.product_id = sb.product_id AND st.warehouse_id = sb.warehouse_id AND st.status = 'tracked'
             WHERE sb.tenant_id = :tid AND st.tenant_id = :tid)"""
# What stock is valued by, as the ledger values it (accounting/services/reports.py HELD): also what is recorded
# above zero where the branch hasn't counted the product, goods it bought or received after selling some. That is
# no quantity to show (`counted` false): the shelf may hold more.
VALUED_BALANCES = """(SELECT sb.product_id, sb.warehouse_id, sb.qty, st.product_id IS NOT NULL AS counted
              FROM stock_balances sb LEFT JOIN warehouse_product_status st ON st.tenant_id = :tid
               AND st.product_id = sb.product_id AND st.warehouse_id = sb.warehouse_id AND st.status = 'tracked'
             WHERE sb.tenant_id = :tid AND (st.product_id IS NOT NULL OR sb.qty > 0))"""


# ── On the way between two branches (transfers/) ────────────────────────────────────────────────
# Goods that were sent and haven't arrived are in no branch's balance and still the company's: whatever
# values its stock, or works out an average cost, adds them. Where a branch is named, it is the one that sent
# them, as the ledger posts nothing for a transfer. Binds `:tid`.
ON_THE_WAY = """(SELECT l.tenant_id, l.transfer_id, l.product_id, x.from_warehouse_id AS warehouse_id,
                    l.sent - l.arrived - l.back - l.lost AS qty
               FROM stock_transfer_lines l JOIN stock_transfers x ON x.id = l.transfer_id
              WHERE l.tenant_id = :tid AND x.tenant_id = :tid AND l.sent > l.arrived + l.back + l.lost)"""


async def _owned(db: AsyncSession, product_id: uuid.UUID) -> Decimal:
    """What the workspace has of a product: on its branches' shelves and on the way. One statement, so goods
    being sent at this moment are seen in one place or the other."""
    return Decimal(str(await db.scalar(text(
        "SELECT COALESCE((SELECT SUM(qty) FROM stock_balances WHERE tenant_id = :tid AND product_id = :pid), 0) "
        f"+ COALESCE((SELECT SUM(qty) FROM {ON_THE_WAY} w WHERE tenant_id = :tid AND product_id = :pid), 0)"),
        {"tid": bound_tenant_id(), "pid": product_id})))


async def branch_state(db: AsyncSession, product_id: uuid.UUID, warehouse_id: uuid.UUID):
    """(name, kind, never_count, per_unit, counted, known_since, counted_at) of a product in a branch: `known_since`
    is when its balance there became known, `counted_at` its last count."""
    return (await db.execute(text("""
        SELECT p.name, p.kind, p.never_count, p.per_unit, COALESCE(s.status = 'tracked', false) AS counted, s.known_since, s.counted_at
          FROM products p LEFT JOIN warehouse_product_status s ON s.product_id = p.id AND s.warehouse_id = :w
         WHERE p.id = :p"""), {"p": product_id, "w": warehouse_id})).one_or_none()


async def is_service(db: AsyncSession, product_id: uuid.UUID) -> bool:
    return await db.scalar(text("SELECT kind FROM products WHERE id = :id"), {"id": product_id}) == SERVICE


async def is_counted(db: AsyncSession, product_id: uuid.UUID, warehouse_id: uuid.UUID) -> bool:
    here = await branch_state(db, product_id, warehouse_id)
    return here is not None and here.counted


async def not_for_sale(db: AsyncSession, product_ids: list[uuid.UUID] | None = None, warehouse_id: uuid.UUID | None = None,
                       activity_id: str | None = None) -> dict[tuple[uuid.UUID, uuid.UUID], dict[str, Decimal]] | None:
    """What the balances count and can't be sold: {(product, branch): {"expired": 3, "held": 0, "needs_date": 0}}. An activity that
    keeps batches answers (the hook `inventory.not_for_sale`), and there nobody sells past what they hold. None
    elsewhere."""
    from app.framework.hooks import emit

    answers = await emit("inventory.not_for_sale", db, activity_id=activity_id, product_ids=product_ids, warehouse_id=warehouse_id)
    return answers[0] if answers else None


async def sold_undated(db: AsyncSession, product_ids: list[uuid.UUID] | None = None, warehouse_id: uuid.UUID | None = None,
                       activity_id: str | None = None) -> dict[tuple[uuid.UUID, uuid.UUID], Decimal]:
    """How much of what can be sold has no expiry date, where dates are kept (the hook `inventory.sold_undated`)."""
    from app.framework.hooks import emit

    answers = await emit("inventory.sold_undated", db, activity_id=activity_id, product_ids=product_ids, warehouse_id=warehouse_id)
    return answers[0] if answers else {}


async def for_sale_words(db: AsyncSession, product_id: uuid.UUID, warehouse_id: uuid.UUID, balance: Decimal) -> str:
    """What can be sold of a balance: «المتاح 8 علب، و3 علب صلاحيتها منتهية»."""
    from app.framework.units import stock_words

    cut = (await not_for_sale(db, [product_id], warehouse_id) or {}).get((product_id, warehouse_id), {})
    unit = await db.scalar(text("SELECT unit FROM products WHERE id = :p"), {"p": product_id})
    return stock_words(balance - sum(cut.values()), unit or "", cut)


async def mark_known(db: AsyncSession, product_id: uuid.UUID, warehouse_ids: list[uuid.UUID]) -> None:
    """The product's balance is known in these branches from now on."""
    await db.execute(text("""
        INSERT INTO warehouse_product_status (warehouse_id, product_id, status, known_since)
        SELECT w, :p, 'tracked', now() FROM unnest(CAST(:ws AS uuid[])) AS w
        ON CONFLICT (warehouse_id, product_id) DO UPDATE SET status = 'tracked', known_since = now()
         WHERE warehouse_product_status.status <> 'tracked'"""), {"p": product_id, "ws": list(warehouse_ids)})
    await db.execute(text("UPDATE products SET stock_status = 'tracked', never_count = false "
                          "WHERE id = :p AND (stock_status <> 'tracked' OR never_count)"), {"p": product_id})


async def forget(db: AsyncSession, product_id: uuid.UUID) -> None:
    """No branch claims a quantity of the product any more. What is recorded stays, and sales use it up."""
    await db.execute(text("UPDATE warehouse_product_status SET status = 'untracked', known_since = NULL, counted_at = NULL "
                          "WHERE tenant_id = :t AND product_id = :p AND status = 'tracked'"), {"t": bound_tenant_id(), "p": product_id})
    await db.execute(text("UPDATE products SET stock_status = 'untracked' WHERE id = :p"), {"p": product_id})


async def _arrived(db: AsyncSession, mv: StockMovement, kind: str, here) -> None:
    """Stock came into a branch that hadn't counted the product. Entered as its stock, the balance is
    known. Bought or transferred, it is known only where the product never moved before: a branch that
    sold it uncounted has more on its shelves than what arrived. Bought as the product's first movement
    ever, it is known everywhere: zero in the other branches. A return says nothing."""
    branches = [mv.warehouse_id]
    if kind in ("purchase", "transfer_in"):
        if here.never_count:
            return
        moved = (await db.execute(text("SELECT DISTINCT warehouse_id FROM stock_movements WHERE tenant_id = :t AND product_id = :p AND id <> :m"),
                                  {"t": bound_tenant_id(), "p": mv.product_id, "m": mv.id})).scalars().all()
        if mv.warehouse_id in moved:
            return
        if kind == "purchase" and not moved:
            branches = (await db.execute(text("SELECT id FROM warehouses WHERE tenant_id = :t"),
                                         {"t": bound_tenant_id()})).scalars().all()
    elif kind not in (OPENING_TYPE, "adjustment_in"):
        return
    await mark_known(db, mv.product_id, branches)


def missed_by_count(here, happened_at) -> MovementType | None:
    """How goods that left at `happened_at` are taken in first, when the branch's number was set after
    that without them (a sale made offline, sent later): as opening stock when nothing was known yet, as
    found stock when a later count had written them off. None: the number includes them."""
    if happened_at is None or not here.counted:
        return None
    if here.known_since is not None and happened_at < here.known_since:
        return MovementType.opening_stock
    if here.counted_at is not None and happened_at < here.counted_at:
        return MovementType.adjustment_in
    return None


async def negative_stock_allowed(db: AsyncSession) -> bool:
    """Whether the workspace lets stock go below zero: the inventory setting
    `prevent_negative_stock` (on by default) switched off."""
    from app.framework.loader import registry

    try:
        value = (await registry.get_settings(db, "inventory"))["values"].get("prevent_negative_stock", True)
    except KeyError:
        return False
    return str(value).strip().lower() in ("false", "0", "no", "off")


async def _check_available(db: AsyncSession, here, balance: Decimal, qty, allow_negative: bool) -> None:
    """Refuse counted stock that doesn't cover what leaves, unless the caller allows it (a document that
    decided so) or the workspace allows negative stock."""
    qty = Decimal(str(qty))
    if balance >= qty or allow_negative or await negative_stock_allowed(db):
        return
    raise BusinessError(f"الرصيد غير كافٍ من «{here.name}» في هذا المخزن: المتاح {_qty_text(balance)} والمطلوب {_qty_text(qty)}")


async def check_transfer(db: AsyncSession, product_id, warehouse_id, qty, warehouse_name: str) -> None:
    """What a branch sends must be there, whatever the negative-stock setting (the balance row is locked)."""
    here = await branch_state(db, product_id, warehouse_id)
    if here.kind == SERVICE:
        raise BusinessError(no_stock(here.name))
    balance = await get_balance(db, product_id, warehouse_id, for_update=True)
    if balance >= qty:
        return
    if not here.counted:
        raise BusinessError(f"«{here.name}» لسه ما اتجردش في «{warehouse_name}»، فمش معروف فيه كام. اجرده هناك الأول وبعدين حوّل منه.")
    raise BusinessError(f"الرصيد غير كافٍ من «{here.name}» في المخزن «{warehouse_name}»: "
                        f"المتاح {_qty_text(balance)} والمطلوب {_qty_text(qty)}")


def no_stock(name: str) -> str:
    return f"«{name}» خدمة، ومالهاش مخزون"


def is_inbound(movement_type) -> bool:
    return str(movement_type).split(".")[-1] in IN_TYPES


# Inbound movements whose cost changes the average (ADR-014 D5). A transfer only moves stock between
# branches; the average is kept for the whole workspace.
COSTED_IN_TYPES = ("opening_stock", "purchase", "return_in", "adjustment_in")
# Outbound stock that leaves at the cost it came in at, not at the average: goods sent back to a
# supplier. The average is recalculated without them.
COSTED_OUT_TYPES = ("return_out",)
_AVG_PLACES = Decimal("0.0001")
# An average of 0 is "no cost yet", all over the app. When everything held came for nothing it is this instead: worth nothing to the
# piastre, however many there are, and never printed.
FREE = Decimal("0.00000001")
_CENT = Decimal("0.01")
# Movements that change the stock's value without a document of their own (announced as stock.adjusted).
ADJUSTMENT_TYPES = ("adjustment_in", "adjustment_out", "damage")
# What may be entered by hand (POST /stock/movements, /stock/adjustment/bulk). Opening stock needs its
# own permission; purchases, sales, returns and transfers only come from their documents.
HAND_TYPES = ADJUSTMENT_TYPES
OPENING_TYPE = "opening_stock"
PIECES = {"عدد", "قطعة", "قطعه", "حبة", "وحدة"}  # units there is no half of
UNCOUNTED_NOTE = "خرج من غير ما يكون محسوب في الجرد"
# The number of the stocktake a movement `sm` came from (approving it, or adding a count that came late), so a
# screen says its note in the reader's language. None: the note is what someone typed.
STOCKTAKE_NUMBER = """COALESCE(
    (SELECT s.number FROM stocktakes s WHERE sm.ref_type = 'stocktake' AND s.tenant_id = sm.tenant_id AND s.id = sm.ref_id),
    (SELECT s.number FROM stocktake_late_decisions d JOIN stocktakes s ON s.id = d.stocktake_id AND s.tenant_id = d.tenant_id
      WHERE sm.ref_type = 'stocktake_late' AND d.tenant_id = sm.tenant_id AND d.id = sm.ref_id)) AS stocktake_number"""
# The same for a transfer: its number (inventory/transfers), or its order's, for one made before transfers had their own record.
TRANSFER_NUMBER = """CASE WHEN sm.ref_type IN ('dispatch', 'dispatch_cancel', 'transfer_back', 'transfer_lost', 'transfer_first_count', 'transfer_counted') THEN COALESCE(
    (SELECT t.number FROM stock_transfers t WHERE t.tenant_id = sm.tenant_id AND t.id = sm.ref_id),
    (SELECT a.doc_number FROM archived_documents a WHERE a.tenant_id = sm.tenant_id AND a.ref_id = sm.ref_id AND a.doc_type::text = 'dispatch_order' LIMIT 1)) END AS transfer_number"""


def _booked(qty, cost) -> Decimal:
    """What the books and the documents take for `qty` at `cost`: to the piastre, rounded as the database rounds."""
    return (Decimal(str(qty)) * cost).quantize(_CENT, ROUND_HALF_UP)


def _rounding(booked: Decimal, worth: Decimal, pieces: Decimal) -> Decimal | None:
    """What rounding left of a change in the stock: the amount recorded for it, less what it changed in quantity × average
    (cost_rounding.py). More than half a piastre a piece isn't rounding, and stays for the reconciliation to show."""
    left = booked - worth
    return left if left and abs(left) <= (abs(pieces) + 4) * Decimal("0.0051") else None


def _kept(avg: Decimal) -> Decimal:
    """A known average as products.avg_cost holds it: to four places, which the column itself doesn't see to, or FREE."""
    return max(avg, Decimal("0")).quantize(_AVG_PLACES) or FREE


def _average_with(on_hand: Decimal, avg: Decimal, qty, cost: Decimal) -> Decimal:
    """products.avg_cost once `qty` came in at `cost`. While more was sold than came in, what is missing keeps the cost it was sold at."""
    qty = Decimal(str(qty))
    if on_hand <= 0 or avg == 0:
        return _kept(avg if avg and on_hand + qty < 0 else cost)
    return _kept((on_hand * avg + qty * cost) / (on_hand + qty))


@dataclass
class SoldBefore:
    """Pieces that were sold before the goods they came with, at the average of then: `change` is what they cost more (less, when
    negative) once their price is known. It goes to the cost of goods sold that day, so the stock left is worth what the ledger's
    inventory account holds (`stock.sold_cost_changed`)."""
    pieces: Decimal
    change: Decimal


def _sold_before(on_hand: Decimal, avg: Decimal, qty, cost: Decimal) -> SoldBefore | None:
    """Of `qty` that comes in at `cost`."""
    pieces = min(Decimal(str(qty)), -on_hand)
    return SoldBefore(pieces, (pieces * (cost - avg)).quantize(_CENT)) if pieces > 0 and avg > 0 else None


def _came_in(on_hand: Decimal, avg: Decimal, qty: Decimal, cost: Decimal, value: Decimal | None = None) -> tuple[Decimal, dict]:
    """The average once `qty` came in at `cost`, and its movement's columns (_movement_cost says what `value` is)."""
    new_avg, sold_before = _average_with(on_hand, avg, qty, cost), _sold_before(on_hand, avg, qty, cost)
    booked = (_booked(qty, cost) if value is None else value) - (sold_before.change if sold_before else 0)
    return new_avg, {"unit_cost": cost, **_priced(sold_before),
                     "cost_rounding": _rounding(booked, (on_hand + qty) * new_avg - on_hand * (avg or cost), abs(on_hand) + qty)}


def _at_average(qty: Decimal, avg: Decimal, inbound: bool) -> dict:
    """The columns of a movement that takes the average it finds, and leaves it."""
    unit, sign = avg.quantize(_CENT), 1 if inbound else -1
    return {"unit_cost": unit, "cost_rounding": _rounding(sign * _booked(qty, unit), sign * qty * avg, qty)}


async def _sent_back(db: AsyncSession, product_id, purchase_id, on_hand: Decimal, avg: Decimal, qty: Decimal, cost: Decimal) -> tuple[Decimal, SoldBefore | None]:
    """(the average, what changes in the cost of what was sold) once `qty` of a purchase goes back at `cost`, the price it came in at. What is left is worth
    the rest. When nothing is left, the rest is what the pieces sold had cost. Below zero, pieces that had been covered by this
    purchase are missing again, at the cost they were sold at."""
    left, rest = on_hand - qty, on_hand * avg - qty * cost
    if avg <= 0:
        return avg, None
    if left > 0:  # sent back for more than what is here is worth: the pieces sold had cost less
        return (rest / left, None) if rest >= 0 else (Decimal("0"), SoldBefore(Decimal("0"), rest.quantize(_CENT)))
    had = (await db.execute(text("SELECT COALESCE(SUM(already_sold), 0) AS pieces, COALESCE(SUM(sold_cost_change), 0) AS change FROM stock_movements "
                                 "WHERE tenant_id = :t AND purchase_id = :po AND product_id = :p AND already_sold <> 0"),
                            {"t": bound_tenant_id(), "po": purchase_id, "p": product_id})).one()
    pieces = min(had.pieces, qty, -left)
    if pieces > 0:
        avg += had.change * pieces / had.pieces / left
    change = (rest - left * avg).quantize(_CENT)
    return avg, SoldBefore(-pieces, change) if pieces > 0 or change else None


async def first_costs(db: AsyncSession, costs: dict[uuid.UUID, Decimal], user_id=None) -> None:
    """The cost of products that had none, typed or bought at: what moved before without one takes it now,
    as if it had been known. The movements are set here; `product.cost_found` tells the modules that keep a
    cost of their own (the ledger, invoices, website orders). For products valued at 0 until now, before the
    stock that brings the cost is recorded; each movement is corrected once."""
    ids = {"t": bound_tenant_id(), "ids": sorted(costs, key=str)}
    on_hand = await lock_held(db, ids["ids"])  # so a sale being made at no cost ends before this reads the movements
    movements = (await db.execute(text("""
        UPDATE stock_movements m SET unit_cost = v.cost, cost_found_at = now()
          FROM unnest(CAST(:ids AS uuid[]), CAST(:costs AS numeric[])) AS v(id, cost)
         WHERE m.tenant_id = :t AND m.product_id = v.id AND COALESCE(m.unit_cost, 0) = 0
        RETURNING m.id, m.product_id, m.warehouse_id, m.movement_type::text AS kind, m.qty, m.sale_id, m.ref_type, m.ref_id, m.first_count, m.created_at"""),
        {**ids, "costs": [costs[i] for i in ids["ids"]]})).all()
    moved = {m.product_id: costs[m.product_id] for m in movements}
    changes = await _keep_changes(db, {p: (Decimal("0"), cost) for p, cost in costs.items()}, on_hand, user_id)
    # A product whose cost was taken off meanwhile may have no movement without one: only what is held changes.
    await _say_changed(db, [c for c in changes if c.product_id not in moved], user_id)
    if not moved:
        return
    await db.execute(text("UPDATE products p SET avg_cost = v.cost FROM unnest(CAST(:ids AS uuid[]), CAST(:costs AS numeric[])) AS v(id, cost) "
                          "WHERE p.tenant_id = :t AND p.id = v.id"), {"t": ids["t"], "ids": list(moved), "costs": [_kept(Decimal(str(c))) for c in moved.values()]})
    from app.framework.events import notify

    await notify("product.cost_found", db, costs=moved, movements=movements, on_hand=[b for b in on_hand if b.product_id in moved], user_id=user_id)


async def lock_held(db: AsyncSession, product_ids) -> list:
    """What each branch holds of these products, on its shelves and on the way to another, as the value of the stock counts it. The
    products are locked, then their balances in every branch, as a receipt takes them, then their money (lock_values): a sale being
    made ends before this reads, and the next one waits and finds the new cost."""
    ids = {"tid": bound_tenant_id(), "ids": sorted(product_ids, key=str)}
    await db.execute(text("SELECT 1 FROM products WHERE tenant_id = :tid AND id = ANY(:ids) ORDER BY id FOR NO KEY UPDATE"), ids)
    await db.execute(text("SELECT 1 FROM stock_balances WHERE tenant_id = :tid AND product_id = ANY(:ids) ORDER BY product_id, warehouse_id FOR UPDATE"), ids)
    await lock_values(db, ids["ids"])
    return (await db.execute(text(
        "SELECT product_id, warehouse_id, SUM(qty) AS qty FROM (SELECT product_id, warehouse_id, qty FROM stock_balances WHERE tenant_id = :tid "
        f"UNION ALL SELECT product_id, warehouse_id, qty FROM {ON_THE_WAY} w WHERE tenant_id = :tid) o WHERE product_id = ANY(:ids) "
        "GROUP BY product_id, warehouse_id ORDER BY product_id, warehouse_id"), ids)).all()


async def type_costs(db: AsyncSession, costs: dict[uuid.UUID, Decimal], user_id=None) -> None:
    """The one way the listed cost (`cost_price`) of a product that is there changes: its page, a file and its undo, a receipt. While it has
    no average, its stock is valued at it: worth more or less from now on, by the change on what is held. What was sold keeps its cost."""
    rows = (await db.execute(text("SELECT id, COALESCE(avg_cost, 0) AS avg, COALESCE(cost_price, 0) AS typed FROM products "
                                  "WHERE tenant_id = :t AND id = ANY(:ids) ORDER BY id FOR NO KEY UPDATE"),
                             {"t": bound_tenant_id(), "ids": list(costs)})).all()
    new = {r.id: Decimal(str(costs[r.id])).quantize(_CENT) for r in rows}
    changed = {r.id: (Decimal(str(r.typed)), new[r.id]) for r in rows if r.typed != new[r.id]}
    if not changed:
        return
    await db.execute(text("UPDATE products p SET cost_price = v.cost FROM unnest(CAST(:ids AS uuid[]), CAST(:costs AS numeric[])) AS v(id, cost) "
                          "WHERE p.tenant_id = :t AND p.id = v.id"),
                     {"t": bound_tenant_id(), "ids": list(changed), "costs": [after for _, after in changed.values()]})
    valued = {r.id: changed[r.id] for r in rows if r.id in changed and not r.avg}
    if first := {p: after for p, (before, after) in valued.items() if not before}:
        await first_costs(db, first, user_id)
    if rest := {p: cost for p, cost in valued.items() if p not in first}:
        await _say_changed(db, await _keep_changes(db, rest, await lock_held(db, rest), user_id), user_id)


async def value_at_typed(db: AsyncSession, product_ids, user_id=None) -> None:
    """An import that gave these products their average is undone, with nothing moved since: their stock is valued at the listed cost again."""
    held = await lock_held(db, product_ids)
    ids = {"t": bound_tenant_id(), "ids": list(product_ids)}
    rows = (await db.execute(text("SELECT id, avg_cost, cost_price FROM products WHERE tenant_id = :t AND id = ANY(:ids) AND avg_cost > 0"), ids)).all()
    await db.execute(text("UPDATE products SET avg_cost = 0 WHERE tenant_id = :t AND id = ANY(:ids)"), ids)
    changes = await _keep_changes(db, {r.id: (Decimal(str(r.avg_cost)), Decimal(str(r.cost_price or 0))) for r in rows}, held, user_id)
    await _say_changed(db, changes, user_id)


async def cost_today(db: AsyncSession, product_id) -> Decimal | None:
    """What a piece costs, to the piastre, for goods that come in before their price is known. None: the product has no cost yet."""
    row = (await db.execute(text("SELECT avg_cost, cost_price FROM products WHERE id = :pid FOR NO KEY UPDATE"), {"pid": product_id})).one()
    return next((c for c in (Decimal(str(v or 0)).quantize(_CENT) for v in row) if c), None)


@dataclass
class PriceKnown:
    """`held`: what the goods were worth until now, `first`: through their product's first cost, found since they came. `sold`: what those
    of them that were sold cost more (less, when negative)."""
    held: Decimal
    first: bool
    sold: Decimal


async def price_known(db: AsyncSession, *, purchase_id, product_id, received_at, qty: Decimal, value: Decimal, change_id, user_id=None) -> PriceKnown:
    """Goods that came in at cost_today got their price: `value`, for the `qty` that didn't go back since. What is left of them (what came first
    is sold first: what is held, less all that came after them) moves the average, the rest was sold. Its place in the average's history is a product_cost_changes row, `change_id`."""
    on_hand = sum((Decimal(str(h.qty)) for h in await lock_held(db, [product_id])), Decimal("0"))
    cost = (value / qty).quantize(_CENT)
    if cost and not await db.scalar(text("SELECT avg_cost FROM products WHERE id = :pid"), {"pid": product_id}):
        await first_costs(db, {product_id: cost}, user_id)
    came = (await db.execute(text(
        "SELECT m.unit_cost, m.cost_found_at, m.warehouse_id, p.avg_cost FROM stock_movements m JOIN products p ON p.id = m.product_id "
        "WHERE m.tenant_id = :t AND m.purchase_id = :po AND m.product_id = :p AND m.movement_type::text = 'purchase' AND m.created_at = :at"),
        {"t": bound_tenant_id(), "po": purchase_id, "p": product_id, "at": received_at})).one()
    held, avg = (qty * came.unit_cost).quantize(_CENT), Decimal(str(came.avg_cost))
    since = Decimal(str(await db.scalar(text(
        "SELECT COALESCE(SUM(qty), 0) FROM stock_movements WHERE tenant_id = :t AND product_id = :p AND created_at > :at "
        "AND movement_type::text IN ('purchase', 'opening_stock', 'adjustment_in')"), {"t": bound_tenant_id(), "p": product_id, "at": received_at})))
    change, left = value - held, min(max(on_hand - since, Decimal("0")), qty)
    kept = max((change * left / qty).quantize(_CENT), -(max(on_hand, Decimal("0")) * avg).quantize(_CENT))  # never less than nothing
    if kept:
        after = _kept(avg + kept / on_hand)
        await db.execute(text("UPDATE products SET avg_cost = :a WHERE id = :pid"), {"a": after, "pid": product_id})
        db.add(ProductCostChange(change_id=change_id, product_id=product_id, warehouse_id=came.warehouse_id, qty=on_hand, cost_before=avg,
                                 cost_after=after, value_change=kept, cost_rounding=_rounding(kept, on_hand * (after - avg), on_hand), changed_by=user_id))
    return PriceKnown(held, came.cost_found_at is not None, change - kept)


async def _keep_changes(db: AsyncSession, costs: dict[uuid.UUID, tuple[Decimal, Decimal]], held: list, user_id) -> list[ProductCostChange]:
    """These products' stock was worth one cost a piece and is worth another from now: `costs` is (before, after), `held` from
    lock_held. Kept for each branch."""
    saves, changes = {p: uuid.uuid4() for p in costs}, []
    for h in held:
        before, after = costs.get(h.product_id, (Decimal("0"), Decimal("0")))
        qty = Decimal(str(h.qty))
        if value := (qty * after).quantize(_CENT) - (qty * before).quantize(_CENT):
            changes.append(ProductCostChange(change_id=saves[h.product_id], product_id=h.product_id, warehouse_id=h.warehouse_id, qty=h.qty,
                                             cost_before=before, cost_after=after, value_change=value,
                                             cost_rounding=_rounding(value, qty * (after - before), qty), changed_by=user_id))
    db.add_all(changes)
    await db.flush()
    return changes


async def _say_changed(db: AsyncSession, changes: list[ProductCostChange], user_id) -> None:
    from app.framework.events import notify

    if changes:
        await notify("product.cost_changed", db, changes=changes, user_id=user_id)


async def _movement_cost(db: AsyncSession, product_id, movement_type, qty, unit_cost, user_id=None,
                         purchase_id=None, value: Decimal | None = None, *, later: bool = False) -> dict:
    """The cost a movement is recorded at, what it changes in the cost of goods sold before it, and what rounding leaves of it (the movement's
    columns), keeping products.avg_cost (weighted moving average, workspace-wide). `value`: what its document has for all of it, where that
    isn't quantity × cost to the piastre (a price with VAT). Inbound stock with a cost moves the average:
    (old qty × old average + qty × cost) ÷ (old qty + qty). A cost of 0 is one: goods that came for nothing (`unit_cost` None is
    a cost nobody said). Everything else is valued at the average at this moment, whatever the caller sent. The first cost a
    product gets also values what moved without one (first_costs), and what came for nothing beside it. `later`: the average waits for
    the end of its document (settle), which writes these columns."""
    kind = str(movement_type).split(".")[-1]
    cost = Decimal(str(unit_cost)) if unit_cost is not None else None
    costed = kind in COSTED_IN_TYPES and cost is not None
    costed_out = kind in COSTED_OUT_TYPES and cost is not None
    # Only a costed receipt locks the product (outgoing stock already holds its balance row lock;
    # locking the product too would deadlock against a receipt). A return to a supplier locks the
    # products first, before touching any balance, so it takes locks in the same order as a receipt.
    row = (await db.execute(text("SELECT avg_cost, cost_price FROM products WHERE id = :pid"
                                 + (" FOR NO KEY UPDATE" if costed or costed_out else "")), {"pid": product_id})).one_or_none()
    if row is None:
        return {"unit_cost": cost or Decimal("0")}
    qty, avg = Decimal(str(qty)), Decimal(str(row.avg_cost or 0))
    if avg == 0:
        # A product that never had a costed receipt is valued at its listed cost.
        avg = Decimal(str(row.cost_price or 0))
    if costed and later:
        return {"unit_cost": cost}
    if costed:
        if avg == 0 and cost:
            await first_costs(db, {product_id: cost}, user_id)
        elif avg == 0 and await _moved_already(db, [product_id]):
            return {"unit_cost": cost}
        new_avg, columns = _came_in(await _owned(db, product_id), avg, qty, cost, value)
        await db.execute(text("UPDATE products SET avg_cost = :a WHERE id = :pid"), {"a": new_avg, "pid": product_id})
        return columns
    if costed_out:
        on_hand = await _owned(db, product_id)
        new_avg, sold_before = await _sent_back(db, product_id, purchase_id, on_hand, avg, qty, cost)
        if new_avg != avg:
            new_avg = _kept(new_avg)
            await db.execute(text("UPDATE products SET avg_cost = :a WHERE id = :pid"), {"a": new_avg, "pid": product_id})
        booked = (_booked(qty, cost) if value is None else value) + (sold_before.change if sold_before else 0)
        return {"unit_cost": cost, **_priced(sold_before),
                "cost_rounding": _rounding(-booked, (on_hand - qty) * new_avg - on_hand * avg, abs(on_hand) + qty)}
    if kind in ("transfer_in", "transfer_out"):  # nothing is recorded for them, and the shop has as much as before
        return {"unit_cost": avg.quantize(_CENT)}
    return _at_average(qty, avg, is_inbound(kind))


async def _moved_already(db: AsyncSession, product_ids) -> set[uuid.UUID]:
    """Those of these products, none with a cost yet, that moved before: what comes for nothing now waits with it for their first cost."""
    return set((await db.execute(text("SELECT DISTINCT product_id FROM stock_movements WHERE tenant_id = :t AND product_id = ANY(:ids)"),
                                 {"t": bound_tenant_id(), "ids": list(product_ids)})).scalars())


async def apply_movement(db: AsyncSession, *, product_id, warehouse_id, movement_type, qty, unit_cost=None,
                         unit_price=None, created_by=None, ref_id=None, ref_type=None, sale_id=None,
                         purchase_id=None, note=None, lot: dict | None = None,
                         allow_negative: bool = False, happened_at: datetime | None = None,
                         sold_on: date | None = None, waited: bool = False, value: Decimal | None = None,
                         later: "Later | None" = None) -> tuple[StockMovement, list]:
    """The one way stock changes: the movement, its balance, and the inventory variant's rules
    (batches: a pharmacy receives stock into a batch and takes it out by first expiry, ADR-006
    phase 4). `lot` carries batch details for stock coming in. Returns the movement and the
    batches it was taken from or put into (empty when the workspace doesn't track batches).

    A service has no stock: refused. Stock coming in may make the branch's balance known (_arrived).

    Stock going out is checked first (_check_available): a product counted in this branch can't go
    below zero unless the workspace allows negative stock or the caller passes `allow_negative`. The
    balance is never clamped, so it always equals the sum of the movements. Where the product isn't
    counted, what leaves beyond the recorded balance was on the shelf: it is taken in first as opening
    stock at the same cost, so the balance never goes below zero and the ledger's inventory account
    holds only what is recorded. The same for goods that left (`happened_at`) before a count that
    didn't see them (missed_by_count). The movement carries that time; left out, it is now. `sold_on` is the day the
    batches are judged by, when the server can prove it isn't today (pos/offline.saved_at). `waited`: a sale proven to have
    waited on a till, whose goods are gone whatever the batches say (sales/services/short.py).

    `qty` of a product also sold by a smaller unit is in that unit, as `small_unit.Units.stock` gave it.

    The movement's unit_cost is decided here (ADR-014 D5): the given cost for costed inbound
    stock (purchases, opening stock, returns at the sold line's cost, adjustments with a cost),
    the product's average cost for everything else, including every sale."""
    kind = str(movement_type).split(".")[-1]
    if kind in COSTED_OUT_TYPES or (kind in ("adjustment_in", OPENING_TYPE) and unit_cost is None):
        # Same lock order as a receipt: the product first, then the balance (see _movement_cost). What comes in with no cost of its
        # own takes the product's, which may be changing now (type_costs).
        await db.execute(text("SELECT 1 FROM products WHERE id = :pid FOR NO KEY UPDATE"), {"pid": product_id})
    balance = await get_balance(db, product_id, warehouse_id, for_update=True) if kind in OUT_TYPES else None
    here = await branch_state(db, product_id, warehouse_id)  # after the lock: a count may just have ended
    if here is not None and here.kind == SERVICE:
        raise BusinessError(no_stock(here.name))
    if here is not None:
        moves(product_id, here.name, here.per_unit, qty)
    later = later if here is not None and here.per_unit else None  # any other product's cost is settled here
    if later is None and here is not None and here.per_unit and kind not in ("transfer_in", "transfer_out"):  # what moves several has them already
        await (lock_values(db, [product_id]) if kind in OUT_TYPES else lock_many(db, warehouse_id, [product_id]))
    refs = {"created_by": created_by, "ref_id": ref_id, "ref_type": ref_type, "sale_id": sale_id, "purchase_id": purchase_id,
            **({"created_at": happened_at} if happened_at is not None else {})}
    unseen = None  # what a count missed, taken in before it leaves
    if kind in OUT_TYPES:
        missed = missed_by_count(here, happened_at)
        if missed is not None:
            unseen = await _take_in(db, product_id, warehouse_id, missed, qty, refs)
        elif not here.counted:
            await _take_in(db, product_id, warehouse_id, MovementType.opening_stock, Decimal(str(qty)) - balance, refs)
        else:
            await _check_available(db, here, balance, qty, allow_negative)
    said = Decimal(str(unit_cost)) if unit_cost is not None and kind in COSTED_IN_TYPES else None
    costs = await _movement_cost(db, product_id, movement_type, qty, unit_cost, created_by, purchase_id, value, later=later is not None)
    mv = StockMovement(
        product_id=product_id, warehouse_id=warehouse_id, movement_type=movement_type, qty=qty,
        unit_price=unit_price, note=note, **costs, **refs,
    )
    db.add(mv)
    if later is not None:
        later.moved.append((mv, said, value))
    inbound = is_inbound(movement_type)
    await _update_stock_balance(db, product_id, warehouse_id, qty if inbound else -qty)
    from app.framework.hooks import emit

    await db.flush()
    if inbound and not here.counted:
        await _arrived(db, mv, kind, here)
    results = await emit("inventory.after_movement", db, movement=mv, inbound=inbound, lot=lot, sold_on=sold_on, unseen=unseen, waited=waited,
                         box=getattr(qty, "box", None))
    if kind in ADJUSTMENT_TYPES or kind == OPENING_TYPE:
        # Stock written up or off by hand, or opening stock: modules that follow it (the ledger,
        # ADR-014 D3) post it here (opening stock only once the ledger has its opening entry).
        from app.framework.events import notify

        await notify("stock.adjusted", db, movements=[mv], user_id=created_by)
    await _say_priced(db, [mv], created_by)
    return mv, (results[0] or []) if results else []


def _priced(sold_before: SoldBefore | None) -> dict:
    return {"already_sold": sold_before.pieces, "sold_cost_change": sold_before.change} if sold_before else {}


async def _say_priced(db: AsyncSession, movements, user_id) -> None:
    from app.framework.events import notify

    if priced := [m for m in movements if m.sold_cost_change]:
        await notify("stock.sold_cost_changed", db, movements=priced, user_id=user_id)


async def put_on_sale(db: AsyncSession, goods: dict[uuid.UUID, tuple[uuid.UUID, Decimal]], sale_id: uuid.UUID) -> dict[uuid.UUID, Decimal]:
    """Goods that left before their invoice (a part put on a repair) are on it now: `goods` is movement →
    (product, quantity). They don't leave again. Returns what each cost; a movement is on one sale at most."""
    rows = {r.id: r for r in (await db.execute(text(
        "SELECT id, product_id, qty, COALESCE(unit_cost, 0) AS unit_cost, sale_id, movement_type::text AS kind FROM stock_movements "
        "WHERE tenant_id = :t AND id = ANY(:ids) ORDER BY id FOR UPDATE"), {"t": bound_tenant_id(), "ids": list(goods)})).all()}
    units = await units_of(db, {product_id for product_id, _ in goods.values()})
    for movement_id, (product_id, qty) in goods.items():
        r = rows.get(movement_id)
        if r is None or r.kind != "sale" or r.product_id != product_id or Decimal(str(r.qty)) != units[product_id].stock(qty):
            raise ValueError(f"stock movement {movement_id} is not {qty} of product {product_id} going out")
        if r.sale_id is not None:
            raise ConflictError("فيه صنف هنا متسجّل على فاتورة قبل كده")
    await db.execute(text("UPDATE stock_movements SET sale_id = :s WHERE tenant_id = :t AND id = ANY(:ids)"),
                     {"s": sale_id, "t": bound_tenant_id(), "ids": list(goods)})
    return {r.id: Decimal(str(r.unit_cost)) for r in rows.values()}


async def _take_in(db: AsyncSession, product_id, warehouse_id, movement_type: MovementType, qty, refs: dict) -> StockMovement | None:
    """Goods that were there though no number said so, recorded at the cost they are about to leave at.
    They go in no batch: a workspace that keeps batches still sells only what is in one."""
    if qty <= 0:
        return None
    mv = StockMovement(product_id=product_id, warehouse_id=warehouse_id, movement_type=movement_type, qty=qty,
                       note=UNCOUNTED_NOTE, **await _movement_cost(db, product_id, movement_type, qty, None), **refs)
    db.add(mv)
    await _update_stock_balance(db, product_id, warehouse_id, qty)
    await db.flush()
    from app.framework.events import notify

    await notify("stock.adjusted", db, movements=[mv], user_id=refs["created_by"])
    return mv


# ── Many products of one branch at once (a count) ───────────────────────────────────────────────
@dataclass
class Difference:
    """What a count adds to a product's balance (opening_stock, adjustment_in) or takes off (adjustment_out), in the unit its
    stock is kept in (small_unit.InStock)."""
    product_id: uuid.UUID
    movement_type: MovementType
    qty: Decimal
    unit_cost: Decimal | None
    note: str
    lot: dict | None = None
    first: bool = False  # what a first count found less than was recorded: opening stock put right, no loss


@dataclass
class Locked:
    name: str
    kind: str
    counted: bool
    balance: Decimal


async def lock_balances(db: AsyncSession, warehouse_id: uuid.UUID, product_ids) -> dict[uuid.UUID, Decimal]:
    """Each product's balance in this branch, counted there or not, locked in id order until the caller commits; a
    row that isn't there is made at 0, in its turn. A service has none.

    What moves several products calls this (or lock_many) before it moves the first. The one order for all that sells, so that two of
    them never wait for each other: the customer, the document, these balances, the invoice's number, the wallet or
    the safe, then the ledger, which may post (and hold its entry number) as soon as stock moves."""
    ids = {"t": bound_tenant_id(), "w": warehouse_id, "ids": list(product_ids)}
    # `WHERE false`: a row that is there is locked and not written again.
    await db.execute(text("INSERT INTO stock_balances AS b (product_id, warehouse_id, qty) SELECT p.id, :w, 0 FROM products p "
                          "WHERE p.tenant_id = :t AND p.id = ANY(:ids) AND p.kind <> 'service' ORDER BY p.id "
                          "ON CONFLICT (product_id, warehouse_id) DO UPDATE SET qty = b.qty WHERE false"), ids)
    return dict((await db.execute(text("SELECT product_id, qty FROM stock_balances WHERE tenant_id = :t AND warehouse_id = :w "
                                       "AND product_id = ANY(:ids)"), ids)).all())


async def lock_values(db: AsyncSession, product_ids) -> None:
    """What the shop's stock of these products cost in money (product_values, only for those also sold by a smaller unit), locked in
    id order until the caller commits: after all of its balances, and before its first movement, whose cost comes from there. Every
    branch that sells the product waits here, so whoever holds two documents takes both documents' balances first. Goods going from
    a branch to another keep their cost, and don't come here."""
    await db.execute(text("SELECT 1 FROM product_values WHERE tenant_id = :t AND product_id = ANY(:ids) ORDER BY product_id FOR UPDATE"),
                     {"t": bound_tenant_id(), "ids": list(product_ids)})


@dataclass
class Later:
    """What a document of many lines leaves for its end (settle): the money of its products that are also sold by a smaller unit."""
    listed: dict[uuid.UUID, Decimal]  # their listed costs before it, which its own lines may change
    # and the cost it brought, when it brought one, with its document's value of it, when that has one
    moved: list[tuple[StockMovement, Decimal | None, Decimal | None]] = field(default_factory=list)
    adjusted: list[list[StockMovement]] = field(default_factory=list)  # what the ledger hears of, together


async def lines_first(db: AsyncSession, product_ids) -> Later | None:
    """For a document of many lines (goods received, a count) that holds its products and balances (lock_many without `values`): its lines
    are written first and the money is locked after them (settle), so that the other branches sell meanwhile. None: every line settles
    its own. So it is when nothing here is sold by a smaller unit, and when goods here that moved already have no cost yet: their first one
    (first_costs) posts in the ledger from its line, so the money is locked now."""
    ids = {"t": bound_tenant_id(), "ids": list(product_ids)}
    rows = (await db.execute(text("SELECT id, per_unit, COALESCE(avg_cost, 0) AS avg, COALESCE(cost_price, 0) AS listed FROM products "
                                  "WHERE tenant_id = :t AND id = ANY(:ids)"), ids)).all()
    small = {r.id: Decimal(str(r.listed)) for r in rows if r.per_unit}
    if not small:
        return None
    if new := {r.id for r in rows if not r.avg and not r.listed}:
        ids["ids"] = list(new)
        # In every branch, as first_costs takes them, and before the money: a sale holds its balances when it waits for that.
        await db.execute(text("SELECT 1 FROM stock_balances WHERE tenant_id = :t AND product_id = ANY(:ids) ORDER BY product_id, warehouse_id FOR UPDATE"), ids)
        if await db.scalar(text("SELECT 1 FROM stock_movements WHERE tenant_id = :t AND product_id = ANY(:ids) LIMIT 1"), ids):
            await lock_values(db, small)
            return None
    return Later(small)


async def settle(db: AsyncSession, doc: Later | None, user_id=None) -> None:
    """The end of a document's lines (lines_first): locks its products' money, reads what the shop has of each and its average under that lock,
    and works out what each line cost and the average after it, in the lines' order. Before anything the document does with a
    number, a safe or the ledger, as a sale takes them after the money too."""
    if doc is None:
        return
    if doc.moved:
        ids = {m.product_id for m, *_ in doc.moved}
        await lock_values(db, ids)
        have, avg, before = {}, {}, {}
        for p in await _worth(db, ids):
            have[p.id], before[p.id] = Decimal(str(p.on_hand)), Decimal(str(p.avg_cost or 0))
            avg[p.id] = before[p.id] or doc.listed[p.id]
        after = dict(before)
        for m, *_ in doc.moved:  # its own lines are in the balances already
            have[m.product_id] -= m.qty if is_inbound(m.movement_type) else -m.qty
        for m, cost, value in doc.moved:
            p, qty, inbound = m.product_id, Decimal(str(m.qty)), is_inbound(m.movement_type)
            columns = _at_average(qty, avg[p], inbound)
            if cost is not None:
                avg[p], columns = _came_in(have[p], avg[p], qty, cost, value)
                after[p] = avg[p]
            for column, now in columns.items():
                if getattr(m, column) != now:
                    setattr(m, column, now)
            have[p] += qty if inbound else -qty
        await db.flush()
        if changed := {p: a for p, a in after.items() if a != before[p]}:
            await db.execute(text("UPDATE products p SET avg_cost = v.avg FROM unnest(CAST(:ids AS uuid[]), CAST(:avgs AS numeric[])) AS v(id, avg) "
                                  "WHERE p.tenant_id = :t AND p.id = v.id"), {"t": bound_tenant_id(), "ids": list(changed), "avgs": list(changed.values())})
    from app.framework.events import notify

    for movements in doc.adjusted:
        await notify("stock.adjusted", db, movements=movements, user_id=user_id)
    # A count's lines of what has no smaller unit too: they are priced where they are written, and heard of here (apply_differences).
    await _say_priced(db, list(dict.fromkeys([m for m, *_ in doc.moved] + [m for made in doc.adjusted for m in made])), user_id)


async def _worth(db: AsyncSession, product_ids) -> list:
    """Of each product: its average cost, and what the workspace has of it on its shelves and on the way."""
    return (await db.execute(text(
        "SELECT p.id, p.name, p.per_unit, p.avg_cost, COALESCE(NULLIF(p.avg_cost, 0), p.cost_price, 0) AS avg, COALESCE(b.qty, 0) AS on_hand FROM products p "
        "LEFT JOIN (SELECT product_id, SUM(qty) AS qty FROM (SELECT product_id, qty FROM stock_balances WHERE tenant_id = :tid "
        f"UNION ALL SELECT product_id, qty FROM {ON_THE_WAY} w WHERE tenant_id = :tid) o WHERE product_id = ANY(:ids) "
        "GROUP BY product_id) b ON b.product_id = p.id WHERE p.tenant_id = :tid AND p.id = ANY(:ids)"),
        {"tid": bound_tenant_id(), "ids": list(product_ids)})).all()


async def lock_many(db: AsyncSession, warehouse_id: uuid.UUID, product_ids, *, values: bool = True) -> dict:
    """Per product, what branch_state says of it in this branch and its `balance`, locked until the caller
    commits: every product, then every balance, each in id order, as receipts and sales take them. The
    products' lock lets a sale in another branch go on. A product that isn't there is left out. Their values are locked last,
    unless the caller has another branch to lock before that, or lines to write first (lines_first), or moves no money (`values=False`)."""
    ids = {"t": bound_tenant_id(), "w": warehouse_id, "ids": sorted(product_ids, key=str)}
    products = (await db.execute(text("SELECT id, name, kind FROM products WHERE tenant_id = :t AND id = ANY(:ids) "
                                      "ORDER BY id FOR NO KEY UPDATE"), ids)).all()
    balances = await lock_balances(db, warehouse_id, product_ids)
    counted = set((await db.execute(text("SELECT product_id FROM warehouse_product_status WHERE tenant_id = :t AND warehouse_id = :w "
                                         "AND product_id = ANY(:ids) AND status = 'tracked'"), ids)).scalars())
    if values:
        await lock_values(db, product_ids)
    return {p.id: Locked(p.name, p.kind, p.id in counted, balances.get(p.id, Decimal("0"))) for p in products}


@dataclass
class Opening:
    """What the shop said it had of a product in a branch before anyone counted it there (imported, typed, or the
    examples'): `left`, how much of that a count may still find missing with nothing lost; `lost`, what the count that
    is being added to took for a loss beyond it."""
    left: Decimal
    lost: Decimal = Decimal("0")

    def shares(self, difference: Decimal) -> list[tuple[MovementType, Decimal, bool]]:
        """The first real count's difference, as (movement, quantity, whether it puts the opening stock right)."""
        if difference < 0:
            right = min(-difference, self.left)
            parts = [(MovementType.adjustment_out, right, True), (MovementType.adjustment_out, -difference - right, False)]
        else:
            back = min(difference, self.lost)
            parts = [(MovementType.adjustment_in, back, False), (MovementType.opening_stock, difference - back, True)]
        return [p for p in parts if p[1] > 0]


async def never_counted_openings(db: AsyncSession, warehouse_id: uuid.UUID, product_ids, *, same_count: bool = False) -> dict[uuid.UUID, Opening]:
    """Of these products, those whose balance here is known only because the shop said so: opening stock nobody has
    counted or adjusted since. `same_count`: also those whose only count was that first one, for more of the same count.
    A balance no movement explains is the examples' own. Plain reads, not a join (see approval._facts)."""
    p = {"t": bound_tenant_id(), "w": warehouse_id, "ids": list(product_ids), "same": same_count}
    counts = dict((await db.execute(text(
        "SELECT product_id, counted_at IS NOT NULL FROM warehouse_product_status WHERE tenant_id = :t AND warehouse_id = :w "
        "AND product_id = ANY(:ids) AND status = 'tracked' AND (counted_at IS NULL OR (:same AND counted_at = known_since))"), p)).tuples().all())
    if not counts:
        return {}
    p = {"t": p["t"], "w": warehouse_id, "ids": list(counts)}
    balances = dict((await db.execute(text("SELECT product_id, qty FROM stock_balances WHERE tenant_id = :t AND warehouse_id = :w "
                                           "AND product_id = ANY(:ids)"), p)).tuples().all())
    moved = {r.product_id: r for r in (await db.execute(text("""
        SELECT product_id, SUM(CASE WHEN kind = ANY(:ins) THEN qty ELSE -qty END) AS net,
               COALESCE(SUM(qty) FILTER (WHERE kind = 'opening_stock' AND note IS DISTINCT FROM :taken_in), 0) AS opening,
               COALESCE(SUM(qty) FILTER (WHERE first_count), 0) AS righted,
               COALESCE(SUM(CASE WHEN kind = 'adjustment_out' THEN qty ELSE -qty END)
                        FILTER (WHERE kind IN ('adjustment_in', 'adjustment_out') AND NOT first_count AND ref_type IN ('count', 'stocktake', 'stocktake_late')), 0) AS lost,
               COALESCE(bool_or(kind IN ('adjustment_in', 'adjustment_out') AND unit_cost IS NOT NULL
                                AND COALESCE(ref_type, '') NOT LIKE 'transfer%'), false) AS adjusted
          FROM (SELECT product_id, movement_type::text AS kind, qty, note, first_count, ref_type, unit_cost FROM stock_movements
                 WHERE tenant_id = :t AND warehouse_id = :w AND product_id = ANY(:ids)) m
         GROUP BY product_id"""), {**p, "ins": list(IN_TYPES), "taken_in": UNCOUNTED_NOTE})).all()}
    out, zero = {}, Decimal("0")
    for product_id, counted in counts.items():
        m, balance = moved.get(product_id), balances.get(product_id, zero)
        said = max(balance - m.net, zero) + m.opening if m else balance
        if counted:
            out[product_id] = Opening(max(said - m.righted, zero), max(m.lost, zero)) if m else Opening(max(said, zero))
        elif said > 0 and not (m and m.adjusted):
            out[product_id] = Opening(said)
    return out


async def apply_differences(db: AsyncSession, warehouse_id: uuid.UUID, lines: list[Difference], *, created_by, ref_type: str,
                            ref_id: uuid.UUID, later: Later | None = None) -> list[StockMovement]:
    """apply_movement for what a count found, each product locked by lock_many (twice when only part of its difference is a
    loss: Opening.shares; only one of the two can carry a cost): the same cost
    rule, the same hook for each movement, and the ledger hears of them together, so it posts one entry.
    The statements are per call, not per product: a stocktake of a whole shop ends in seconds."""
    if not lines:
        return []
    ids = {"t": bound_tenant_id(), "ids": [line.product_id for line in lines]}
    products = {r.id: r for r in await _worth(db, ids["ids"])}
    for line in lines:
        moves(line.product_id, products[line.product_id].name, products[line.product_id].per_unit, line.qty)
    found = {line.product_id: Decimal(str(line.unit_cost)) for line in lines
             if line.unit_cost and str(line.movement_type) in COSTED_IN_TYPES and not products[line.product_id].avg}
    if found:
        await first_costs(db, found, created_by)
    free = [line.product_id for line in lines if line.unit_cost is not None and not line.unit_cost and not products[line.product_id].avg]
    waits = await _moved_already(db, free) if free else set()
    movements, averages, booked, brought = [], {}, {}, []  # `brought`: the cost each line came with, when it came with one
    for line in lines:
        p, kind = products[line.product_id], str(line.movement_type)
        cost, sold_before = Decimal(str(p.avg)).quantize(_CENT), None
        brought.append(Decimal(str(line.unit_cost)) if kind in COSTED_IN_TYPES and line.unit_cost is not None and p.id not in waits else None)
        if brought[-1] is not None:
            cost = brought[-1]
            if later is None or not p.per_unit:
                sold_before = _sold_before(Decimal(str(p.on_hand)), Decimal(str(p.avg)), line.qty, cost)
                averages[p.id] = _average_with(Decimal(str(p.on_hand)), Decimal(str(p.avg)), line.qty, cost)
        movements.append(StockMovement(id=uuid.uuid4(), product_id=p.id, warehouse_id=warehouse_id, movement_type=line.movement_type,
                                       qty=line.qty, unit_cost=cost, note=line.note, created_by=created_by, ref_type=ref_type, ref_id=ref_id, first_count=line.first,
                                       **_priced(sold_before)))
        amount = _booked(line.qty, cost) if is_inbound(line.movement_type) else -_booked(line.qty, cost)
        booked[p.id] = booked.get(p.id, Decimal("0")) + amount - (sold_before.change if sold_before else 0)
    deltas: dict[uuid.UUID, Decimal] = {}  # one row of a balance is updated once by a statement, however many deltas it has
    for m in movements:
        deltas[m.product_id] = deltas.get(m.product_id, Decimal("0")) + (m.qty if is_inbound(m.movement_type) else -m.qty)
    for m in {m.product_id: m for m in movements if later is None or not products[m.product_id].per_unit}.values():  # once for a product, on its last
        on_hand, avg = Decimal(str(products[m.product_id].on_hand)), Decimal(str(products[m.product_id].avg)) or found.get(m.product_id, Decimal("0"))
        worth = (on_hand + deltas[m.product_id]) * averages.get(m.product_id, avg) - on_hand * avg
        m.cost_rounding = _rounding(booked[m.product_id], worth, abs(on_hand) + abs(deltas[m.product_id]))
    db.add_all(movements)
    await db.flush()
    await db.execute(text("""
        UPDATE stock_balances b SET qty = b.qty + v.delta, updated_at = now()
          FROM unnest(CAST(:ids AS uuid[]), CAST(:deltas AS numeric[])) AS v(product_id, delta)
         WHERE b.tenant_id = :t AND b.warehouse_id = :w AND b.product_id = v.product_id"""),
                     {"t": ids["t"], "w": warehouse_id, "ids": list(deltas), "deltas": list(deltas.values())})
    if averages:
        await db.execute(text("UPDATE products p SET avg_cost = v.avg FROM unnest(CAST(:ids AS uuid[]), CAST(:avgs AS numeric[])) AS v(id, avg) "
                              "WHERE p.tenant_id = :t AND p.id = v.id"), {"t": ids["t"], "ids": list(averages), "avgs": list(averages.values())})
    from app.framework.events import notify
    from app.framework.hooks import emit, workspace_activity

    activity = await workspace_activity(db)
    for line, mv in zip(lines, movements, strict=True):
        await emit("inventory.after_movement", db, activity_id=activity, movement=mv, inbound=is_inbound(mv.movement_type), lot=line.lot, counted=True)
    if later is None:
        await notify("stock.adjusted", db, movements=movements, user_id=created_by)
        await _say_priced(db, movements, created_by)
        return movements
    later.moved += [(mv, cost, None) for mv, cost in zip(movements, brought, strict=True) if products[mv.product_id].per_unit]
    later.adjusted.append(movements)
    return movements


async def mark_counted(db: AsyncSession, warehouse_id: uuid.UUID, counted_at: dict[uuid.UUID, datetime | None], first=()) -> None:
    """These products were counted in this branch, at the time given (now when None). A first count is
    also when their balance there became known: `first`, those of them it was, though a number was typed or imported before."""
    if not counted_at:
        return
    ids = {"t": bound_tenant_id(), "ids": list(counted_at)}
    await db.execute(text("""
        INSERT INTO warehouse_product_status AS s (warehouse_id, product_id, status, known_since, counted_at)
        SELECT :w, v.id, 'tracked', COALESCE(v.at, now()), COALESCE(v.at, now())
          FROM unnest(CAST(:ids AS uuid[]), CAST(:at AS timestamptz[])) AS v(id, at)
        ON CONFLICT (warehouse_id, product_id) DO UPDATE SET counted_at = EXCLUDED.counted_at, status = 'tracked',
               known_since = CASE WHEN s.status = 'tracked' AND NOT s.product_id = ANY(CAST(:first AS uuid[])) THEN s.known_since ELSE EXCLUDED.known_since END"""),
                     {"w": warehouse_id, "ids": ids["ids"], "at": list(counted_at.values()), "first": list(first)})
    await db.execute(text("UPDATE products SET stock_status = 'tracked', never_count = false "
                          "WHERE tenant_id = :t AND id = ANY(:ids) AND (stock_status <> 'tracked' OR never_count)"), ids)


async def record_movement(db: AsyncSession, data, created_by: uuid.UUID, ref_id=None, ref_type=None,
                          sale_id: uuid.UUID = None, purchase_id: uuid.UUID = None, value: Decimal | None = None,
                          later: Later | None = None) -> StockMovement:
    """Record a stock movement (see apply_movement) of a quantity somebody wrote, in the product's own unit."""
    lot = {k: getattr(data, k) for k in ("batch_number", "expiry_date") if getattr(data, k, None)} or None
    mv, _ = await apply_movement(
        db, product_id=data.product_id, warehouse_id=data.warehouse_id, movement_type=data.movement_type,
        qty=await in_stock(db, data.product_id, data.qty), unit_cost=data.unit_cost, unit_price=data.unit_price, note=data.note, created_by=created_by,
        ref_id=ref_id, ref_type=ref_type, sale_id=sale_id, purchase_id=purchase_id, lot=lot, value=value, later=later,
    )
    return mv


async def record_adjustment(db: AsyncSession, user, mv: StockMovement, note: str) -> None:
    """The audit row of a movement entered by hand, with the branch's balance before and after it."""
    from app.platform.audit.service import changed, log as audit_log

    after = await get_balance(db, mv.product_id, mv.warehouse_id)
    before = after - (mv.qty if is_inbound(mv.movement_type) else -mv.qty)
    await audit_log(db, "stock", "adjustment", user.id, user.full_name, mv.id,
                    {"product_id": str(mv.product_id), "product": await db.scalar(select(Product.name).where(Product.id == mv.product_id)),
                     "warehouse_id": str(mv.warehouse_id), "qty": str(mv.qty), "type": str(mv.movement_type),
                     **changed({"balance": before}, {"balance": after})}, note, branch_id=mv.warehouse_id)


async def recompute_avg_cost(db: AsyncSession, product_id: uuid.UUID) -> Decimal:
    """Rebuild products.avg_cost by replaying the product's remaining movements in order, with the same
    rule as _movement_cost (used after movements were removed by a stock reset). A product left with no
    costed receipt gets 0, i.e. it is valued at its listed cost again. What came in at 0 came for nothing if the product has a cost:
    had it only been waiting for one, it would have it by now (first_costs). Transfers are left out: the goods are the
    workspace's in either branch and on the way, and a branch with one can't be reset, so both halves are here."""
    rows = (await db.execute(text(
        "SELECT movement_type::text AS kind, qty, unit_cost, sold_cost_change, created_at FROM stock_movements "
        "WHERE tenant_id = :tid AND product_id = :pid ORDER BY created_at, id"), {"tid": bound_tenant_id(), "pid": product_id})).all()
    # And what a new typed cost made of the stock while it had no average.
    typed = [(r.created_at, r.cost_after) for r in (await db.execute(text(
        "SELECT DISTINCT ON (created_at, change_id) created_at, change_id, cost_after FROM product_cost_changes "
        "WHERE tenant_id = :tid AND product_id = :pid ORDER BY created_at, change_id"), {"tid": bound_tenant_id(), "pid": product_id})).all()]
    known = bool(await db.scalar(text("SELECT avg_cost FROM products WHERE id = :pid"), {"pid": product_id}))
    on_hand, avg = Decimal("0"), Decimal("0")
    for r in rows:
        while typed and typed[0][0] <= r.created_at:
            avg = typed.pop(0)[1]
        qty, cost = Decimal(str(r.qty or 0)), Decimal(str(r.unit_cost or 0))
        said = cost > 0 or known and r.unit_cost is not None
        if r.kind in COSTED_IN_TYPES and said:
            avg = _average_with(on_hand, avg, qty, cost)
            on_hand += qty
        elif r.kind in COSTED_OUT_TYPES and said:
            left = on_hand - qty
            if left > 0 and avg > 0:
                avg = _kept((on_hand * avg - qty * cost) / left)
            elif left < 0 and r.sold_cost_change is not None:
                avg = (on_hand * avg - qty * cost - r.sold_cost_change) / left
            on_hand = left
        elif r.kind not in ("transfer_in", "transfer_out"):
            on_hand += qty if r.kind in IN_TYPES else -qty
    avg = typed[-1][1] if typed and rows else avg
    avg = _kept(avg) if avg else Decimal("0")
    await db.execute(text("UPDATE products SET avg_cost = :a WHERE id = :pid"), {"a": avg, "pid": product_id})
    return avg


async def settle_own_stock(db: AsyncSession, product_id: uuid.UUID, warehouse_id: uuid.UUID, qty: Decimal, *,
                           note: str, user_id: uuid.UUID) -> None:
    """Leave a product with `qty` in a branch once its sample stock goes (inventory/samples.py). The
    balance is the sum of the movements again: what they don't account for is one adjustment, with no
    cost, so it moves no average."""
    p = {"tid": bound_tenant_id(), "pid": product_id, "wid": warehouse_id}
    moved = Decimal(str(await db.scalar(text(
        "SELECT COALESCE(SUM(CASE WHEN movement_type::text = ANY(:ins) THEN qty ELSE -qty END), 0) FROM stock_movements "
        "WHERE tenant_id = :tid AND product_id = :pid AND warehouse_id = :wid"), {**p, "ins": list(IN_TYPES)})))
    if qty != moved:
        db.add(StockMovement(product_id=product_id, warehouse_id=warehouse_id, qty=abs(qty - moved), note=note, created_by=user_id,
                             movement_type=MovementType.adjustment_in if qty > moved else MovementType.adjustment_out))
        await db.flush()
    await db.execute(text("""
        INSERT INTO stock_balances (product_id, warehouse_id, qty, updated_at) VALUES (:pid, :wid, :q, now())
        ON CONFLICT (product_id, warehouse_id) DO UPDATE SET qty = :q, updated_at = now()"""), {**p, "q": qty})


async def forget_unfounded(db: AsyncSession, product_ids) -> None:
    """Which branches still know these products' balance, by what happened there and the rules of `_arrived`:
    a count, stock entered by hand, or goods that arrived where the product never moved before."""
    p = {"t": bound_tenant_id(), "ids": list(product_ids), "taken_in": UNCOUNTED_NOTE}
    first = "SELECT m.movement_type::text FROM stock_movements m WHERE m.tenant_id = :t AND m.product_id = s.product_id"
    await db.execute(text(f"""
        UPDATE warehouse_product_status s SET status = 'untracked', known_since = NULL
         WHERE s.tenant_id = :t AND s.product_id = ANY(:ids) AND s.status = 'tracked' AND s.counted_at IS NULL
           AND NOT EXISTS (SELECT 1 FROM stock_movements m WHERE m.tenant_id = :t AND m.product_id = s.product_id AND m.warehouse_id = s.warehouse_id
                              AND m.movement_type::text IN ('opening_stock', 'adjustment_in', 'adjustment_out') AND m.note IS DISTINCT FROM :taken_in)
           AND COALESCE(({first} AND m.warehouse_id = s.warehouse_id ORDER BY m.created_at, m.id LIMIT 1),
                        ({first} ORDER BY m.created_at, m.id LIMIT 1), '') NOT IN ('purchase', 'transfer_in')"""), p)  # noqa: S608
    await db.execute(text("""
        UPDATE products p SET stock_status = 'untracked' WHERE p.tenant_id = :t AND p.id = ANY(:ids) AND p.stock_status = 'tracked'
           AND NOT EXISTS (SELECT 1 FROM warehouse_product_status s WHERE s.product_id = p.id AND s.status = 'tracked')"""), p)


async def get_valuation(db: AsyncSession, warehouse_id: uuid.UUID):
    """The branch's stock at cost and at retail, from the maintained balances: what it hasn't counted is in by what
    is recorded (VALUED_BALANCES). `product_count` is of the products it counted."""
    result = await db.execute(
        select(
            # At the average cost the ledger values stock at (ADR-014 D5); the listed cost only for a
            # product that never had a costed receipt.
            func.sum(StockBalance.qty * func.coalesce(func.nullif(Product.avg_cost, 0), Product.cost_price, 0)).label("cost_value"),
            func.sum(StockBalance.qty * Product.retail_price).label("retail_value"),
            func.count(WarehouseProductStatus.product_id).label("product_count"),
        )
        .select_from(Product).join(StockBalance, Product.id == StockBalance.product_id)
        .outerjoin(WarehouseProductStatus, (WarehouseProductStatus.product_id == StockBalance.product_id)
                   & (WarehouseProductStatus.warehouse_id == StockBalance.warehouse_id) & (WarehouseProductStatus.status == "tracked"))
        .where(StockBalance.warehouse_id == warehouse_id, StockBalance.qty > 0)
    )
    return result.one()


async def on_the_way_from(db: AsyncSession) -> dict[uuid.UUID, tuple[Decimal, Decimal]]:
    """Per branch, the quantity and the value at cost of what it sent and hasn't arrived."""
    rows = (await db.execute(text(f"""
        SELECT w.warehouse_id, SUM(w.qty) AS qty, SUM(w.qty * COALESCE(NULLIF(p.avg_cost, 0), p.cost_price, 0)) AS value
          FROM {ON_THE_WAY} w JOIN products p ON p.id = w.product_id
         WHERE w.tenant_id = :tid AND p.tenant_id = :tid GROUP BY w.warehouse_id"""), {"tid": bound_tenant_id()})).all()
    return {r.warehouse_id: (r.qty, r.value) for r in rows}


async def uncounted_products(db: AsyncSession) -> dict[uuid.UUID, int]:
    """Per branch, how many active products it hasn't counted: a report of its stock has only what is recorded of them."""
    return dict((await db.execute(text("""
        SELECT w.id, COUNT(p.id) FROM warehouses w JOIN products p ON p.tenant_id = w.tenant_id AND p.is_active AND p.kind <> 'service'
        LEFT JOIN warehouse_product_status s ON s.product_id = p.id AND s.warehouse_id = w.id AND s.status = 'tracked'
        WHERE w.tenant_id = :tid AND s.product_id IS NULL GROUP BY w.id"""), {"tid": bound_tenant_id()})).all())


async def reorder_alerts_enabled(db: AsyncSession) -> bool:
    """The inventory setting `enable_reorder_alerts` (on by default): whether stock reaching a
    product's reorder level raises a notification (in the app and, where set up, by email)."""
    from app.framework.loader import registry

    try:
        value = (await registry.get_settings(db, "inventory"))["values"].get("enable_reorder_alerts", True)
    except KeyError:
        return True
    return str(value).strip().lower() not in ("false", "0", "no", "off")


# The one rule for "low" (the inventory list and its badge, the home's card, the alerts, the digest,
# the purchase suggestions, the company overview): an active, tracked product whose stock in all the
# branches that counted it and on the way between them (`b.qty`, IN_ALL_BRANCHES) is at or below the reorder
# point the owner set; with no point (0), only when it has run out. `products.reorder_level` (5 on every
# product nobody set) is not read any more.
LOW_STOCK = """p.is_active AND p.stock_status = 'tracked'
          AND COALESCE(b.qty, 0) <= GREATEST(COALESCE(p.reorder_point, 0), 0)"""
def _in_all_branches(only: str = "") -> str:
    return f"""LEFT JOIN (SELECT product_id, SUM(qty) AS qty FROM (SELECT product_id, qty FROM {COUNTED_BALANCES} c WHERE tenant_id = :tid{only}
               UNION ALL SELECT product_id, qty FROM {ON_THE_WAY} w WHERE tenant_id = :tid{only}) o GROUP BY product_id) b
               ON b.product_id = p.id"""


IN_ALL_BRANCHES = _in_all_branches()
# What a sale asks about its own few products adds up theirs alone: a sale made just after a long import waited here for all the stock.
OF_THESE = _in_all_branches(" AND product_id = ANY(:among)")


async def count_low_stock(db: AsyncSession, tenant_id: uuid.UUID | None = None, *, samples: bool = True) -> int:
    """How many of the workspace's products are low: of the bound workspace, or of `tenant_id` for a
    caller with none bound (the nightly digest, #517). `samples`: count the sample products too, as the
    screens that show them do."""
    return await db.scalar(text(f"SELECT COUNT(*) FROM products p {IN_ALL_BRANCHES} WHERE p.tenant_id = :tid AND {LOW_STOCK}"
                                " AND (:samples OR NOT p.is_demo)"),
                           {"tid": tenant_id or bound_tenant_id(), "samples": samples}) or 0


async def low_stock_products(db: AsyncSession, limit: int = 50, among: list[uuid.UUID] | None = None) -> list:
    """The products an alert names as low, the least stock first: (id, name, name_en, unit, qty,
    reorder_point), `qty` in all branches. Never the sample ones: they aren't goods to order.
    `among`: only these products (the ones just sold)."""
    params: dict = {"tid": bound_tenant_id(), "lim": limit}
    only = ""
    if among is not None:
        only, params["among"] = " AND p.id = ANY(:among)", list(among)
    return (await db.execute(text(f"""
        SELECT p.id, p.name, p.name_en, p.unit, COALESCE(b.qty, 0) AS qty, COALESCE(p.reorder_point, 0) AS reorder_point
        FROM products p {IN_ALL_BRANCHES if among is None else OF_THESE}
        WHERE p.tenant_id = :tid AND NOT p.is_demo AND {LOW_STOCK}{only}
        ORDER BY COALESCE(b.qty, 0), p.name
        LIMIT :lim
    """), params)).all()


# The same number, judged on one branch's shelf (`s`: it counted the product, `h`: what it holds). Never so without LOW_STOCK in a shop
# of one place. A transfer solves it, so what is bought (the purchase suggestions, the company overview) reads LOW_STOCK alone.
SHORT_HERE = """p.is_active AND p.stock_status = 'tracked' AND s.product_id IS NOT NULL
          AND COALESCE(h.qty, 0) <= GREATEST(COALESCE(p.reorder_point, 0), 0)"""


async def branch_low_stock(db: AsyncSession, warehouse_id: uuid.UUID, among: list[uuid.UUID] | None = None) -> list:
    """What a branch's screen lists: the products that are low (`state` "low"), then those out in this branch ("out_here") and
    those at their point in it ("low_here") while all the branches together have enough. Each with this branch's
    quantity (`here`, null where it hasn't counted the product) and all branches' (`qty`). `among`: only these products."""
    params: dict = {"tid": bound_tenant_id(), "w": warehouse_id}
    only = ""
    if among is not None:
        only, params["among"] = " AND p.id = ANY(:among)", list(among)
    return (await db.execute(text(f"""
        SELECT * FROM (
          SELECT p.id, p.name, p.name_en, p.is_demo, p.unit, CASE WHEN s.product_id IS NOT NULL THEN COALESCE(h.qty, 0) END AS here,
                 COALESCE(b.qty, 0) AS qty, COALESCE(p.reorder_point, 0) AS reorder_point,
                 CASE WHEN {LOW_STOCK} THEN 'low' WHEN COALESCE(h.qty, 0) <= 0 THEN 'out_here' ELSE 'low_here' END AS state
          FROM products p {IN_ALL_BRANCHES if among is None else OF_THESE}
          LEFT JOIN stock_balances h ON h.product_id = p.id AND h.warehouse_id = :w AND h.tenant_id = :tid
          LEFT JOIN warehouse_product_status s ON s.product_id = p.id AND s.warehouse_id = :w AND s.status = 'tracked'
          WHERE p.tenant_id = :tid AND (({LOW_STOCK}) OR ({SHORT_HERE})){only}) r
        ORDER BY array_position(ARRAY['low', 'out_here', 'low_here'], state), CASE WHEN state = 'low' THEN qty ELSE here END, name
    """), params)).all()


@dataclass(frozen=True)
class Short:
    """`products`: how many need goods in one of the branches asked about, bought or moved. `low`: those of them that are LOW_STOCK.
    `sample`: some of them are the example products. `branches`: where a shelf is short, the most first: (id, name, products),
    as many as that branch's screen lists."""
    products: int
    low: int
    sample: bool
    branches: list


async def short_of(db: AsyncSession, branches: tuple[uuid.UUID, ...] | None = None, *, tenant_id: uuid.UUID | None = None,
                   samples: bool = True) -> Short:
    """What the home, the digest and the daily alert say of these branches (None: every open one)."""
    found = (await db.execute(text(f"""
        WITH low AS (SELECT p.id, p.is_demo FROM products p {IN_ALL_BRANCHES} WHERE p.tenant_id = :tid AND {LOW_STOCK} AND (:samples OR NOT p.is_demo)),
        here AS (SELECT p.id, p.is_demo, s.warehouse_id FROM warehouse_product_status s
                   JOIN products p ON p.id = s.product_id AND p.tenant_id = :tid AND (:samples OR NOT p.is_demo)
                   JOIN warehouses w ON w.id = s.warehouse_id AND w.tenant_id = :tid AND w.is_active
                   LEFT JOIN stock_balances h ON h.tenant_id = :tid AND h.product_id = s.product_id AND h.warehouse_id = s.warehouse_id
                  WHERE s.tenant_id = :tid AND s.status = 'tracked' AND {SHORT_HERE} AND (:every OR s.warehouse_id = ANY(:branches))),
        one AS (SELECT id, is_demo FROM low UNION SELECT id, is_demo FROM here),
        there AS (SELECT w.id, w.name, (SELECT count(*) FROM low) + count(*) FILTER (WHERE low.id IS NULL) AS products
                    FROM here JOIN warehouses w ON w.id = here.warehouse_id AND w.tenant_id = :tid LEFT JOIN low ON low.id = here.id GROUP BY w.id, w.name)
        SELECT (SELECT count(*) FROM one) AS products, (SELECT count(*) FROM low) AS low, (SELECT bool_or(is_demo) FROM one) AS sample,
               (SELECT json_agg(there ORDER BY products DESC, name) FROM there) AS branches
    """), {"tid": tenant_id or bound_tenant_id(), "samples": samples, "every": branches is None, "branches": list(branches or ())})).one()
    return Short(found.products, found.low, bool(found.sample), [(uuid.UUID(b["id"]), b["name"], b["products"]) for b in found.branches or ()])


async def _named(items) -> tuple[str, str]:
    from app.platform.notifications.write import isolated

    return ("، ".join(f"{isolated(p.name)} (فاضل {_qty_text(p.qty)})" for p in items[:3]),
            ", ".join(f"{isolated(p.name_en or p.name)} (in stock: {_qty_text(p.qty)})" for p in items[:3]))


async def _tell_branch(db: AsyncSession, tenant_id: uuid.UUID, warehouse_id: uuid.UUID, within: timedelta, among: list[uuid.UUID] | None = None) -> list:
    """What is short on a branch's shelves, to the people who keep that branch's stock. Who reaches every branch has the company's alert."""
    from app.framework.settings import counted
    from app.platform.notifications.write import claim_alert, count, isolated, notify_people, told_items
    from app.platform.permissions.branches import called

    told = await told_items(db, tenant_id, "low_stock", branch=warehouse_id) if among is not None else set()
    short = [p for p in await branch_low_stock(db, warehouse_id, among) if p.here is not None and not p.is_demo and str(p.id) not in told]
    if not short or not await claim_alert(db, tenant_id, "low_stock", within, branch=warehouse_id):
        return []
    name = await db.scalar(text("SELECT name FROM warehouses WHERE id = :w AND tenant_id = :t"), {"w": warehouse_id, "t": tenant_id})
    n, left = len(short), [SimpleNamespace(name=p.name, name_en=p.name_en, qty=p.here) for p in short[:3]]
    ar, en = await _named(left)
    return await notify_people(
        db, "inventory", tenant_id=tenant_id, branch=warehouse_id, everywhere=False, type="low_stock", severity="warning",
        title=(f"{isolated(called(name))}: أصناف قرّبت تخلص أو خلصت", f"{isolated(name)}: products running low or out"),
        body=(f"{counted(n, 'صنف واحد', 'صنفين', 'أصناف', 'صنف')} في الفرع عند حد الطلب أو أقل{'، منها' if n > 3 else ''}: {ar}. "
              "حوّل من فرع تاني أو اطلب شراء.",
              f"{count(n, 'product')} in this branch at or below the reorder point{', including' if n > 3 else ''}: {en}. "
              "Transfer from another branch, or order more."),
        link="/inventory", data={"count": n, "items": [str(p.id) for p in short[:50]], "branch": str(warehouse_id), "daily": among is None})


async def check_low_stock_and_notify(
    db: AsyncSession,
    tenant_id: uuid.UUID | None,
    product_ids: list[uuid.UUID],
    warehouse_id: uuid.UUID,
):
    """
    After a sale: when a product just sold is low now (LOW_STOCK), an in-app notification for those who
    keep the stock (`inventory`); in a shop of several branches, to whoever reaches them all, and what is short in the branch
    that sold (SHORT_HERE) to that branch's people. Nothing about a product they were told of already today, by a sale before or
    by the bell's scan (told_items). Nothing when the workspace switched `enable_reorder_alerts` off (INV-10).
    """
    from app.framework.settings import counted
    from app.platform.notifications.write import claim_alert, count, notify_people, told_items
    from app.platform.permissions.branches import one_place

    if not await reorder_alerts_enabled(db):
        return

    if not await one_place(db) and await _tell_branch(db, tenant_id, warehouse_id, timedelta(hours=4), product_ids):
        await db.commit()

    told = await told_items(db, tenant_id, "low_stock")
    low_stock_items = [p for p in await low_stock_products(db, limit=500, among=product_ids) if str(p.id) not in told]
    if not low_stock_items:
        return

    if not await claim_alert(db, tenant_id, "low_stock", timedelta(hours=4)):
        return

    n = len(low_stock_items)
    sample_str, sample_en = await _named(low_stock_items)
    await notify_people(
        db, "inventory",
        tenant_id=tenant_id,
        everywhere=True,
        type="low_stock",
        severity="warning",
        title=("أصناف قرّبت تخلص أو خلصت", "Products at their reorder point or out of stock"),
        body=(f"{counted(n, 'صنف واحد', 'صنفين', 'أصناف', 'صنف')} عند حد الطلب أو أقل"
              f"{'، منها' if n > 3 else ''}: {sample_str}. راجع المخزن واطلب كمية جديدة.",
              f"{count(n, 'product')} at or below the reorder point{', including' if n > 3 else ''}: {sample_en}. "
              "Check the stock and order more."),
        link="/inventory",
        data={"count": n, "items": [str(p.id) for p in low_stock_items]},
    )
    await db.commit()


async def tell_low_stock(db: AsyncSession, tenant_id: uuid.UUID, within: timedelta) -> list[uuid.UUID]:
    """The day's alert, by the same rules; returns who got one. Each branch's people read of their shelves, and who reaches every
    branch reads one alert: what to buy, and which branches are short. The caller commits."""
    from app.framework.settings import counted
    from app.platform.notifications.write import claim_alert, count, isolated, notify_people
    from app.platform.permissions.branches import one_place

    # Everyone who opens the app asks for it, and counting every shelf isn't free: once it went out today, only this is asked.
    if not await reorder_alerts_enabled(db) or await db.scalar(text("""
            SELECT 1 FROM notifications WHERE tenant_id = :t AND type = 'low_stock' AND created_at >= now() - CAST(:w AS interval)
               AND data_json->>'daily' = 'true' LIMIT 1"""), {"t": tenant_id, "w": within}):
        return []
    told: list[uuid.UUID] = []
    branches = (await short_of(db, samples=False)).branches if not await one_place(db) else []
    for branch, _, _ in sorted(branches):  # two people opening the app at once claim them in one order
        told += await _tell_branch(db, tenant_id, branch, within)
    low = await low_stock_products(db, 50)
    if not (low or branches) or not await claim_alert(db, tenant_id, "low_stock", within):
        return told
    n = await count_low_stock(db, samples=False) if low else 0
    ar, en = [], []
    if low:
        more = n > 3
        ar.append(f"{counted(n, 'صنف واحد', 'صنفين', 'أصناف', 'صنف')} عند حد الطلب أو أقل{'، منها' if more else ''}: "
                  f"{'، '.join(isolated(p.name) for p in low[:3])}. اعمل أمر شراء.")
        en.append(f"{count(n, 'product')} at or below the reorder point{', including' if more else ''}: "
                  f"{', '.join(isolated(p.name_en or p.name) for p in low[:3])}. Please raise a purchase order.")
    if branches:
        most = [(isolated(name), products) for _, name, products in branches[:3]]
        ar.append(f"في {counted(len(branches), 'فرع واحد', 'فرعين', 'فروع', 'فرع')} أصناف قرّبت تخلص أو خلصت{'، أكترهم' if len(branches) > 3 else ''}: "
                  f"{'، '.join(f'{name} ({products:,})' for name, products in most)}.")
        en.append(f"{count(len(branches), 'branch', 'branches')} with products running low or out{', most of all' if len(branches) > 3 else ''}: "
                  f"{', '.join(f'{name} ({products:,})' for name, products in most)}.")
    return told + await notify_people(
        db, "inventory", tenant_id=tenant_id, everywhere=True, type="low_stock", severity="warning",
        title=("أصناف قرّبت تخلص من المخزن", "Products running low in stock"), body=(" ".join(ar), " ".join(en)), link="/inventory",
        # What it counts, also beyond the three it names: a sale doesn't tell of these again (told_items).
        data={"count": n or len(branches), "items": [str(p.id) for p in low], "daily": True})

