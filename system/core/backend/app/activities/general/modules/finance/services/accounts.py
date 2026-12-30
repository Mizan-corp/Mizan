"""The safe, bank account or wallet somebody names for a payment: is it the shop's, in use, and one that this way of
paying goes into. Whoever may take the payment may name any of them, as for a customer's payment. Each refusal has a `code`,
for a caller that acts on it. A bank account is a safe of type `bank` (models/safe.py)."""
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.finance.services.access import can, sees_balances
from app.core.exceptions import Refusal
from app.platform.tenancy.context import bound_tenant_id

INTO_BANK = ("bank", "card", "cheque")
NOT_YOURS = ("رد الفلوس من مكان غير اللي دخلته محتاج حد معاه صلاحية المالية.",
             "Giving money back from another place than it went into takes someone with the finance permission.")


@dataclass(frozen=True)
class Place:
    """Where money goes or comes from: cash in the drawer or a safe, a wallet, or a bank account."""
    method: str
    safe_id: uuid.UUID | None = None
    wallet_id: uuid.UUID | None = None


DRAWER = Place("cash")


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


THEN = "اختار مكان تاني", "Choose another place"


async def stuck(db: AsyncSession, going: Iterable[tuple[uuid.UUID | None, uuid.UUID | None, Decimal]], user,
                then: tuple[str, str] = THEN) -> dict[uuid.UUID, Refusal]:
    """Of the accounts that money goes back out of, each (wallet, safe, amount), which the caller has locked: those that can't
    pay their share, by id, and why. One is stopped, or has less than what goes out of it: how much is in it is only for who
    sees balances (access.py). `then`: what `user` can do."""
    sees, moves = sees_balances(user), can(user, "finance")
    total: dict[tuple, Decimal] = {}
    for wallet_id, safe_id, amount in going:
        if (wallet_id or safe_id) and amount > 0:
            total[wallet_id, safe_id] = total.get((wallet_id, safe_id), Decimal("0")) + amount
    out: dict[uuid.UUID, Refusal] = {}
    for (wallet_id, safe_id), amount in total.items():
        account = wallet_id or safe_id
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
