"""Discounts: what the user may take off, and each role's maximum."""
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.sales.services import discounts
from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.auth.models.user import User

router = APIRouter(prefix="/sales", tags=["sales"])


class DiscountLimits(BaseModel):
    """Role code -> the most it may take off, in percent."""
    limits: dict[str, Annotated[Decimal, Field(ge=0, le=100, decimal_places=2)]] = Field(..., max_length=200)


@router.get("/discount-limit")
async def my_discount_limit(db: AsyncSession = Depends(get_db),
                            current_user: User = Depends(require_perm("sales", "pos", "quotations"))):
    """The most the user may take off a sale, in percent; "0": no discounts."""
    return {"percent": f"{(await discounts.limit_of(db, current_user)).normalize():f}"}


@router.get("/discount-limits")
async def discount_limits(db: AsyncSession = Depends(get_db), _=Depends(require_perm("users"))):
    return await discounts.roles(db)


@router.put("/discount-limits")
async def save_discount_limits(data: DiscountLimits, db: AsyncSession = Depends(get_db),
                               current_user: User = Depends(require_perm("users"))):
    await discounts.save(db, data.limits, current_user)
    return await discounts.roles(db)
