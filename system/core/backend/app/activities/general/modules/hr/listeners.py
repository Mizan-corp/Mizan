"""What happens elsewhere that a salary follows (app/framework/events.py). The first two correct what HR already recorded, so they
run while it is off too."""
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.hr.services import shortages
from app.activities.general.modules.hr.services.attendance_feature import on_feature_turned
from app.framework.events import always


@always
async def on_shift_recounted(db: AsyncSession, *, shift, sale, **_) -> None:
    await shortages.follow(db, shift.id, sale.created_by)


@always
async def on_payment_reversed(db: AsyncSession, *, payment, reversal, user_id, shortage=None, **_) -> None:
    if shortage:  # found never taken: it explains this much of its shift's shortage
        await shortages.follow(db, payment.shift_id, user_id, correction_id=reversal.id)


LISTENERS = {"shift.recounted": on_shift_recounted, "customer_payment.reversed": on_payment_reversed, "feature.turned": on_feature_turned}
