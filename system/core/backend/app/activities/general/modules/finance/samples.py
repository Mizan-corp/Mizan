"""Finance: the sample wallets and the sample opening balance of the safe, for framework/samples.py. The
safe itself stays, with the owner's cash only: the sample balance comes out of it and out of its
statement. Where he spent more than was really there, the shortfall is written as a deposit he can see."""
from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.finance.services import safes
from app.framework.samples import Plan, Samples, Table

NOTE = "مبالغ اتصرفت من رصيد تجريبي (مسح البيانات التجريبية)"


async def plan(db: AsyncSession, tid: uuid.UUID, p: Plan) -> dict:
    """{safe: (its sample opening balance, the owner's own cash in it)}. The note: that cash."""
    cash = {r.id: (Decimal(r.balance) - Decimal(r.moved), Decimal(r.moved)) for r in (await db.execute(text("""
        SELECT s.id, s.balance, COALESCE(SUM(CASE x.tx_type WHEN 'deposit' THEN x.amount ELSE -x.amount END), 0) AS moved
        FROM safes s LEFT JOIN safe_transactions x ON x.safe_id = s.id
        WHERE s.tenant_id = :t AND s.id = ANY(:ids) GROUP BY s.id"""), {"t": tid, "ids": list(p.samples["safes"])})).all()}
    if cash:
        p.notes["finance"] = {"cash": str(sum(max(own, Decimal("0")) for _, own in cash.values()))}
    return cash


async def remove(db: AsyncSession, tid: uuid.UUID, p: Plan, cash: dict, user) -> None:
    for safe, (sample, own) in cash.items():
        for sql in ("UPDATE safes SET balance = balance - :a WHERE tenant_id = :t AND id = :id",
                    "UPDATE safe_transactions SET balance_after = balance_after - :a WHERE tenant_id = :t AND safe_id = :id"):
            await db.execute(text(sql), {"t": tid, "a": sample, "id": safe})
        if own < 0:
            await safes._post(db, safe, "deposit", -own, NOTE, user.id)


SAMPLES = Samples(
    tables=(Table("payment_wallets", column="wallet_id", flagged=True, system=("balance",)),
            Table("safes", column="safe_id", flagged=True, compared=False, always_kept=True)),
    plan=plan, remove=remove,
)
