"""What the posting rules share: the workspace, and where a payment's money is in the ledger."""
import uuid
from dataclasses import replace
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.accounting.services import chart, posting
from app.activities.general.modules.accounting.services.posting import active_source, cr, dr, find, post, reverse_source, today

# What goods leave stock for before their invoice, as inventory names them on the movement (its services/ahead.py;
# accounting works without that module, so it doesn't import it): a website order, its cancelling, a repair.
AHEAD = ("site_order", "site_order_cancel", "repair_ticket")


def tenant_of(obj=None) -> uuid.UUID:
    from app.platform.tenancy.context import current_tenant_id

    tid = getattr(obj, "tenant_id", None) if obj is not None and not isinstance(obj, dict) else (obj or {}).get("tenant_id")
    return tid or current_tenant_id.get()


async def once(key, look):
    """What `look` finds. While entries are held (a whole day's, posting.holding) each thing is looked up once."""
    known = held.known if (held := posting.held()) else {}
    if key not in known:
        known[key] = await look()
    return known[key]


async def shift_warehouse(db: AsyncSession, shift_id) -> uuid.UUID | None:
    if not shift_id:
        return None
    return await once(("shift", shift_id), lambda: db.scalar(text("SELECT warehouse_id FROM shifts WHERE id = :id"), {"id": shift_id}))


async def _money_account(db: AsyncSession, tenant_id: uuid.UUID, kind: str, ref_id: uuid.UUID) -> uuid.UUID:
    return await once((kind, ref_id), lambda: chart.money_account(db, tenant_id, kind, ref_id))


async def drawer_account(db: AsyncSession, tenant_id: uuid.UUID, warehouse_id: uuid.UUID | None) -> uuid.UUID:
    """The cashier drawer of a branch (one account per warehouse, whichever cashier holds it)."""
    return await _money_account(db, tenant_id, "drawer", warehouse_id or tenant_id)


async def payment_account(db: AsyncSession, tenant_id: uuid.UUID, method: str | None, *, safe_id=None, wallet_id=None,
                          drawer_warehouse: uuid.UUID | None = None, bank: uuid.UUID | None = None) -> uuid.UUID:
    """Where the money of one payment line is: the named safe or wallet, else the branch drawer
    for cash, what is still to collect for cash on delivery, what was taken before the bill, else the default bank account for bank,
    cheque and card, or `bank` when it is given. (Credit lines are the
    customer's receivable and are handled by the caller.)"""
    if safe_id:
        return await _money_account(db, tenant_id, "safe", safe_id)
    if wallet_id:
        return await _money_account(db, tenant_id, "wallet", wallet_id)
    if (method or "cash") == "cash":
        return await drawer_account(db, tenant_id, drawer_warehouse)
    if method == "cod":
        return await role(db, tenant_id, "cod_receivable")
    if method == "held":
        return await role(db, tenant_id, "customer_deposits")
    return bank or await once("bank", lambda: chart.default_bank_account(db, tenant_id))


async def source_account(db: AsyncSession, tenant_id: uuid.UUID, *, safe_id=None, wallet_id=None) -> uuid.UUID:
    """The account of the safe (or bank account) or wallet a payment was made from or into."""
    if wallet_id:
        return await _money_account(db, tenant_id, "wallet", wallet_id)
    return await _money_account(db, tenant_id, "safe", safe_id)


async def role(db: AsyncSession, tenant_id: uuid.UUID, name: str) -> uuid.UUID:
    async def look() -> uuid.UUID:
        return (await chart.account_by_role(db, tenant_id, name)).id
    return await once(("role", name), look)


async def opening_entry(db: AsyncSession, tenant_id: uuid.UUID):
    """The opening entry in force, or None."""
    return (await active_source(db, tenant_id, "opening", "opening", "opening"))[0]


async def undo(db: AsyncSession, tenant_id: uuid.UUID, source_type: str, source_id, event: str, *, made_at, lines, memo: str,
               warehouse_id=None, user_id=None) -> None:
    """A document is cancelled: the reversing entry of its own. One from before the opening entry has none, and what it did was
    counted there: its lines are posted the other way round (event 'cancel'), so the customer, the stock and the money's account are
    left without it. What the opening entry never counts is opening equity: sales, costs, expenses, VAT, and bank money with no
    account named, which is in no balance of the shop's. `lines(bank)` makes them, `bank` being where such money goes."""
    if await find(db, tenant_id, source_type, source_id, event) is not None:
        await reverse_source(db, tenant_id, source_type, source_id, event, user_id=user_id, memo=memo)
        return
    opened = await opening_entry(db, tenant_id)
    if opened is None or made_at is None or made_at >= opened.created_at:
        return
    equity = await role(db, tenant_id, "opening_equity")
    made = await lines(equity)
    if not made:
        return
    counted = set((await db.execute(text("""
        SELECT account_id FROM acc_money_accounts WHERE tenant_id = :t AND kind IN ('safe', 'wallet', 'drawer')
        UNION SELECT id FROM acc_accounts WHERE tenant_id = :t AND role IN ('receivables', 'inventory', 'customer_deposits', 'goods_unpriced')
    """), {"t": tenant_id})).scalars())
    back = [replace(ln, debit=ln.credit, credit=ln.debit) for ln in made if ln.account_id in counted]
    rest = sum((ln.debit - ln.credit for ln in back), Decimal("0"))
    await post(db, tenant_id, source_type, source_id, "cancel", today(), [*back, cr(equity, rest) if rest > 0 else dr(equity, -rest)],
               memo=memo, warehouse_id=warehouse_id, user_id=user_id)
