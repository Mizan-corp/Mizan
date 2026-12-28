"""The fashion retail activity (ERP-GAPS §3.3): what the package declares; website orders in a
clothing shop's words on the standard ids; a site kit that promises no sizes or colours; and what a
new workspace of it gets at sign-up. The workspace test runs on a real, migrated Postgres
(DATABASE_URL)."""
import asyncio
import json
import os
import uuid
from types import SimpleNamespace as P

import pytest
from sqlalchemy import delete, text

from app.models.registry import load_all_models
from app.platform.tenancy.context import install_tenancy_events

load_all_models()
install_tenancy_events()  # as the app does at start: new rows take the bound workspace

PRODUCT_FIELDS = ["gender", "fabric", "care", "model_info"]


def test_the_package_declares_its_variants_fields_stages_and_settings():
    from app.activities.general.modules.storefront.service import order_code_format
    from app.catalog.sectors import OFFERED, SECTOR_PRIMARY_ROUTES, SECTORS
    from app.framework import fields as F
    from app.framework import variants
    from app.framework.composition import base_modules
    from app.platform.permissions.positions import declared_positions
    from app.platform.permissions.roles import ROLE_LABELS

    assert "fashion" in SECTORS and SECTOR_PRIMARY_ROUTES["fashion"] == "/pos"
    # Not finished by the sign-up rule (PLAN E1-08): no sizes and colours (G9, M2-17) and no
    # returns or exchanges (G15, M2-16) yet. Admins and tests still create it.
    assert "fashion" not in OFFERED
    assert {"pos", "inventory", "sales", "purchases", "website", "site"} <= set(base_modules("fashion"))
    assert variants.variants_for("fashion") == {"inventory": "fashion", "site": "fashion"}
    terms = variants.terms_for("fashion")
    assert (terms["item"], terms["items"], terms["collection"]) == ("قطعة", "قطع", "تشكيلة")
    assert order_code_format("fashion") == "ORD-{seq5}"

    product = {f["key"]: f for f in F.variant_fields("product", "fashion")}
    assert list(product) == PRODUCT_FIELDS
    assert all(f["public"] for f in product.values())  # the site may show them (none is sensitive)
    assert F.option_values(product["gender"]) == ["men", "women", "kids", "unisex"]
    assert (product["care"]["type"], product["model_info"]["type"]) == ("long_text", "text")
    positions = declared_positions()["fashion"]
    assert all(set(p["suggested_roles"]) <= set(ROLE_LABELS) for p in positions)
    # A clothing shop's storekeeper has no scales.
    menus = [variants.activity("fashion")["menu"], *[b["menu"] for b in variants.activity("fashion")["roles"].values()]]
    assert not any("الموازين" in (i.get("label") or "") for m in menus for g in m for i in g["items"])


def test_website_orders_read_as_a_clothing_shop_says_them_on_the_standard_ids():
    from app.activities.general.modules.storefront.service import ORDER_STATUSES
    from app.framework import stages as S

    stages = S.declared("website_order", "fashion")
    standard = {s["id"]: s for s in S.declared("website_order", None)}
    # E1-05: the stage ids are the orders' statuses, "pending" first, so orders move unchanged.
    assert tuple(s["id"] for s in stages) == ORDER_STATUSES
    assert S.check_set(stages) == []
    names = {s["id"]: (s["name"], s["name_en"]) for s in stages}
    assert names["preparing"] == ("بيتجهّز", "Being prepared")
    assert names["out_for_delivery"] == ("اتشحن", "Shipped")
    assert names["completed"] == ("اتسلّم", "Delivered")
    by_id = {s["id"]: s for s in stages}
    assert by_id["confirmed"]["notify"] and by_id["out_for_delivery"]["notify"]
    assert not by_id["preparing"]["required"]  # the owner can hide it
    # Kinds, steps and required stay the standard set's: only the words and one message change.
    for sid, s in by_id.items():
        assert (s["kind"], s["public"], s["required"]) == (standard[sid]["kind"], standard[sid]["public"],
                                                           standard[sid]["required"]), sid
    assert not by_id["completed"]["notify"]  # the customer is holding the parcel


def test_other_activities_keep_the_standard_order_stages():
    from app.framework import stages as S

    assert [s["name"] for s in S.declared("website_order", "retail")][3] == "في الطريق"


def test_the_site_kit_sells_products_and_promises_no_sizes_or_colours():
    from app.platform.site.simple.site_kit import site_kit

    kit = site_kit("fashion")
    assert kit["activity"] == "fashion"
    assert kit["sells"] == {"products": True, "services": False, "track": False, "accounts": False}
    words = json.dumps(kit, ensure_ascii=False)
    for promise in ("مقاس", "مقاسات", "size", "Size", "اختار لونك", "choose your colour", "دليل المقاسات"):
        assert promise not in words, promise


def test_the_demo_pieces_say_who_they_are_for_and_how_to_care_for_them():
    from app.activities.fashion import seed

    products = [P(name=n + suffix, unit=None, extra=None)
                for (_, items), suffix in zip(seed.CATALOG, ["", " — جودة أولى", "", " (عرض خاص)"])
                for n, _ in items]

    class Db:
        async def flush(self):
            pass

    asyncio.run(seed.seed(Db(), P(products=products)))
    by_name = {p.name: p for p in products}
    dress = by_name["فستان كتان صيفي — جودة أولى"]
    assert (dress.extra["gender"], dress.extra["fabric"]) == ("women", "كتان")
    assert dress.extra["care"] and "لابسة S" in dress.extra["model_info"]
    assert by_name["كاب قطن (عرض خاص)"].extra["gender"] == "unisex"
    assert "model_info" not in by_name["تيشيرت قطن أطفال"].extra
    assert {p.unit for p in products} == {"قطعة"}


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
async def test_a_new_fashion_workspace_gets_the_package():
    from app.activities.general.modules.storefront.service import next_order_code
    from app.db.base import AsyncSessionLocal, engine
    from app.framework import fields as F
    from app.framework import stages as S
    from app.framework.activation import get_active_modules
    from app.platform.tenancy.context import bind_tenant, current_tenant_id
    from app.platform.tenancy.models import Tenant
    from app.platform.tenancy.service import create_workspace

    await engine.dispose()
    current_tenant_id.set(None)
    created = []
    try:
        async with AsyncSessionLocal() as db:
            tenant, _ = await create_workspace(
                db, name=f"Jeanzy-like {uuid.uuid4().hex[:6]}", sector="fashion", scale="small",
                admin_username=f"fash_{uuid.uuid4().hex[:8]}", admin_full_name="Owner", admin_password_hash="x", demo_data=True)
            await db.commit()
            created.append(tenant.id)
        async with AsyncSessionLocal() as db:
            await bind_tenant(db, tenant.id)
            t = {"t": tenant.id}
            assert {"pos", "inventory", "website", "site"} <= set(await get_active_modules(db))
            assert [f["key"] for f in await F.fields_for(db, "product", "fashion")][-4:] == PRODUCT_FIELDS
            assert [s["name"] for s in await S.stages_for(db, "website_order")] == [
                "جديد", "مؤكد", "بيتجهّز", "اتشحن", "اتسلّم", "ملغي"]
            women = await db.scalar(text("SELECT count(*) FROM products WHERE tenant_id = :t AND extra ->> 'gender' = 'women'"), t)
            assert women and women > 0
            assert await db.scalar(text("SELECT count(*) FROM products WHERE tenant_id = :t AND unit <> 'قطعة'"), t) == 0
            assert (await next_order_code(db, tenant.id)) == "ORD-00001"
    finally:
        current_tenant_id.set(None)
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await db.execute(delete(Tenant).where(Tenant.id.in_(created)))
            await db.commit()
        await engine.dispose()
