"""What the settings pages show of this module beside its own store (settings.json)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.finance.models.payment_wallet import PaymentWallet


async def values(db: AsyncSession) -> dict[str, Any]:
    names = (await db.scalars(select(PaymentWallet.name).where(PaymentWallet.is_active).order_by(PaymentWallet.name))).all()
    return {"wallets": {"ar": "، ".join(names), "en": ", ".join(names)}}
