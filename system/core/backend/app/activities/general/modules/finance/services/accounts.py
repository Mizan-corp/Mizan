"""The safe, bank account or wallet somebody names for a payment: is it the shop's, in use, and one that this way of
paying goes into. Whoever may take the payment may name any of them, as for a customer's payment. Each refusal has a `code`,
for a caller that acts on it. A bank account is a safe of type `bank` (models/safe.py)."""
import uuid
from collections.abc import Iterable
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Refusal
from app.platform.tenancy.context import bound_tenant_id

INTO_BANK = ("bank", "card", "cheque")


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
