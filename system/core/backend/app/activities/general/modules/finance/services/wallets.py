"""Wallet service — all wallet balance changes go through here."""
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.activities.general.modules.finance.services import accounts
from app.platform.tenancy.context import bound_tenant_id


async def record_wallet_tx(
    db: AsyncSession,
    wallet_id: uuid.UUID,
    amount: Decimal,  # positive = money in, negative = money out
    tx_type: str,
    ref_id: uuid.UUID = None,
    note: str = None,
    created_by: uuid.UUID = None,
    at: datetime | None = None,
    id: uuid.UUID | None = None,  # noqa: A002
):
    """Record a wallet transaction (now, or `at`; under `id` when it is given) and update balance atomically."""
    if amount < 0:
        # Lock the wallet row to prevent concurrent overdraft
        row = await db.execute(text(
            "SELECT balance FROM payment_wallets WHERE id = :wid FOR UPDATE"
        ), {"wid": wallet_id})
        current = row.scalar() or Decimal("0")
        if current + amount < 0:
            from app.core.exceptions import BusinessError
            raise BusinessError(f"رصيد المحفظة غير كافٍ ({current} ج.م متاح، المطلوب {abs(amount)} ج.م)")

    await db.execute(text("""
        INSERT INTO wallet_transactions (id, wallet_id, amount, tx_type, ref_id, note, created_by, created_at)
        VALUES (COALESCE(:id, gen_random_uuid()), :wid, :amt, :type, :ref, :note, :uid, COALESCE(CAST(:at AS timestamptz), now()))
    """), {"id": id, "wid": wallet_id, "amt": amount, "type": tx_type,
           "ref": ref_id, "note": note, "uid": created_by, "at": at})
    await db.execute(text(
        "UPDATE payment_wallets SET balance = balance + :amt WHERE id = :wid"
    ), {"amt": amount, "wid": wallet_id})


async def get_wallet_history(db: AsyncSession, wallet_id: uuid.UUID, limit: int = 100):
    if limit <= 0:
        limit = 100
    rows = await db.execute(text("""
        SELECT wt.*, u.full_name as user_name
        FROM wallet_transactions wt
        LEFT JOIN users u ON u.id = wt.created_by
        WHERE wt.tenant_id = :tid AND wt.wallet_id = :wid
        ORDER BY wt.created_at DESC LIMIT :lim
    """), {"tid": bound_tenant_id(), "wid": wallet_id, "lim": limit})
    return [dict(r._mapping) for r in rows.fetchall()]


DUPLICATE_NAME = "توجد محفظة بنفس الاسم. اختر اسمًا آخر."


async def create_wallet(db, user, name: str, wallet_type: str, phone, warehouse_id=None) -> dict:
    """A new payment wallet. Deleting a wallet only deactivates it, so adding the same name again
    brings it back; an active wallet with the same name is a 409."""
    from fastapi import HTTPException
    from sqlalchemy.exc import IntegrityError

    params = {"name": name.strip(), "type": wallet_type, "phone": phone, "tid": user.tenant_id, "branch": warehouse_id}
    await accounts.branch_given(db, user, {}, {"warehouse_id": warehouse_id})
    row = (await db.execute(text(
        "UPDATE payment_wallets SET is_active=true, type=:type, phone=:phone, warehouse_id=:branch "
        "WHERE tenant_id=:tid AND name=:name AND is_active=false RETURNING *"
    ), params)).fetchone()
    if row is None:
        try:
            async with db.begin_nested():
                row = (await db.execute(text(
                    "INSERT INTO payment_wallets (tenant_id, name, type, phone, warehouse_id) VALUES (:tid, :name, :type, :phone, :branch) RETURNING *"
                ), params)).fetchone()
        except IntegrityError:
            raise HTTPException(status_code=409, detail=DUPLICATE_NAME) from None
    return dict(row._mapping)
