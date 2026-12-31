"""A ticket's private values: its `sensitive` fields, such as the device's password or one the shop added itself.

Every answer says only that one is kept (F.MASK), whoever asks; it is on no paper, message, page of the customer's, file or
search. Whoever may open it (F.may_open) asks for that one by itself, and each opening is a line in the activity log that
names the field and never what was in it. While the ticket is open the same people type or change it, which is a line too. What is `kept_until` "closed" is wiped when the ticket closes: the shop has no use
for it once the device is gone."""
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.repairs.models import RepairTicket
from app.framework import fields as F
from app.framework.hooks import workspace_activity
from app.platform.audit.service import log as audit_log

RECORD = "repair_ticket"
NOTHING_KEPT = "مفيش حاجة محفوظة هنا"
NOT_YOURS = "الخانة دي سرّية، ومالكش صلاحية تفتحها"
NOTHING_TYPED = "اكتبها الأول"
CLOSED = "التذكرة خلصت، فمش هينفع تكتب عليها حاجة سرّية"


async def _theirs(db: AsyncSession, key: str, user) -> dict | None:
    """The field, when it is a private one that is typed; refused to who may not open it."""
    field = next((f for f in await F.fields_for(db, RECORD, await workspace_activity(db)) if f["key"] == key and f["sensitive"]), None)
    if field is not None and not F.may_open(user, field):
        raise HTTPException(status_code=403, detail=NOT_YOURS)
    return None if field is None or field["type"] in ("reference", "structured") else field


async def _line(db: AsyncSession, action: str, ticket: RepairTicket, field: dict, user) -> None:
    await audit_log(db, RECORD, action, user.id, user.full_name, ticket.id, {"field": field.get("label") or field["key"]},
                    ticket.tracking_code, branch_id=ticket.warehouse_id)


async def open_value(db: AsyncSession, ticket: RepairTicket, key: str, user) -> str | bool | list[str]:
    """The caller commits: nothing is shown unless its line is kept."""
    field, value = await _theirs(db, key, user), (ticket.extra or {}).get(key)
    if field is None or value in (None, "", []):
        raise HTTPException(status_code=404, detail=NOTHING_KEPT)
    await _line(db, "open_private", ticket, field, user)
    return value if isinstance(value, bool) else [str(v) for v in value] if isinstance(value, list) else str(value)


async def write_value(db: AsyncSession, ticket: RepairTicket, key: str, value, user, *, closed: bool) -> None:
    """Typed after the device was taken in, or changed. The caller commits."""
    field = await _theirs(db, key, user)
    if field is None or field.get("readonly"):
        raise HTTPException(status_code=404, detail=NOTHING_KEPT)
    if closed:
        raise HTTPException(status_code=409, detail=CLOSED)
    value = value.strip() if isinstance(value, str) else value
    if value in ("", [], F.MASK):
        raise HTTPException(status_code=422, detail=NOTHING_TYPED)
    ticket.extra = await F.clean_extra(db, RECORD, {key: value}, await workspace_activity(db), partial=True, current=ticket.extra)
    await _line(db, "write_private", ticket, field, user)


async def wipe(db: AsyncSession, ticket: RepairTicket) -> None:
    """The ticket closed. A field the shop hid since is wiped too."""
    gone = {f["key"] for f in await F.fields_for(db, RECORD, await workspace_activity(db), include_hidden=True) if f.get("kept_until") == "closed"}
    if gone & set(ticket.extra or {}):
        ticket.extra = {k: v for k, v in ticket.extra.items() if k not in gone}
