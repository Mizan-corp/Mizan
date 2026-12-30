"""The safe, bank account or wallet somebody names for a payment: is it the shop's, in use, and one that this way of
paying goes into. Each refusal has a `code`, for a caller that acts on it. A bank account is a safe of type `bank` (models/safe.py).

An account belongs to a branch, or to the whole company when it names none. Whoever may take or pay money uses the accounts
of the branches they read and the company's (platform/permissions/branches.py); `finance` opens them all. `offered` is the
one list, for every form that asks where money goes, and `must_reach` the one check of what came back from it."""
import uuid
from collections.abc import Iterable, Mapping
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, Refusal
from app.platform.permissions.branches import Branches, called, readable, reads_every_branch
from app.platform.tenancy.context import bound_tenant_id

INTO_BANK = ("bank", "card", "cheque")
OPENS_ALL = ("finance",)
_IN_ORDER = "a.is_active DESC, CASE WHEN a.warehouse_id = :branch THEN 0 WHEN a.warehouse_id IS NULL THEN 1 ELSE 2 END, w.name"


async def offered(db: AsyncSession, user, branch: uuid.UUID | None = None, *, wallets: bool = False, stopped: bool = False,
                  people: bool = False) -> list[dict]:
    """The safes and bank accounts (or, with `wallets`, the wallets) this person may choose: those of `branch`,
    then the company's, then the other branches'. `branch` in each row is its branch's name. `balance` is None
    where they may not see it: the company's, for who is limited to branches, once the shop has given an account a branch."""
    from app.activities.general.modules.finance.services.access import sees_balances

    mine = await readable(db, user, also=OPENS_ALL)
    t = {"t": bound_tenant_id()}
    table, last = ("payment_wallets", "a.type, a.name") if wallets else ("safes", "a.name")
    limit = "" if mine.everything else " AND (a.warehouse_id IS NULL OR a.warehouse_id = ANY(:mine))"
    held = "" if people or wallets else " AND a.safe_type <> 'person'"
    rows = (await db.execute(text(f"""
        SELECT a.*, w.name AS branch FROM {table} a LEFT JOIN warehouses w ON w.id = a.warehouse_id
         WHERE a.tenant_id = :t AND (:stopped OR a.is_active){held}{limit} ORDER BY {_IN_ORDER}, {last}
    """), {**t, "branch": branch, "stopped": stopped, **({} if mine.everything else {"mine": list(mine.warehouses)})})).mappings().all()
    whose = mine.everything or not await _by_branch(db)
    seen = sees_balances(user)
    return [{**r, "balance": r["balance"] if seen and (whose or r["warehouse_id"]) else None} for r in rows]


async def _by_branch(db: AsyncSession) -> bool:
    """The shop has given at least one account a branch. Until then every one is the company's, and is seen as it always was."""
    return bool(await db.scalar(text("""
        SELECT EXISTS (SELECT 1 FROM safes WHERE tenant_id = :t AND warehouse_id IS NOT NULL)
            OR EXISTS (SELECT 1 FROM payment_wallets WHERE tenant_id = :t AND warehouse_id IS NOT NULL)"""), {"t": bound_tenant_id()}))


async def must_reach(db: AsyncSession, user, *accounts: uuid.UUID | None) -> None:
    """The safes and wallets somebody chose are ones they may use. Not asked of money that goes back where it came from: they
    didn't choose the place."""
    named = {a for a in accounts if a}
    if not named or reads_every_branch(user, *OPENS_ALL):
        return
    away = (await db.execute(text("""
        SELECT a.name, a.warehouse_id, w.name AS branch
          FROM (SELECT id, name, warehouse_id FROM safes WHERE tenant_id = :t
                UNION ALL SELECT id, name, warehouse_id FROM payment_wallets WHERE tenant_id = :t) a
          JOIN warehouses w ON w.id = a.warehouse_id WHERE a.id = ANY(:ids) ORDER BY a.name"""),
                              {"t": bound_tenant_id(), "ids": list(named)})).all()
    if not away:
        return
    mine: Branches = await readable(db, user, also=OPENS_ALL)
    for one in away:
        if not mine.cover(one.warehouse_id):
            raise Refusal(403, f"«{one.name}» تبع {called(one.branch)}، وانت مش مضاف عليه. اختار مكان من فرعك أو من بتوع الشركة.",
                          f"“{one.name}” belongs to {one.branch}, and you aren't added to it. Choose one of your branch's or the company's.",
                          code="account_elsewhere")


async def cash_safe(db: AsyncSession, branch: uuid.UUID | None) -> uuid.UUID | None:
    """Where a branch's cash goes when nobody is asked: its own cash safe, or the company's when it has none. None when there
    are several to choose from. Only for a closing a manager approved: a cashier who closes alone says where it went himself."""
    rows = (await db.execute(text("""
        SELECT id, warehouse_id FROM safes WHERE tenant_id = :t AND is_active AND safe_type NOT IN ('bank', 'person')
           AND (warehouse_id IS NULL OR warehouse_id = :b)"""), {"t": bound_tenant_id(), "b": branch})).all()
    own = [r.id for r in rows if r.warehouse_id]
    these = own or [r.id for r in rows]
    return these[0] if len(these) == 1 else None


async def branch_given(db: AsyncSession, account: Mapping, changes: Mapping) -> dict:
    """The branch somebody gives an account is one of the shop's. What the audit log says of it, by its name, when it changes."""
    was, now = account.get("warehouse_id"), changes.get("warehouse_id")
    if "warehouse_id" not in changes or was == now:
        return {}
    names = dict((await db.execute(text("SELECT id, name FROM warehouses WHERE tenant_id = :t AND id = ANY(:ids)"),
                                   {"t": bound_tenant_id(), "ids": [b for b in (was, now) if b]})).all())
    if now and now not in names:
        raise NotFoundError("الفرع غير موجود")
    return {"branch": {"from": names.get(was), "to": names.get(now)}}


async def check(db: AsyncSession, method: str, safe_id: uuid.UUID | None = None, wallet_id: uuid.UUID | None = None) -> None:
    """Money paid by `method` can go into, or come out of, the account named. None named is the caller's to judge, except a
    card's and a wallet's: neither has a place of its own."""
    if safe_id and wallet_id:
        raise Refusal(400, "اختار مكان واحد للمبلغ: خزنة أو محفظة.", "Choose one place for the money: a safe or a wallet.",
                      "safe_id", code="account_two")
    if method == "wallet" and not wallet_id:
        raise Refusal(400, "اختار المحفظة اللي استلمت المبلغ.", "Choose the wallet that took the money.", "wallet_id", code="account_missing")
    if method == "card" and not safe_id:
        raise Refusal(400, "اختار الحساب البنكي اللي الكارت بينزل عليه.", "Choose the bank account card payments go to.",
                      "safe_id", code="account_missing")
    if wallet_id:
        if method != "wallet":
            raise Refusal(400, "المحفظة للدفع بالمحفظة بس.", "A wallet is only for wallet payments.", "wallet_id", code="account_kind")
        active = (await db.execute(text("SELECT is_active FROM payment_wallets WHERE id = :id AND tenant_id = :t"),
                                   {"id": wallet_id, "t": bound_tenant_id()})).scalar_one_or_none()
        if active is None:
            raise Refusal(404, "المحفظة دي مش موجودة.", "This wallet doesn’t exist.", "wallet_id", code="account_unknown")
        if not active:
            raise Refusal(400, "المحفظة دي موقوفة. اختار غيرها.", "This wallet is stopped. Choose another.", "wallet_id", code="account_stopped")
    if safe_id:
        safe = (await db.execute(text("SELECT name, safe_type, is_active FROM safes WHERE id = :id AND tenant_id = :t"),
                                 {"id": safe_id, "t": bound_tenant_id()})).one_or_none()
        if safe is None:
            raise Refusal(404, "الخزنة دي مش موجودة.", "This safe doesn’t exist.", "safe_id", code="account_unknown")
        if not safe.is_active:
            raise Refusal(400, f"«{safe.name}» موقوفة. اختار غيرها.", f"“{safe.name}” is stopped. Choose another.", "safe_id",
                          code="account_stopped")
        if (safe.safe_type == "bank") != (method in INTO_BANK) or method not in ("cash", *INTO_BANK):
            raise Refusal(400, *((f"«{safe.name}» حساب بنكي، والكاش بيدخل خزنة. اختار خزنة.", f"“{safe.name}” is a bank account, and cash goes into a safe. Choose a safe.")
                                 if safe.safe_type == "bank" else
                                 (f"«{safe.name}» خزنة كاش. اختار حساب بنكي.", f"“{safe.name}” is a cash safe. Choose a bank account.")),
                          "safe_id", code="account_kind")


async def can_give_back(db: AsyncSession, going: Iterable[tuple[uuid.UUID | None, uuid.UUID | None, Decimal]]) -> None:
    """Money goes back out of the accounts it came into, each (wallet, safe, amount), which the caller has locked: they have it,
    and no safe or bank account of them is stopped. A stopped wallet still gives back what came into it, as it always has."""
    total: dict[tuple, Decimal] = {}
    for wallet_id, safe_id, amount in going:
        if (wallet_id or safe_id) and amount > 0:
            total[wallet_id, safe_id] = total.get((wallet_id, safe_id), Decimal("0")) + amount
    for (wallet_id, safe_id), amount in total.items():
        row = (await db.execute(text("SELECT name, balance, true AS is_active, false AS bank FROM payment_wallets WHERE id = :id AND tenant_id = :t"
                                     if wallet_id else
                                     "SELECT name, balance, is_active, safe_type = 'bank' AS bank FROM safes WHERE id = :id AND tenant_id = :t"),
                                {"id": wallet_id or safe_id, "t": bound_tenant_id()})).one()
        if not row.is_active:
            raise Refusal(400, f"الفلوس دخلت «{row.name}»، وهي موقوفة. شغّلها الأول، وبعدين رجّع.",
                          f"The money went into “{row.name}”, which is stopped. Turn it on first, then try again.", code="account_stopped")
        if row.balance < amount:
            raise Refusal(400, f"«{row.name}» {'فيه' if row.bank else 'فيها'} {row.balance:,.2f} ج.م والمرتجع {amount:,.2f} ج.م. حوّل الفرق الأول، وبعدين رجّع.",
                          f"“{row.name}” has EGP {row.balance:,.2f} and the return is EGP {amount:,.2f}. Move the difference into it first, then try again.",
                          code="account_short")
