"""The products a website can lead to (framework/site_records.py): those its catalogue shows, as a visitor sees them."""
from sqlalchemy import select

from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.inventory.storefront import catalog
from app.framework.activation import get_active_modules
from app.framework.site_records import RecordSource, SiteRecord, uuids
from app.framework.storefront_runtime import SourceContext, SourceUnavailable
from app.framework.storefront_values import money_display
from app.platform.tenancy.context import current_tenant_id


async def _context(db, language: str = "ar") -> SourceContext:
    return SourceContext(current_tenant_id.get(), language, frozenset(await get_active_modules(db)), audience="public")


async def _shown(db, ids=None) -> tuple:
    """(what the shop chose to show of a product, its products on the website). None and none without either."""
    context = await _context(db)
    try:
        c = await catalog.consent(db, context)
    except SourceUnavailable:
        return None, []
    return c, await catalog._rows(db, context, c, ids) if c is not None else []


async def _records(db, c, rows) -> list[SiteRecord]:
    if not rows:
        return []
    arabic, english = [await catalog._cards(db, await _context(db, language), c, rows) for language in ("ar", "en")]
    out = []
    for r, ar, en in zip(rows, arabic, english, strict=True):
        price = (money_display(ar["price"], "ar"), money_display(en["price"], "en")) if ar["price"] and not ar["ask_price"] else None
        out.append(SiteRecord(id=str(r.id), name=(r.name, r.name_en or ""), price=price, photo=(ar["image"] or {}).get("src"),
                              path=f"/product/{ar['slug']}" if ar["slug"] else None))
    return out


async def search(db, q: str, limit: int) -> list[SiteRecord]:
    c, rows = await _shown(db)
    found = sorted((r for r in rows if not q or catalog._matches(r, q)), key=lambda r: r.name)[:limit]
    return await _records(db, c, found)


async def read(db, ids: list[str]) -> dict[str, SiteRecord]:
    wanted = set(uuids(ids))
    c, rows = await _shown(db, wanted)
    out = {r.id: r for r in await _records(db, c, rows)}
    for pid, name, name_en in (await db.execute(select(Product.id, Product.name, Product.name_en).where(Product.id.in_(wanted)))).all():
        out.setdefault(str(pid), SiteRecord(id=str(pid), name=(name, name_en or ""), on_site=False))
    return out


RECORDS = (RecordSource(id="inventory.products", kind="product", many=("منتجات", "Products"), search=search, read=read),)
