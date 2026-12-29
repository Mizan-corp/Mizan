"""Counts that reached the server after their stocktake was approved. They change no stock and are never
dropped: the record names each product with what it was approved at and what it comes to with them, and
whoever approves is told. Functions don't commit.
"""
import uuid
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models import Product
from app.activities.general.modules.inventory.models.stocktake import APPROVED
from app.activities.general.modules.inventory.services.counting import APPROVE
from app.activities.general.modules.inventory.stocktake import service
from app.framework.settings import counted
from app.platform.notifications.write import count, isolated, notify_people
from app.platform.tenancy.context import bound_tenant_id

TYPE = "stocktake_late"
NAMED = 3  # products named in the notification; the record has them all


async def lines(db: AsyncSession, stocktake_id: uuid.UUID) -> list[dict]:
    """The products late counts are about. One counted again since (an older round) isn't: its phone was told."""
    now_in = await service.rounds(db, stocktake_id)
    rows = (await db.execute(text("SELECT DISTINCT product_id, round FROM stocktake_entries WHERE tenant_id = :t AND stocktake_id = :s AND late"),
                             {"t": bound_tenant_id(), "s": stocktake_id})).all()
    ids = {r.product_id for r in rows if r.round == now_in.get(r.product_id, 0)}
    if not ids:
        return []
    before, after = await service.counts(db, stocktake_id), await service.counts(db, stocktake_id, late=True)
    found = (await db.execute(select(Product.id, Product.name, Product.name_en, Product.unit, Product.shelf_number).where(
        Product.id.in_(ids)).order_by(Product.name, Product.id))).all()
    out = []
    for r in found:
        was, now = before.get(r.id), after[r.id]
        people = {u: q - (was.by_person.get(u, Decimal(0)) if was else 0) for u, q in now.by_person.items()}
        out.append({"product_id": r.id, "name": r.name, "name_en": r.name_en, "unit": r.unit, "shelf_number": r.shelf_number,
                    "approved": was.counted if was else None, "counted": now.counted, "last_at": now.last_at,
                    "by_person": {u: q for u, q in people.items() if q}})
    return out


async def tell(db: AsyncSession, stocktake_id: uuid.UUID, user) -> None:
    """Tells who approves that a phone's counts came too late, with the products and their numbers. One notice a
    phone: while it is unread, what comes next is only added to the record it opens."""
    s = await service.find(db, stocktake_id)
    if s.status != APPROVED:  # cancelled: nothing counted in it is used, and its phones are told so
        return
    link = f"/inventory/stocktakes/{s.id}"
    if await db.scalar(text("SELECT 1 FROM notifications WHERE tenant_id = :t AND type = :k AND link = :l AND NOT is_read "
                            "AND data_json->>'from' = :u LIMIT 1"),
                       {"t": s.tenant_id, "k": TYPE, "l": link, "u": str(user.id)}):
        return
    found = [x for x in await lines(db, s.id) if user.id in x["by_person"]]
    if not found:
        return

    def said(lang: str) -> str:
        return ("، " if lang == "ar" else ", ").join(
            f"{isolated((lang == 'en' and x['name_en']) or x['name'])} {x['by_person'][user.id].normalize():f}" for x in found[:NAMED])

    more, who = len(found) - NAMED, isolated(user.full_name)
    await notify_people(
        db, APPROVE, tenant_id=s.tenant_id, type=TYPE, severity="warning", link=link, data={"from": str(user.id)},
        title=(f"عدّ وصل بعد اعتماد جرد رقم {s.number}", f"Counts arrived after stocktake no. {s.number} was approved"),
        body=(f"من {who}: {said('ar')}{f'، و{counted(more, 'صنف واحد', 'صنفين', 'أصناف', 'صنف')} كمان' if more > 0 else ''}. الرصيد ما اتغيّرش.",
              f"From {who}: {said('en')}{f' and {count(more, 'more product')}' if more > 0 else ''}. Stock didn't change."))
