"""«جهّز محلك»: the few things a new shop does first, each ticked by what the shop has really done.

A module whose shops start differently says so in its `first_steps.py`:

    async def steps(db): return [("menu", True), ("order", False)]
    FIRST_STEPS = FirstSteps(steps, instead_of=("product", "sale"))

and gives each step's words and screen in its index.ts (`firstSteps`). An activity may call its list by its own name, in activity.json:
"first_steps": {"title": "جهّز مطعمك", "title_en": "Set up your restaurant"}.

Sample records never tick a step. The list is for whoever manages the settings, and goes
away when everything is done, when they hide it, or once the shop is two weeks old and selling, or has been selling for a
month (one that brought its sales from another program is new here only)."""
import importlib
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import activities
from app.core.config import settings
from app.platform.settings.models import StoreSetting
from app.platform.tenancy.models import Tenant

HIDDEN_KEY = "first_steps_hidden"
SETTLED_AFTER = timedelta(days=14)
SELLING_FOR = timedelta(days=30)


@dataclass(frozen=True)
class FirstSteps:
    """What a module says in its first_steps.py: its steps and whether each is done, in order, and which of the steps
    below they stand in for."""
    steps: Callable[[AsyncSession], Awaitable[list[tuple[str, bool]]]]
    instead_of: tuple[str, ...] = ()


@lru_cache(maxsize=1)
def modules() -> dict[str, FirstSteps]:
    from app.framework.loader import code_in, module_dirs

    return {m: importlib.import_module(dotted).FIRST_STEPS for m, folder in sorted(module_dirs().items()) if (dotted := code_in(folder, "first_steps"))}


async def status(db: AsyncSession, tenant: Tenant) -> dict:
    """{"show", "title" (the activity's own, or null), "steps": [{"id", "done"}], "products", "shift_open"}: product, printer,
    sale, repair, website, leaving out a step this workspace can't do. A module's own come first, as "<module>.<step>"."""
    from app.framework.activation import get_active_modules
    from app.framework.composition import installable

    row = (await db.execute(text("""
        SELECT (SELECT count(*) FROM products WHERE tenant_id = :t AND NOT is_demo AND is_active) AS products,
               EXISTS (SELECT 1 FROM pos_hardware_profiles WHERE tenant_id = :t AND updated_at > created_at) AS printer,
               EXISTS (SELECT 1 FROM sales WHERE tenant_id = :t AND NOT is_demo AND status::text NOT IN ('draft', 'quotation')) AS sale,
               EXISTS (SELECT 1 FROM sales WHERE tenant_id = :t AND NOT is_demo AND status::text NOT IN ('draft', 'quotation')
                          AND created_at < :long_ago) AS sold_long,
               EXISTS (SELECT 1 FROM repair_tickets k WHERE k.tenant_id = :t AND NOT EXISTS (
                   SELECT 1 FROM sample_records m WHERE m.tenant_id = :t AND m.table_name = 'repair_tickets'
                      AND m.record_id = k.id::text)) AS repair,
               EXISTS (SELECT 1 FROM shifts WHERE tenant_id = :t AND status::text = 'open') AS shift_open,
               EXISTS (SELECT 1 FROM site_activation WHERE tenant_id = :t AND enabled) AS website
    """), {"t": tenant.id, "long_ago": datetime.now(UTC) - SELLING_FOR})).one()
    active = await get_active_modules(db)
    steps = []
    if "inventory" in active:
        steps.append({"id": "product", "done": row.products > 0})
    if "pos" in active:
        steps += [{"id": "printer", "done": row.printer}, {"id": "sale", "done": row.sale}]
    if "repairs" in active:
        steps.append({"id": "repair", "done": row.repair})
    # An installed copy without a public address has no site to publish.
    if settings.MIZAN_MODE == "cloud" and ("website" in active or installable("website", tenant.sector)[0]):
        steps.append({"id": "website", "done": row.website})
    for module, own in modules().items():
        if module in active:
            steps = [{"id": f"{module}.{name}", "done": done} for name, done in await own.steps(db)] + [s for s in steps if s["id"] not in own.instead_of]
    hidden = await db.scalar(select(StoreSetting.id).where(StoreSetting.tenant_id == tenant.id, StoreSetting.key == HIDDEN_KEY))
    settled = row.sold_long or (row.sale and tenant.created_at is not None and datetime.now(UTC) - tenant.created_at > SETTLED_AFTER)
    return {"show": bool(steps) and not hidden and not settled and not all(s["done"] for s in steps),
            "title": activities().get(tenant.sector, {}).get("first_steps"), "steps": steps, "products": row.products, "shift_open": row.shift_open}


async def hide(db: AsyncSession) -> None:
    from app.platform.settings.branding import upsert_setting

    await upsert_setting(db, HIDDEN_KEY, "1")
