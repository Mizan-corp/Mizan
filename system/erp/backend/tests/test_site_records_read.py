"""The records a website can lead to (framework/site_records.py): what the shop shows of its services and products,
read as a visitor sees them now, and nothing of a module that is off."""
import json
import os
import uuid

import pytest
from sqlalchemy import delete, text

import main  # noqa: F401  (every model)

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")


@pytest.fixture()
async def shop():
    """(session, what is in it): one service and one product on the website, and one of each that isn't."""
    from app.activities.general.modules.helpdesk.models import HelpdeskOffering
    from app.activities.general.modules.helpdesk.storefront import provider as services
    from app.activities.general.modules.inventory.models.product import Product
    from app.activities.general.modules.inventory.storefront import cards
    from app.activities.general.modules.inventory.storefront import provider as catalogue
    from app.db.base import AsyncSessionLocal, engine
    from app.platform.settings.models import StoreSetting
    from app.platform.tenancy.context import bind_tenant, current_tenant_id
    from app.platform.tenancy.models import Tenant

    t = uuid.uuid4()
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        s.add(Tenant(id=t, name="Records", slug=f"rec-{t.hex[:8]}", status="active", active_modules=["core", "website", "inventory", "helpdesk"]))
        await s.flush()
        await bind_tenant(s, t)
        on, off = (Product(id=uuid.uuid4(), tenant_id=t, name=n, retail_price=8640, is_active=True) for n in ("هارد SSD خارجي", "رامة DDR4"))
        cleaning, board = (HelpdeskOffering(id=uuid.uuid4(), tenant_id=t, name=ar, name_en=en, starting_amount=350, currency="EGP")
                           for ar, en in (("تنظيف داخلي", "Inside cleaning"), ("صيانة بوردة", "Motherboard repair")))
        s.add_all([on, off, cleaning, board])
        for key, value in ((catalogue.SETTING_KEY, {"schema": catalogue.SCHEMA, "products": [str(on.id)], "categories": []}),
                           (cards.SETTING_KEY, {"schema": cards.SCHEMA_V5, "products": [str(on.id)], "show_price": True, "show_image": True,
                                               "show_description": False, "currency": "EGP"}),
                           (services.SETTING_KEY, {"schema": services.SCHEMA_V1, "offerings": [str(cleaning.id)], "show_description": False,
                                                   "show_starting_price": True})):
            s.add(StoreSetting(tenant_id=t, key=key, value=json.dumps(value)))
        await s.commit()
        s.expunge_all()  # read back from the database, as a visitor's page does
        await bind_tenant(s, t)
        yield s, {"on": str(on.id), "off": str(off.id), "cleaning": str(cleaning.id), "board": str(board.id)}
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        await s.execute(delete(Tenant).where(Tenant.id == t))
        await s.commit()
    await engine.dispose()


async def test_a_shop_chooses_from_what_its_website_shows(shop):
    from app.framework import site_records

    s, ids = shop
    services, products = site_records.sources(["core", "inventory", "helpdesk"])
    assert (services.id, services.kind, products.id, products.kind) == ("helpdesk.services", "service", "inventory.products", "product")
    assert [r.id for r in await services.search(s, "", 10)] == [ids["cleaning"]]
    assert [r.id for r in await products.search(s, "SSD", 10)] == [ids["on"]]
    assert await services.search(s, "بوردة", 10) == [] and await products.search(s, "رامة", 10) == []
    # A module that is off offers nothing, and what the shop calls its records is still known.
    assert [x.id for x in site_records.sources(["core", "inventory"])] == ["inventory.products"]
    assert site_records.kind_of("helpdesk.services") == "service"


async def test_a_record_is_read_as_it_is_today_on_the_website_or_not(shop):
    from app.framework import site_records

    s, ids = shop
    services, products = site_records.sources(["inventory", "helpdesk"])
    service = (await services.read(s, [ids["cleaning"]]))[ids["cleaning"]]
    assert service == site_records.SiteRecord(id=ids["cleaning"], name=("تنظيف داخلي", "Inside cleaning"), price=("من 350 ج.م", "From 350 EGP"))
    product = (await products.read(s, [ids["on"]]))[ids["on"]]
    assert product.price == ("8,640 ج.م", "8,640 EGP") and product.on_site and product.path.startswith("/product/")
    for source, hidden in ((services, ids["board"]), (products, ids["off"])):
        found = await source.read(s, [hidden, str(uuid.uuid4()), "كلام", ""])
        assert list(found) == [hidden] and found[hidden].on_site is False


async def test_a_controlled_medicine_is_nowhere_a_page_can_lead_to(shop):
    from sqlalchemy import update

    from app.activities.general.modules.inventory.models.product import Product
    from app.framework import site_records

    s, ids = shop
    await s.execute(update(Product).where(Product.id == uuid.UUID(ids["on"])).values(extra={"is_controlled": True}))
    [products] = site_records.sources(["inventory"])
    assert await products.search(s, "SSD", 10) == []
    assert (await products.read(s, [ids["on"]]))[ids["on"]].on_site is False
