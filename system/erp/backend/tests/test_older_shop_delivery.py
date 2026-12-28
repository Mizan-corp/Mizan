"""The older shop page (storefront module) names no price and makes no promise the shop never set.

It used to fill in a 30 delivery fee, a 50 minimum order and free delivery above 500 the first time
its page opened. An empty fee now means "agreed with the customer", in the page's settings, in what
the order charges and in what it records; values a shop saved stay as they are (v191).
"""
import os
import uuid
from decimal import Decimal as D

import pytest
from fastapi import HTTPException
from sqlalchemy import select, text

from app.activities.general.modules.inventory.models import Product
from app.activities.general.modules.storefront import router as shop
from app.activities.general.modules.storefront.models import StorefrontConfig, StorefrontOrder
from app.db.base import AsyncSessionLocal, engine
from app.db.migrations import MIGRATIONS, split_statements
from app.models.registry import load_all_models
from app.platform.tenancy.context import bind_tenant, current_tenant_id, install_tenancy_events
from app.platform.tenancy.models import Tenant

load_all_models()

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

INVENTED = {"delivery_fee": D("30"), "free_delivery_above": D("500"), "min_order_amount": D("50")}


@pytest.fixture(autouse=True)
async def _dispose():
    install_tenancy_events()
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def _shop() -> tuple[str, uuid.UUID, uuid.UUID]:
    tid, pid = uuid.uuid4(), uuid.uuid4()
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        slug = f"old-{tid.hex[:8]}"
        s.add(Tenant(id=tid, name=slug, slug=slug, status="active", sector="retail",
                     active_modules=["inventory", "sales", "storefront"]))
        await s.commit()
        await bind_tenant(s, tid)
        s.add(Product(id=pid, tenant_id=tid, name="كابل", retail_price=D("20"), is_active=True))
        await s.commit()
    return slug, tid, pid


async def _config(slug: str) -> dict:
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        return (await shop.get_public_store_config(slug, s))["config"]


async def _buy(slug: str, pid, quantity: int, how: str = "delivery") -> tuple[dict, StorefrontOrder]:
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        answer = await shop.storefront_checkout(slug, shop.CheckoutIn(
            customer_name="منى", customer_phone="01000000000", delivery_type=how, delivery_address="شارع الجيش",
            items=[{"product_id": pid, "quantity": quantity}]), s)
        order = (await s.execute(select(StorefrontOrder).where(
            StorefrontOrder.order_number == answer["order_number"], StorefrontOrder.customer_name == "منى",
            StorefrontOrder.tenant_id == current_tenant_id.get()))).scalar_one()
    return answer, order


async def _save(tid, **values) -> None:
    """The shop's settings form, as its owner sends it."""
    current_tenant_id.set(tid)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, tid)
        await shop.update_storefront_admin_config(shop.UpdateConfigIn(store_title="متجري", **values), s, None)
    current_tenant_id.set(None)


async def test_a_shop_that_set_nothing_names_no_price_and_charges_none():
    slug, _tid, pid = await _shop()
    config = await _config(slug)
    assert (config["delivery_fee"], config["free_delivery_above"], config["min_order_amount"]) == (None, None, D("0"))
    assert config["announcement"] is None and config["tagline"] is None

    answer, order = await _buy(slug, pid, 1)  # 20: under the old invented minimum
    assert (answer["delivery_fee"], answer["total_amount"]) == (None, D("20.00"))
    assert (order.delivery_fee, order.total_amount, order.zone_name) == (D("0.00"), D("20.00"), None)
    answer, _ = await _buy(slug, pid, 30)  # 600: above the old invented threshold, still not called free
    assert (answer["delivery_fee"], answer["total_amount"]) == (None, D("600.00"))
    answer, _ = await _buy(slug, pid, 1, "pickup")
    assert answer["delivery_fee"] == D("0")


async def test_a_shop_keeps_the_values_it_saved():
    slug, tid, pid = await _shop()
    await _save(tid, **INVENTED)
    with pytest.raises(HTTPException) as refused:
        await _buy(slug, pid, 1)
    assert refused.value.status_code == 400
    answer, order = await _buy(slug, pid, 5)
    assert (answer["delivery_fee"], order.total_amount, order.zone_name) == (D("30.00"), D("130.00"), "كل المناطق")
    answer, order = await _buy(slug, pid, 30)  # free, because the shop said so
    assert (answer["delivery_fee"], order.total_amount, order.zone_name) == (D("0"), D("600.00"), "كل المناطق")

    await _save(tid)  # a client that leaves them out
    assert {k: v for k, v in (await _config(slug)).items() if k in INVENTED} == INVENTED
    await _save(tid, delivery_fee=D("0"), free_delivery_above=None, min_order_amount=D("0"))
    assert (await _buy(slug, pid, 1))[0]["delivery_fee"] == D("0")
    await _save(tid, delivery_fee=None)
    assert (await _buy(slug, pid, 1))[0]["delivery_fee"] is None


async def test_the_migration_empties_only_what_nobody_saved():
    shops = {name: (await _shop())[1] for name in ("untouched", "saved", "other")}
    banner = "🚚 توصيل مجاني للطلبات فوق 500 ج.م • دفع كاش عند الاستلام أو فوري وإنستاباي"
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:  # one transaction, past row-level security as the runner is
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        for name, tid in shops.items():
            s.add(StorefrontConfig(tenant_id=tid, store_title=name, announcement=banner,
                                   tagline="تسوق كافة المنتجات بأفضل جودة وخدمة التوصيل السريع",
                                   **{**INVENTED, **({"delivery_fee": D("45")} if name == "other" else {})}))
        await s.flush()
        await s.execute(text("UPDATE storefront_configs SET updated_at = now() WHERE tenant_id = :t"), {"t": shops["saved"]})
        for _again in range(2):
            for statement in split_statements(dict(MIGRATIONS)["v191_no_invented_delivery"]):
                if statement.strip():
                    await (await s.connection()).exec_driver_sql(statement)
        rows = {r.store_title: r for r in (await s.execute(select(StorefrontConfig).where(
            StorefrontConfig.tenant_id.in_(shops.values())).execution_options(populate_existing=True))).scalars()}
        await s.commit()
    empty = rows["untouched"]
    assert (empty.delivery_fee, empty.free_delivery_above, empty.min_order_amount) == (None, None, D("0"))
    assert empty.announcement is None and empty.tagline is None
    for name, fee in (("saved", D("30")), ("other", D("45"))):
        kept = rows[name]
        assert (kept.delivery_fee, kept.free_delivery_above, kept.min_order_amount) == (fee, D("500"), D("50"))
        assert kept.announcement == banner
