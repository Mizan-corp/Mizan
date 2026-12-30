"""Services the shop has and its site doesn't show: added after the site was made, or never put there. The site's checklist
before «انشر» says how many, and one press puts them all on it (`everything`, today's editor uses it too)."""
import json

from fastapi import HTTPException
from sqlalchemy import select

from app.activities.general.modules.helpdesk.models import HelpdeskOffering
from app.framework.storefront_collections import LeftOut
from app.framework.storefront_runtime import SourceUnavailable
from app.platform.settings.models import StoreSetting

from .provider import SCHEMA_V1, SETTING_KEY, service_policy

LIMIT = 200  # what a site's list holds (service_policy)
NAMES_ONLY = {"ar": "الظاهر منها دلوقتي أساميها بس. لو ضغطت، كل خدماتك هتظهر بوصفها وأسعارها.",
              "en": "Only names show now. Press to show all your services with their descriptions and prices."}
FIRST = {"ar": "لو ضغطت، كل خدماتك هتظهر بأساميها ووصفها وأسعارها.", "en": "Press to show all your services with their names, descriptions and prices."}
MORE = {"ar": "خدماتك التانية ظاهرة. لو ضغطت، كلها هتظهر.", "en": "Your other services show. Press to show them all."}


def chosen(raw) -> dict:
    """What the owner put on the site; a list nobody can read is no list, and he is asked again."""
    try:
        return service_policy(raw)
    except SourceUnavailable:
        return service_policy(None)


def everything(raw, ids, agreed_to: str | None) -> str | None:
    """The site's list with every one of these services. What they show stays as the owner chose it; one who was never asked
    says so with `agreed_to`, and they show with descriptions and prices. None: he has to be asked."""
    now = chosen(raw)
    agreed = now["schema"] == SCHEMA_V1
    if not agreed and agreed_to != SCHEMA_V1:
        return None
    return json.dumps({"schema": SCHEMA_V1, "offerings": sorted(str(i) for i in ids),
                       "show_description": now["show_description"] if agreed else True,
                       "show_starting_price": now["show_starting_price"] if agreed else True}, sort_keys=True)


def left_out(db) -> LeftOut:
    async def read(context, lock=False):
        kept = select(StoreSetting).where(StoreSetting.tenant_id == context.tenant_id,
                                          StoreSetting.key.in_((SETTING_KEY, "mod_settings_helpdesk")))
        rows = {r.key: r for r in (await db.execute(kept.with_for_update() if lock else kept)).scalars()}
        settings = rows.get("mod_settings_helpdesk")
        try:
            on = (json.loads(settings.value) if settings else {}).get("service_catalog") is True
        except (AttributeError, TypeError, ValueError):
            on = False
        ids = set((await db.execute(select(HelpdeskOffering.id).where(
            HelpdeskOffering.tenant_id == context.tenant_id, HelpdeskOffering.is_active.is_(True)).limit(LIMIT + 1))).scalars()) if on else set()
        return rows.get(SETTING_KEY), ids

    async def look(context):
        row, ids = await read(context)
        now = chosen(row.value if row else None)
        shown = ids & set(now["offerings"])
        left = len(ids) - len(shown)
        if not left or len(ids) > LIMIT:
            return None
        agreed = now["schema"] == SCHEMA_V1
        return {"line": {"ar": f"خدمات مش ظاهرة في الموقع: {left}", "en": f"Services not shown on the site: {left}"},
                "detail": FIRST if not shown else MORE if agreed else NAMES_ONLY, "agree": None if agreed else SCHEMA_V1}

    async def show(context, agreed_to):
        row, ids = await read(context, lock=True)
        if not ids or len(ids) > LIMIT:
            raise HTTPException(409, "الخدمات اتغيّرت. راجع القايمة تاني.")
        value = everything(row.value if row else None, ids, agreed_to)
        if value is None:
            raise HTTPException(409, "صيغة الموافقة اتغيّرت. راجع القايمة تاني.")
        if row is None:
            db.add(StoreSetting(tenant_id=context.tenant_id, key=SETTING_KEY, value=value))
        else:
            row.value = value
        return len(ids)

    return LeftOut("helpdesk:manage", look, show)
