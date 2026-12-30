"""The repair tickets among the files of the workspace's data (platform/exports)."""
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.repairs.service import RECORD, stages_of
from app.platform.exports.files import File
from app.platform.tenancy.clock import TZ_NAME

TICKETS = f"""
    SELECT t.tracking_code, (t.created_at AT TIME ZONE '{TZ_NAME}')::date AS date, t.customer_name AS customer,
           t.customer_phone AS phone, t.device_label AS device, t.fault, t.stage, t.internal_note, t.extra
    FROM repair_tickets t
    WHERE t.tenant_id = :tid"""


async def _stages(db: AsyncSession) -> dict[str, dict[str, str]]:
    return {"stage": {s["id"]: s["name"] for s in await stages_of(db)}}


FILES = (
    File("repairs", "تذاكر الصيانة", "Repair tickets", icon="Wrench", order=90, sql=TICKETS, by="t.created_at DESC, t.id",
         record=RECORD, words=_stages),
)
