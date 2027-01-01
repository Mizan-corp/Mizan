"""The safe, bank account or wallet somebody names for a payment: is it the shop's, in use, and one that this way of
paying goes into. Each refusal has a `code`, for a caller that acts on it. A bank account is a safe of type `bank` (models/safe.py).

An account belongs to a branch, or to the whole company when it names none. Who works in some branches only
(platform/permissions/branches.py) puts money into the accounts of those branches and into the company's, and takes it out of, or
reads and changes, those of the branches alone. `offered` is the one list, for every form that asks where money goes, with
`theirs` on each account; what came back from the form is checked by `must_reach` (money in) or `must_run` (everything else)."""
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.finance.services.access import can, sees_balances
from app.core.exceptions import NotFoundError, Refusal
from app.platform.permissions.branches import called, must_work_in, readable, runs_company
from app.platform.tenancy.context import bound_tenant_id

INTO_BANK = ("bank", "card", "cheque")
# Cash held by a person is the company's until its row names a branch; it is run where they work.
_THEIRS = """(a.warehouse_id = ANY(:mine) OR a.holder_id IN (SELECT uw.user_id FROM user_warehouses uw WHERE uw.warehouse_id = ANY(:mine)))"""
_ACCOUNTS = """(SELECT id, name, warehouse_id, holder_id FROM safes WHERE tenant_id = :t
          UNION ALL SELECT id, name, warehouse_id, NULL::uuid FROM payment_wallets WHERE tenant_id = :t)"""
_IN_ORDER = "a.is_active DESC, CASE WHEN a.warehouse_id = :branch THEN 0 WHEN a.warehouse_id IS NULL THEN 1 ELSE 2 END, w.name"
NOT_YOURS = ("رد الفلوس من مكان غير اللي دخلته محتاج حد معاه صلاحية المالية.",
             "Giving money back from another place than it went into takes someone with the finance permission.")


@dataclass(frozen=True)
class Place:
    """Where money goes or comes from: cash in the drawer or a safe, a wallet, or a bank account."""
    method: str
    safe_id: uuid.UUID | None = None
    wallet_id: uuid.UUID | None = None


DRAWER = Place("cash")


async def offered(db: AsyncSession, user, branch: uuid.UUID | None = None, *, wallets: bool = False, stopped: bool = False,
                  people: bool = False) -> list[dict]:
    """The safes and bank accounts (or, with `wallets`, the wallets) this person may choose: those of `branch`,
    then the company's, then the other branches'. `branch` in each row is its branch's name. `theirs`: money may come out
    of it too. `balance` is None where they may not see it, which is never one of theirs."""
    mine, whole = list((await readable(db, user)).warehouses or ()), await _whole(db, user)
    table, last = ("payment_wallets", "a.type, a.name") if wallets else ("safes", "a.name")
    theirs = "a.warehouse_id = ANY(:mine)" if wallets else _THEIRS
    held = "" if wallets else "" if people and whole else f" AND (a.safe_type <> 'person' OR {theirs})" if people else " AND a.safe_type <> 'person'"
    every = await runs_company(db, user)
    limit = "" if every else " AND (a.warehouse_id IS NULL OR a.warehouse_id = ANY(:mine))"
    rows = (await db.execute(text(f"""
        SELECT a.*, w.name AS branch, (:whole OR {theirs}) IS TRUE AS theirs FROM {table} a LEFT JOIN warehouses w ON w.id = a.warehouse_id
         WHERE a.tenant_id = :t AND (:stopped OR a.is_active){held}{limit} ORDER BY {_IN_ORDER}, {last}
    """), {"t": bound_tenant_id(), "branch": branch, "stopped": stopped, "mine": mine, "whole": whole})).mappings().all()
    seen = sees_balances(user)
    return [{**r, "balance": r["balance"] if seen and r["theirs"] else None} for r in rows]


async def _whole(db: AsyncSession, user) -> bool:
    """The company's accounts are theirs as well: they reach every branch, or don't hold `finance` in a shop that hasn't given any
    account a branch yet, where all of them are the company's and are used as they always were."""
    return await runs_company(db, user) or (not can(user, "finance") and not await _by_branch(db))


async def _by_branch(db: AsyncSession) -> bool:
    """The shop has given at least one account a branch."""
    return bool(await db.scalar(text("""
        SELECT EXISTS (SELECT 1 FROM safes WHERE tenant_id = :t AND warehouse_id IS NOT NULL)
            OR EXISTS (SELECT 1 FROM payment_wallets WHERE tenant_id = :t AND warehouse_id IS NOT NULL)"""), {"t": bound_tenant_id()}))


async def must_reach(db: AsyncSession, user, *accounts: uuid.UUID | None) -> None:
    """The safes and wallets somebody chose to put money into are ones they may use. Not asked of money that goes back where it
    came from: they didn't choose the place."""
    named = {a for a in accounts if a}
    if not named or await runs_company(db, user):
        return
    for one in await _elsewhere(db, user, named):
        if one.warehouse_id:
            raise _not_added(one)


async def must_run(db: AsyncSession, user, *accounts: uuid.UUID | None) -> None:
    """The safes and wallets whose money somebody takes out, or that they open, change or stop, are theirs."""
    for one in await _not_theirs(db, user, {a for a in accounts if a}):
        if one.warehouse_id:
            raise _not_added(one)
        raise Refusal(403, f"«{one.name}» بتاعة الشركة كلها، والصرف منها وحسابها للمدير العام. اختار من بتوع فرعك.",
                      f"“{one.name}” belongs to the whole company, and only a general manager pays from it or opens it. Choose one of your branch's.",
                      code="account_company")


async def _not_theirs(db: AsyncSession, user, named: set[uuid.UUID]) -> list:
    """Of these accounts, the ones whose money isn't this person's to take out or to read."""
    if not named or await runs_company(db, user):
        return []
    whole = await _whole(db, user)
    return [one for one in await _elsewhere(db, user, named) if one.warehouse_id or not whole]


async def _elsewhere(db: AsyncSession, user, named: set[uuid.UUID]) -> list:
    """Of these accounts, the ones that aren't of the branches this person works in, nor held by somebody there."""
    mine = list((await readable(db, user)).warehouses or ())
    return list((await db.execute(text(f"""
        SELECT a.id, a.name, a.warehouse_id, w.name AS branch FROM {_ACCOUNTS} a LEFT JOIN warehouses w ON w.id = a.warehouse_id
         WHERE a.id = ANY(:ids) AND {_THEIRS} IS NOT TRUE ORDER BY a.name"""),
                                  {"t": bound_tenant_id(), "ids": list(named), "mine": mine})).all())


def _not_added(one) -> Refusal:
    return Refusal(403, f"«{one.name}» تبع {called(one.branch)}، وانت مش مضاف عليه. اختار مكان من فرعك أو من بتوع الشركة.",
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


async def branch_given(db: AsyncSession, user, account: Mapping, changes: Mapping) -> dict:
    """The branch somebody gives an account is one of the shop's and one they work in; one of no branch is the company's to make.
    What the audit log says of it, by its name, when it changes."""
    was, now = account.get("warehouse_id"), changes.get("warehouse_id")
    if "warehouse_id" not in changes or (account and was == now):
        return {}
    if now is None and not await runs_company(db, user):
        raise Refusal(403, "حساب للشركة كلها بيعمله المدير العام. اختار فرع من فروعك.",
                      "Only a general manager makes an account for the whole company. Choose one of your branches.", field="warehouse_id", code="company_only")
    if now:
        await must_work_in(db, user, now)
    names = dict((await db.execute(text("SELECT id, name FROM warehouses WHERE tenant_id = :t AND id = ANY(:ids)"),
                                   {"t": bound_tenant_id(), "ids": [b for b in (was, now) if b]})).all())
    if now and now not in names:
        raise NotFoundError("الفرع غير موجود")
    return {"branch": {"from": names.get(was), "to": names.get(now)}}


async def into(db: AsyncSession, method: str, safe_id: uuid.UUID | None, wallet_id: uuid.UUID | None, branch: uuid.UUID) -> uuid.UUID | None:
    """The account a payment names; for a transfer or a cheque that names none, the only bank account its branch can use (its own
    or the company's): a page from before it asked sends none. None when there is none, or more than one: nobody guesses, and
    `check` refuses it."""
    if safe_id or wallet_id or method not in INTO_BANK or method == "card":
        return safe_id
    these = (await db.execute(text("""
        SELECT id FROM safes WHERE tenant_id = :t AND is_active AND safe_type = 'bank' AND (warehouse_id IS NULL OR warehouse_id = :b) LIMIT 2"""),
                              {"t": bound_tenant_id(), "b": branch})).scalars().all()
    return these[0] if len(these) == 1 else None


async def check(db: AsyncSession, method: str, safe_id: uuid.UUID | None = None, wallet_id: uuid.UUID | None = None) -> None:
    """Money paid by `method` can go into, or come out of, the account named. Only cash may name none: it has the drawer. Any other
    way that names none would be in no account at all."""
    if safe_id and wallet_id:
        raise Refusal(400, "اختار مكان واحد للمبلغ: خزنة أو محفظة.", "Choose one place for the money: a safe or a wallet.",
                      "safe_id", code="account_two")
    if method == "wallet" and not wallet_id:
        raise Refusal(400, "اختار المحفظة اللي استلمت المبلغ.", "Choose the wallet that took the money.", "wallet_id", code="account_missing")
    if method in INTO_BANK and not safe_id and not wallet_id:
        raise Refusal(400, *await _which_bank(db, method), "safe_id", code="account_missing")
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


async def _which_bank(db: AsyncSession, method: str) -> tuple[str, str]:
    """What is missing: the shop has no bank account, or nobody said which. A page from before it asked shows no list."""
    if not await db.scalar(text("SELECT EXISTS (SELECT 1 FROM safes WHERE tenant_id = :t AND is_active AND safe_type = 'bank')"), {"t": bound_tenant_id()}):
        return ("مفيش حساب بنكي لسه يدخل فيه المبلغ. اللي معاه صلاحية المالية يضيفه من «الخزائن والمصروفات».",
                "There is no bank account yet for this money. Someone with the finance permission adds it in “Safes & expenses”.")
    if method == "card":
        return "اختار الحساب البنكي اللي الكارت بينزل عليه.", "Choose the bank account card payments go to."
    return ("اختار الحساب البنكي اللي المبلغ دخله. لو مش ظاهر عندك، حدّث الصفحة.",
            "Choose the bank account this money went into. If you don’t see it, refresh the page.")


THEN = "اختار مكان تاني", "Choose another place"


async def stuck(db: AsyncSession, going: Iterable[tuple[uuid.UUID | None, uuid.UUID | None, Decimal]], user,
                then: tuple[str, str] = THEN) -> dict[uuid.UUID, Refusal]:
    """Of the accounts that money goes back out of, each (wallet, safe, amount), which the caller has locked: those that can't
    pay their share, by id, and why. One is stopped, or has less than what goes out of it: how much is in it is only for who
    sees balances (access.py) and only of an account of theirs, as is putting it right. `then`: what `user` can do."""
    total: dict[tuple, Decimal] = {}
    for wallet_id, safe_id, amount in going:
        if (wallet_id or safe_id) and amount > 0:
            total[wallet_id, safe_id] = total.get((wallet_id, safe_id), Decimal("0")) + amount
    away = {one.id for one in await _not_theirs(db, user, {wallet or safe for wallet, safe in total})}
    out: dict[uuid.UUID, Refusal] = {}
    for (wallet_id, safe_id), amount in total.items():
        account = wallet_id or safe_id
        sees, moves = (account not in away and may for may in (sees_balances(user), can(user, "finance")))
        row = (await db.execute(text("SELECT name, balance, is_active, false AS bank FROM payment_wallets WHERE id = :id AND tenant_id = :t"
                                     if wallet_id else
                                     "SELECT name, balance, is_active, safe_type = 'bank' AS bank FROM safes WHERE id = :id AND tenant_id = :t"),
                                {"id": account, "t": bound_tenant_id()})).one()
        if not row.is_active:
            turn_on = ("شغّلها الأول", "turn it on first") if moves else ("اطلب من المدير يشغّلها", "ask a manager to turn it on")
            out[account] = Refusal(400, f"الفلوس دخلت «{row.name}»، وهي موقوفة. {then[0]}، أو {turn_on[0]}.",
                                   f"The money went into “{row.name}”, which is stopped. {then[1]}, or {turn_on[1]}.",
                                   code="account_stopped", about={"account": str(account), "amount": str(amount)})
        elif row.balance < amount:
            why = ((f"{'فيه' if row.bank else 'فيها'} {row.balance:,.2f} ج.م والمرتجع {amount:,.2f} ج.م",
                    f"has EGP {row.balance:,.2f} and the return is EGP {amount:,.2f}") if sees else
                   (f"{'مفيهوش' if row.bank else 'مفيهاش'} كفاية للمرتجع ده", "doesn’t have enough for this return"))
            top_up = (("حوّل الفرق الأول", "move the difference into it first") if moves else
                      ("اطلب من المدير يحوّل الفرق", "ask a manager to move the difference into it"))
            out[account] = Refusal(400, f"«{row.name}» {why[0]}. {then[0]}، أو {top_up[0]}.", f"“{row.name}” {why[1]}. {then[1]}, or {top_up[1]}.",
                                   code="account_short", about={"account": str(account), "amount": str(amount)})
    return out


async def can_give_back(db: AsyncSession, going: Iterable[tuple[uuid.UUID | None, uuid.UUID | None, Decimal]], user,
                        then: tuple[str, str] = THEN) -> None:
    """Refused, for the first of them, when an account that money goes back out of can't pay it."""
    for refusal in (await stuck(db, going, user, then)).values():
        raise refusal
