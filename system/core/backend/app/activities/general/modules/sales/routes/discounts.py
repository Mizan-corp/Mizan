"""What the user may take off a sale. Each role's maximum is a setting (settings.json)."""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.sales.services import discounts
from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.auth.models.user import User

router = APIRouter(prefix="/sales", tags=["sales"])


@router.get("/discount-limit")
async def my_discount_limit(db: AsyncSession = Depends(get_db),
                            current_user: User = Depends(require_perm("sales", "pos", "quotations", "sales:discount"))):
    """The most the user may take off a sale, in percent; "0": no discounts."""
    return {"percent": f"{(await discounts.limit_of(db, current_user)).normalize():f}"}
