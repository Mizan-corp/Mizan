"""The services a website can lead to (framework/site_records.py): those the shop chose to show on it."""
from sqlalchemy import select

from app.activities.general.modules.helpdesk.models import HelpdeskOffering
from app.activities.general.modules.helpdesk.storefront.provider import SETTING_KEY, price_text, service_policy
from app.framework.site_records import RecordSource, SiteRecord, uuids
from app.framework.storefront_runtime import SourceUnavailable
from app.platform.settings.models import StoreSetting


async def _policy(db) -> dict:
    raw = await db.scalar(select(StoreSetting.value).where(StoreSetting.key == SETTING_KEY))
    try:
        return service_policy(raw)
    except SourceUnavailable:
        return service_policy(None)


def _record(row: HelpdeskOffering, policy: dict) -> SiteRecord:
    price = None
    if policy["show_starting_price"] and row.starting_amount > 0:
        price = (f"من {price_text(row.starting_amount, row.currency, 'ar')}", f"From {price_text(row.starting_amount, row.currency, 'en')}")
    return SiteRecord(id=str(row.id), name=(row.name, row.name_en or ""), price=price,
                      on_site=row.is_active and row.id in policy["offerings"])


async def search(db, q: str, limit: int) -> list[SiteRecord]:
    policy = await _policy(db)
    if not policy["offerings"]:
        return []
    query = select(HelpdeskOffering).where(HelpdeskOffering.id.in_(policy["offerings"]), HelpdeskOffering.is_active.is_(True))
    for word in q.split():
        query = query.where(HelpdeskOffering.name.icontains(word, autoescape=True) | HelpdeskOffering.name_en.icontains(word, autoescape=True))
    return [_record(r, policy) for r in (await db.execute(query.order_by(HelpdeskOffering.name).limit(limit))).scalars()]


async def read(db, ids: list[str]) -> dict[str, SiteRecord]:
    policy = await _policy(db)
    rows = (await db.execute(select(HelpdeskOffering).where(HelpdeskOffering.id.in_(uuids(ids))))).scalars()
    return {str(r.id): _record(r, policy) for r in rows}


RECORDS = (RecordSource(id="helpdesk.services", kind="service", many=("خدمات", "Services"), search=search, read=read),)
