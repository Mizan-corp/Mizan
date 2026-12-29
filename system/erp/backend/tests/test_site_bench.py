"""M1-05: bench workspaces, `python manage.py site seed-bench <name>` (docs/blocks/PLAN.md, "Bench
workspaces"; app/platform/site/bench).

The bench files pass the schemas the ERP's own screens use and make no claim a real shop would
have to back. On a real, migrated Postgres (DATABASE_URL), seeding bench-electronics creates its
workspace the admin panel's way: its admin signs in, and it holds the categories, products, specs,
opening stock and services the ERP shows. A second run puts back what the file says and adds
nothing; a workspace the command did not make is refused untouched.
"""
import copy
import os
import re
import uuid
from decimal import Decimal
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select, text

from app.platform.site import bench

needs_db = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")

# Facts only the shop could vouch for: warranties, origin, rankings, customers, delivery, times.
CLAIMS = re.compile(r"ضمان|warrant|guarant|أصلي|original|أفضل|\bbest\b|عملاء|customer|توصيل|deliver"
                    r"|سنة|سنين|سنوات|\byears?\b|\d+\s*(?:يوم|أيام|ساعة|ساعات|days?|hours?)", re.I)


def _texts(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _texts(v)
    elif isinstance(value, list):
        for v in value:
            yield from _texts(v)


def _products(b):
    return [p for c in b["categories"] for p in c["products"]]


def test_every_bench_file_passes_the_erp_schemas():
    for name in bench.BENCHES:
        assert bench.check(bench.load(name)) == []


def test_bench_electronics_is_shaped_like_an_electronics_shop():
    b = bench.load("bench-electronics")
    assert [c["name_en"] for c in b["categories"]] == [
        "Laptops", "Components", "Storage", "Monitors", "Accessories", "Networking"]
    products = _products(b)
    assert len(products) == 30 and all(c["products"] for c in b["categories"])
    assert all(p["specs"] and p["name_en"] and p["description_en"] for p in products)
    assert [p["slug"] for p in products if p["stock"] == 0] == ["lenovo-ideapad-3-15"]
    assert sum(1 for p in products if p.get("compare_at")) == 2
    assert len(b["services"]) == 14 and all(s["name_en"] and s["description_en"] for s in b["services"])
    # retail with the Help Desk and website modules until the electronics activity (#522) lands.
    assert (b["workspace"]["activity"], b["workspace"]["modules"]) == ("retail", ["helpdesk", "website"])


def test_the_copy_makes_no_claim_a_shop_would_have_to_back():
    for name in bench.BENCHES:
        assert [t for t in _texts(bench.load(name)) if CLAIMS.search(t)] == []


def test_check_names_each_problem():
    b = copy.deepcopy(bench.load("bench-electronics"))
    laptops = b["categories"][0]["products"]
    laptops[0]["brand"] = "Nobody"
    laptops[1]["slug"] = "Not A Slug"
    laptops[2]["compare_at"] = laptops[2]["price"]
    laptops[3]["specs"]["weight"] = "1.4 kg"
    laptops[4]["slug"] = laptops[0]["slug"]
    b["services"][0]["from"] = -1
    b["specs"][0]["key"] = "CPU"
    problems = "\n".join(bench.check(b))
    for expected in ("dell-latitude-5420: unknown brand «Nobody»", "slug «Not A Slug» isn't a clean address",
                     "lenovo-thinkpad-t14-gen-2: the previous price isn't above the price",
                     "lenovo-ideapad-3-15: unknown spec «weight»", "product slug «dell-latitude-5420» is listed twice",
                     "service فحص وتشخيص لابتوب:", "spec key «CPU» isn't lowercase"):
        assert expected in problems


async def test_an_unknown_bench_and_production_are_refused():
    with pytest.raises(bench.BenchError, match="Benches: bench-electronics"):
        bench.load("bench-nope")
    with patch("app.core.config.settings.APP_ENV", "production"):
        with pytest.raises(bench.BenchError, match="not production"):
            await bench.seed(None, "bench-electronics")


async def _state(db, tid) -> dict:
    """What the ERP shows for the workspace, read as the workspace."""
    from app.activities.general.modules.helpdesk.models import HelpdeskOffering
    from app.activities.general.modules.inventory.models.product import (
        AttributeDef, Brand, Category, Product, ProductAttribute,
    )
    from app.activities.general.modules.inventory.models.stock import StockMovement
    from app.activities.general.modules.inventory.models.stock_balance import StockBalance
    from app.framework.loader import registry
    from app.platform.tenancy.context import bind_tenant

    await bind_tenant(db, tid)

    async def count(model):
        return await db.scalar(select(func.count()).select_from(model).where(model.tenant_id == tid))

    def product(slug):
        return select(Product).where(Product.tenant_id == tid, Product.slug == slug)

    dell = await db.scalar(product("dell-latitude-5420"))
    sold_out = await db.scalar(product("lenovo-ideapad-3-15"))
    stock = {p.slug: await db.scalar(select(StockBalance.qty).where(StockBalance.product_id == p.id))
             for p in (dell, sold_out)}
    specs = (await db.execute(
        select(AttributeDef.key, ProductAttribute.value, ProductAttribute.value_en)
        .join(ProductAttribute, ProductAttribute.attribute_id == AttributeDef.id)
        .where(ProductAttribute.product_id == dell.id).order_by(AttributeDef.position))).all()
    return {
        "counts": [await count(m) for m in (Category, Product, ProductAttribute, AttributeDef, Brand,
                                            HelpdeskOffering, StockMovement)],
        "dell": (dell.retail_price, dell.avg_cost, dell.stock_status, stock["dell-latitude-5420"]),
        "sold_out": (sold_out.stock_status, stock["lenovo-ideapad-3-15"]),
        "dell_specs": [tuple(r) for r in specs],
        "catalog": (await registry.get_settings(db, "helpdesk"))["values"]["service_catalog"],
    }


@needs_db
async def test_seeding_makes_the_bench_and_a_second_run_only_puts_it_back():
    import main  # noqa: F401  (hooks and events, as the command loads them)
    from app.activities.general.modules.inventory.models.product import Product
    from app.db.base import AsyncSessionLocal, engine
    from app.platform.auth.services import auth as auth_service
    from app.platform.tenancy.context import bind_tenant, current_tenant_id
    from app.platform.tenancy.models import Tenant

    await engine.dispose()
    slug = f"bench-test-{uuid.uuid4().hex[:8]}"
    try:
        current_tenant_id.set(None)
        async with AsyncSessionLocal() as db:
            done = await bench.seed(db, "bench-electronics", slug=slug)
        assert (done["created"], done["workspace"], done["username"], done["products"]) == (True, slug, slug, 30)
        first = done["generated"]
        assert first and not done["password_set"]

        current_tenant_id.set(None)
        async with AsyncSessionLocal() as db:
            user = await auth_service.authenticate(db, slug, first, tenant_slug=slug)
            tenant = await db.get(Tenant, user.tenant_id)
            assert (tenant.name, tenant.sector, tenant.plan, tenant.status, user.role) == (
                "متجر إلكترونيات تجريبي", "retail", "enterprise", "active", "admin")
            assert tenant.owner_account_id and {"inventory", "helpdesk", "website", "site"} <= set(tenant.active_modules)
            before = await _state(db, tenant.id)
        assert before["counts"] == [6, 30, 95, 21, 19, 14, 29]
        assert before["dell"] == (Decimal("18500.00"), Decimal("15800.0000"), "tracked", Decimal("6.000"))
        assert before["sold_out"] == ("tracked", Decimal("0.000"))
        assert before["dell_specs"] == [("cpu", "Intel Core i5-1145G7", None), ("ram", "8 جيجا DDR4", "8 GB DDR4"),
                                        ("storage", "256 جيجا SSD", "256 GB SSD"), ("screen", "14 بوصة FHD", "14 in FHD")]
        assert before["catalog"] is True
        # Its business profile is written and shown: the bench site's footer and WhatsApp links read it (E1-07).
        from app.platform.settings import business_profile
        async with AsyncSessionLocal() as db:
            await bind_tenant(db, tenant.id)
            rows = await db.scalar(text("SELECT " + business_profile.ROWS_SQL.format(tenant="CAST(:t AS uuid)")), {"t": tenant.id})
        shown = business_profile.published(rows, "eg")
        assert (shown["name"]["en"], shown["phones"], shown["whatsapp"]["digits"]) == ("Example electronics shop", ["062 300 0000"], "201000000000")
        assert set(shown) == {"name", "phones", "whatsapp", "email", "address", "map", "facebook", "instagram", "review", "register", "tax_number"}

        async with AsyncSessionLocal() as db:
            await bind_tenant(db, tenant.id)
            dell = await db.scalar(select(Product).where(Product.tenant_id == tenant.id, Product.slug == "dell-latitude-5420"))
            dell.retail_price, dell.name = Decimal("1"), "renamed"
            await db.commit()

        current_tenant_id.set(None)
        async with AsyncSessionLocal() as db:
            again = await bench.seed(db, "bench-electronics", slug=slug)
        assert (again["created"], again["generated"], again["password_set"]) == (False, None, False)
        current_tenant_id.set(None)
        async with AsyncSessionLocal() as db:
            await auth_service.authenticate(db, slug, first, tenant_slug=slug)
            assert await _state(db, tenant.id) == before

        current_tenant_id.set(None)
        async with AsyncSessionLocal() as db:
            reset = await bench.seed(db, "bench-electronics", slug=slug, password="another-bench-password")
        assert (reset["generated"], reset["password_set"]) == (None, True)
        current_tenant_id.set(None)
        async with AsyncSessionLocal() as db:
            await auth_service.authenticate(db, slug, "another-bench-password", tenant_slug=slug)
            with pytest.raises(HTTPException):
                await auth_service.authenticate(db, slug, first, tenant_slug=slug)
    finally:
        current_tenant_id.set(None)
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await db.execute(text("DELETE FROM tenants WHERE slug = :s"), {"s": slug})
            await db.execute(text("DELETE FROM owner_accounts WHERE login = :s"), {"s": slug})
            await db.commit()
        await engine.dispose()


@needs_db
async def test_a_workspace_the_command_did_not_make_is_left_alone():
    from app.activities.general.modules.inventory.models.product import Product
    from app.db.base import AsyncSessionLocal, engine
    from app.platform.tenancy.context import current_tenant_id
    from app.platform.tenancy.models import Tenant

    await engine.dispose()
    current_tenant_id.set(None)
    tid, slug = uuid.uuid4(), f"bench-test-{uuid.uuid4().hex[:8]}"
    try:
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            db.add(Tenant(id=tid, name="A real shop", slug=slug, status="active"))
            await db.commit()
        async with AsyncSessionLocal() as db:
            with pytest.raises(bench.BenchError, match="isn't bench bench-electronics; nothing was changed"):
                await bench.seed(db, "bench-electronics", slug=slug)
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            assert await db.scalar(select(func.count()).select_from(Product).where(Product.tenant_id == tid)) == 0
    finally:
        current_tenant_id.set(None)
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await db.execute(text("DELETE FROM tenants WHERE id = :t"), {"t": tid})
            await db.commit()
        await engine.dispose()
