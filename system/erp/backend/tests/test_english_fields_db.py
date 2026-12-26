"""English fields on the records sites show (E1-06, ERP-GAPS G5), against the database.

- Categories and subcategories take an English name; an edit that doesn't send it keeps it, "" clears it.
- A product's description is rich text in Arabic and English: markup is sanitized on save, the
  limit counts what a visitor reads, "" clears the English one.
- The English shop shows the English names and description: the category page's heading, the
  listing's category filters, the tiles, the product page's breadcrumb and description, and the
  header bar; a record with no English shows its Arabic, marked as Arabic (ADR-021 D11).
- A service's description has an English one, read on English pages.
- A site order's lines and zone read in each page's and screen's language (sf5 trial): the English
  name the order kept, else the product's or zone's today for an order from before, else the name
  the order kept. The public confirmation picks; the ERP's orders list and the Studio's card get both.
"""
import sys
import uuid
from decimal import Decimal as D
from pathlib import Path
from unittest.mock import AsyncMock

from sqlalchemy import text

from app.activities.general.modules.helpdesk.models import HelpdeskOffering
from app.activities.general.modules.inventory.storefront import cards, catalog
from app.db.base import AsyncSessionLocal
from app.db.migrations import MIGRATIONS, split_statements
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests.test_product_image_website_card import pytestmark  # noqa: F401
from tests.test_shop_listing import _client, _q, _read, _shop, _sql, cleanup_db_connections  # noqa: F401

MIGRATION = "v158_english_fields"


async def test_categories_and_subcategories_take_an_english_name():
    env = await _shop()
    h = env["h"]
    async with _client() as c:
        cat = (await c.post("/categories", json={"name": "إكسسوارات", "name_en": "Accessories"}, headers=h)).json()
        assert cat["name_en"] == "Accessories"
        # An edit from a screen that doesn't know the English name keeps it.
        r = await c.put(f"/categories/{cat['id']}", json={"name": "إكسسوارات", "code": "09"}, headers=h)
        assert r.status_code == 200 and r.json()["name_en"] == "Accessories" and r.json()["code"] == "09"
        r = await c.put(f"/categories/{cat['id']}", json={"name": "إكسسوارات", "name_en": "  Add-ons "}, headers=h)
        assert r.json()["name_en"] == "Add-ons"
        listed = {x["id"]: x for x in (await c.get("/categories", headers=h)).json()}
        assert listed[cat["id"]]["name_en"] == "Add-ons" and listed[str(env["screens"])]["name_en"] is None
        r = await c.put(f"/categories/{cat['id']}", json={"name": "إكسسوارات", "name_en": ""}, headers=h)
        assert r.json()["name_en"] is None
        too_long = await c.post("/categories", json={"name": "طويل", "name_en": "x" * 129}, headers=h)
        assert too_long.status_code == 422

        sub = (await c.post("/subcategories", json={"category_id": cat["id"], "name": "ماوس", "name_en": "Mice"},
                            headers=h)).json()
        assert sub["name_en"] == "Mice"
        r = await c.put(f"/subcategories/{sub['id']}", json={"category_id": cat["id"], "name": "ماوس لاسلكي"}, headers=h)
        assert (r.json()["name"], r.json()["name_en"]) == ("ماوس لاسلكي", "Mice")
        listed = [x for x in (await c.get("/subcategories", headers=h)).json() if x["id"] == sub["id"]]
        assert listed[0]["name_en"] == "Mice"


async def test_a_products_description_is_rich_text_in_each_language():
    env = await _shop()
    h, pid = env["h"], env["hp"]
    async with _client() as c:
        r = await c.put(f"/products/{pid}", headers=h, json={
            "description": '<p onclick="x()">جهاز <strong>سريع</strong></p><script>alert(1)</script>',
            "description_en": "<div>Fast</div><div>Quiet <em>keys</em></div>"})
        assert r.status_code == 200, r.text
        got = (await c.get(f"/products/{pid}", headers=h)).json()
        assert got["description"] == "<p>جهاز <strong>سريع</strong></p>"
        assert got["description_en"] == "<p>Fast</p><p>Quiet <em>keys</em></p>"
        # Plain text (the import, older clients) is kept as typed.
        r = await c.put(f"/products/{pid}", headers=h, json={"description": "سطر\nسطر تاني"})
        assert (await c.get(f"/products/{pid}", headers=h)).json()["description"] == "سطر\nسطر تاني"
        # The limit is the text a visitor reads: 4,900 letters in bold pass, 5,001 plain ones don't.
        ok = await c.put(f"/products/{pid}", headers=h, json={"description_en": "<p><strong>" + "a" * 4900 + "</strong></p>"})
        assert ok.status_code == 200, ok.text
        over = await c.put(f"/products/{pid}", headers=h, json={"description_en": "a" * 5001})
        assert over.status_code == 422
        r = await c.put(f"/products/{pid}", headers=h, json={"description_en": ""})
        assert (await c.get(f"/products/{pid}", headers=h)).json()["description_en"] is None
        made = await c.post("/products", headers=h, json={
            "name": "كيبورد", "retail_price": "100", "description_en": "<p>Keyboard</p><iframe src=x></iframe>"})
        assert made.status_code in (200, 201), made.text
        assert made.json()["description_en"] == "<p>Keyboard</p>"


async def test_the_english_shop_shows_the_english_names_and_description():
    env = await _shop()
    h = env["h"]
    async with _client() as c:
        for cid, en in ((env["laptops"], "Laptops"),):
            r = await c.put(f"/categories/{cid}", json={"name": "لابتوبات", "code": "01", "name_en": en}, headers=h)
            assert r.status_code == 200, r.text
        r = await c.put(f"/products/{env['hp']}", headers=h, json={
            "description": "<p>لابتوب <strong>خفيف</strong></p>", "description_en": "<p>A <strong>light</strong> laptop</p>"})
        assert r.status_code == 200, r.text
        r = await c.put(f"/products/{env['dell']}", headers=h, json={"description": "لابتوب للشغل"})
        assert r.status_code == 200, r.text

    # The category page: heading in the page's language; a category with no English keeps its Arabic.
    scoped = await _read(env, catalog.read_listing, _q(), scope_category=str(env["laptops"]), language="en")
    assert scoped["scope_name"] == "Laptops"
    scoped_ar = await _read(env, catalog.read_listing, _q(), scope_category=str(env["laptops"]), language="ar")
    assert scoped_ar["scope_name"] == "لابتوبات"
    listing = await _read(env, catalog.read_listing, _q(), language="en")
    assert {f["name"] for f in listing["facets"]["categories"]} == {"Laptops", "شاشات"}
    # The words in a filtered address don't move: links shared before still work.
    assert {f["slug"] for f in listing["facets"]["categories"]} == {
        f["slug"] for f in (await _read(env, catalog.read_listing, _q(), language="ar"))["facets"]["categories"]}
    tiles = await _read(env, catalog.read_tiles, language="en")
    assert {t["name"] for t in tiles} == {"Laptops", "شاشات"}

    # The product page: the breadcrumb's category and the description in the page's language.
    hp_en = await _read(env, catalog.read_detail, str(env["hp"]), language="en")
    assert hp_en["category"]["name"] == "Laptops"
    assert hp_en["description"] == "<p>A <strong>light</strong> laptop</p>" and hp_en["description_lang"] == "en"
    hp_ar = await _read(env, catalog.read_detail, str(env["hp"]), language="ar")
    assert hp_ar["category"]["name"] == "لابتوبات"
    assert hp_ar["description"] == "<p>لابتوب <strong>خفيف</strong></p>" and hp_ar["description_lang"] == "ar"
    # No English description: the English page shows the Arabic one, marked as Arabic.
    dell_en = await _read(env, catalog.read_detail, str(env["dell"]), language="en")
    assert dell_en["description"] == "لابتوب للشغل" and dell_en["description_lang"] == "ar"

    # The header bar's categories carry both names.
    bar = await _read(env, cards.site_categories)
    laptops = next(x for x in bar if x["id"] == str(env["laptops"]))
    assert (laptops["name"], laptops["name_en"]) == ("لابتوبات", "Laptops")
    assert next(x for x in bar if x["id"] == str(env["screens"]))["name_en"] is None


async def test_an_orders_lines_and_zone_read_in_each_language(monkeypatch):
    from app.activities.general.modules.storefront.models import StorefrontOrder, StorefrontOrderItem
    from app.platform.site.models import SiteDeliveryZone

    env = await _shop()
    t, h = env["tenant_id"], env["h"]
    # The website orders' permission (E1-02), which the Studio's order cards read too.
    await _sql(env, "UPDATE sys_roles SET grants = grants || CAST('[\"site.orders\"]' AS jsonb) WHERE tenant_id = :t")
    await _sql(env, "UPDATE users SET permissions = permissions || CAST('[\"site.orders\"]' AS jsonb) WHERE tenant_id = :t")
    zone = uuid.uuid4()
    current_tenant_id.set(t)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, t)
        s.add(SiteDeliveryZone(id=zone, tenant_id=t, name="داخل السويس", name_en="Inside Suez", fee=D("50")))
        await s.flush()

        def order(code, zone_en, lines):
            o = StorefrontOrder(tenant_id=t, order_number=code, customer_name="أحمد", customer_phone="+201001234567",
                                delivery_type="delivery", zone_id=zone, zone_name="داخل السويس", zone_name_en=zone_en,
                                subtotal=D("100"), delivery_fee=D("50"), total_amount=D("150"), status="pending")
            o.items = [StorefrontOrderItem(tenant_id=t, product_id=pid, product_name=name, product_name_en=name_en,
                                           unit_price=D("50"), quantity=1, total_price=D("50"))
                       for pid, name, name_en in lines]
            return o
        # Placed before lines kept their English: the product and the zone have one today.
        old = order("ORD-2612-0001", None, [(env["hp"], "لابتوب HP ProBook", None), (None, "منتج اتمسح", None)])
        # Placed with both names; the product's English changed since, the order keeps its own.
        new = order("ORD-2612-0002", "Suez city", [(env["dell"], "لابتوب Dell", "Dell (as ordered)")])
        s.add_all([old, new])
        await s.commit()
        tokens = {old.order_number: old.access_token, new.order_number: new.access_token}

    async with _client() as c:
        r = await c.get("/site/orders", headers=h)
        assert r.status_code == 200, r.text
        listed = {o["order_number"]: o for o in r.json()["items"]}
        monkeypatch.setattr("app.platform.site.simple_flag.simple_studio_enabled", AsyncMock(return_value=True))
        r = await c.get("/site/simple/today", headers=h)
        assert r.status_code == 200, r.text
        card = r.json()
    first, second = listed["ORD-2612-0001"], listed["ORD-2612-0002"]
    assert (first["zone_name"], first["zone_name_en"]) == ("داخل السويس", "Inside Suez")
    assert {(i["product_name"], i["product_name_en"]) for i in first["items"]} == {
        ("لابتوب HP ProBook", "HP ProBook"), ("منتج اتمسح", None)}
    assert second["zone_name_en"] == "Suez city"
    assert [(i["product_name"], i["product_name_en"]) for i in second["items"]] == [("لابتوب Dell", "Dell (as ordered)")]
    cards = {i["ref"]: i for i in card["items"] if i["kind"] == "order"}
    assert cards["ORD-2612-0001"]["zone_en"] == "Inside Suez"
    assert {(x["name"], x["name_en"]) for x in cards["ORD-2612-0001"]["lines"]} == {
        ("لابتوب HP ProBook", "HP ProBook"), ("منتج اتمسح", None)}
    assert [(x["name"], x["name_en"]) for x in cards["ORD-2612-0002"]["lines"]] == [("لابتوب Dell", "Dell (as ordered)")]

    # The public confirmation, in the page's language.
    sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "website" / "backend"))
    from website_api.routers import public_pages
    current_tenant_id.set(t)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, t)
        conf = {lang: await public_pages._order_confirmation(s, None, "ORD-2612-0001", lang, tokens["ORD-2612-0001"])
                for lang in ("en", "ar")}
        kept = await public_pages._order_confirmation(s, None, "ORD-2612-0002", "en", tokens["ORD-2612-0002"])
    assert sorted(x["name"] for x in conf["en"]["lines"]) == sorted(["HP ProBook", "منتج اتمسح"])
    assert sorted(x["name"] for x in conf["ar"]["lines"]) == sorted(["لابتوب HP ProBook", "منتج اتمسح"])
    assert (conf["en"]["zone_name"], conf["en"]["zone_name_en"]) == ("داخل السويس", "Inside Suez")
    assert [x["name"] for x in kept["lines"]] == ["Dell (as ordered)"] and kept["zone_name_en"] == "Suez city"


async def test_a_line_placed_in_english_before_lines_kept_both_names_reads_in_arabic_too(monkeypatch):
    """sf8: an order placed on the English page before E1-06 kept the product's English name in the
    line's one name, so the Arabic ERP and Studio showed it in English. When that name is the
    product's English name today, the Arabic one is the product's Arabic name today."""
    from app.activities.general.modules.storefront.models import StorefrontOrder, StorefrontOrderItem

    env = await _shop()
    t, h = env["tenant_id"], env["h"]
    await _sql(env, "UPDATE sys_roles SET grants = grants || CAST('[\"site.orders\"]' AS jsonb) WHERE tenant_id = :t")
    await _sql(env, "UPDATE users SET permissions = permissions || CAST('[\"site.orders\"]' AS jsonb) WHERE tenant_id = :t")
    current_tenant_id.set(t)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, t)
        o = StorefrontOrder(tenant_id=t, order_number="ORD-202612-4383", customer_name="Ahmed", customer_phone="+201001234567",
                            delivery_type="pickup", subtotal=D("150"), delivery_fee=D("0"), total_amount=D("150"),
                            status="pending")
        o.items = [StorefrontOrderItem(tenant_id=t, product_id=pid, product_name=name, product_name_en=None,
                                       unit_price=D("50"), quantity=1, total_price=D("50"))
                   for pid, name in (
                       (env["hp"], "HP ProBook"),         # the English name, kept as the line's one name
                       (env["dell"], "Dell (as ordered)"),  # a name the product no longer has: kept as it is
                       (env["lg"], "شاشة LG 24"))]           # placed in Arabic: unchanged
        s.add(o)
        await s.commit()

    async with _client() as c:
        r = await c.get("/site/orders", headers=h)
        assert r.status_code == 200, r.text
        monkeypatch.setattr("app.platform.site.simple_flag.simple_studio_enabled", AsyncMock(return_value=True))
        card = (await c.get("/site/simple/today", headers=h)).json()
    listed = next(x for x in r.json()["items"] if x["order_number"] == "ORD-202612-4383")
    expected = [("لابتوب HP ProBook", "HP ProBook"), ("Dell (as ordered)", "Dell laptop"), ("شاشة LG 24", "LG 24 monitor")]
    assert [(i["product_name"], i["product_name_en"]) for i in listed["items"]] == expected
    lines = next(i for i in card["items"] if i["kind"] == "order" and i["ref"] == "ORD-202612-4383")["lines"]
    assert [(x["name"], x["name_en"]) for x in lines] == expected


async def test_the_page_draws_the_english_description_as_rich_text():
    from app.platform.site.render import render_document
    from app.platform.site.storefront.shop import resolve_shop
    from app.framework.storefront_runtime import SourceContext
    from tests.test_shop_listing import _Params

    env = await _shop()
    async with _client() as c:
        await c.put(f"/categories/{env['laptops']}", json={"name": "لابتوبات", "code": "01", "name_en": "Laptops"},
                    headers=env["h"])
        await c.put(f"/products/{env['hp']}", headers=env["h"],
                    json={"description_en": "<p>A <strong>light</strong> laptop</p><ul><li>16 GB</li></ul>"})
        await c.put(f"/products/{env['dell']}", headers=env["h"], json={"description": "لابتوب للشغل"})
    tree = {"id": "n_root01", "type": "section", "settings": {}, "content": {}, "children": [
        {"id": "n_cols01", "type": "columns", "settings": {}, "content": {}, "children": [
            {"id": "n_col001", "type": "column", "settings": {}, "content": {}, "children": [
                {"id": "n_detl01", "type": "product_detail", "settings": {"desktop": {}}, "content": {},
                 "children": []}]}]}]}

    async def page(pid, lang):
        current_tenant_id.set(env["tenant_id"])
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            ctx = SourceContext(env["tenant_id"], lang, frozenset({"inventory", "website"}), "public", route_item=str(pid))
            shop = await resolve_shop(s, tree, ctx, _Params({}), route_kind="p", shop_path="/shop")
        return render_document(tree, {"titles": {"ar": "المتجر", "en": "Shop"}, "canonical": "https://shop.example/p"},
                               {"storefront": {"version": 1}}, lang=lang, link_base="/site/s", shop=shop)

    html = await page(env["hp"], "en")
    assert '<p dir="auto">A <strong>light</strong> laptop</p><ul><li dir="auto">16 GB</li></ul>' in html
    assert ">Laptops<" in html                                         # the breadcrumb
    # Search engines get the text a visitor reads, not the markup.
    assert '"description":"A light laptop 16 GB"' in html
    assert '<meta name="description" content="A light laptop 16 GB">' in html
    dell = await page(env["dell"], "en")
    assert '<div class="mz-pd-rich" lang="ar"><p dir="auto">لابتوب للشغل</p></div>' in dell


async def test_a_service_has_an_english_description():
    env = await _shop()
    current_tenant_id.set(env["tenant_id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        row = HelpdeskOffering(tenant_id=env["tenant_id"], name="صيانة لابتوب", name_en="Laptop repair",
                               description="كشف وتنظيف", description_en="Check-up and cleaning",
                               starting_amount=150, currency="EGP")
        s.add(row)
        await s.commit()
        got = (await s.execute(text("SELECT description_en FROM helpdesk_offerings WHERE id = :i"), {"i": row.id})).scalar()
    assert got == "Check-up and cleaning"


async def test_the_migration_is_additive_and_runs_twice():
    from app.db.base import engine

    schema = f"e1_english_{uuid.uuid4().hex[:8]}"
    try:
        async with engine.begin() as conn:
            await conn.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await conn.execute(text(f"CREATE SCHEMA {schema}"))
            await conn.execute(text(f"SET LOCAL search_path TO {schema}, public"))
            for table in ("categories", "subcategories", "products"):
                await conn.execute(text(f"CREATE TABLE {table} (id uuid PRIMARY KEY, name varchar(128), description text)"))
            await conn.execute(text("CREATE TABLE helpdesk_offerings (id uuid PRIMARY KEY, description text NOT NULL DEFAULT '')"))
            await conn.execute(text("CREATE TABLE storefront_order_items (id uuid PRIMARY KEY, product_name varchar(255) NOT NULL)"))
            await conn.execute(text("INSERT INTO helpdesk_offerings VALUES (gen_random_uuid(), 'old')"))
            await conn.execute(text("INSERT INTO storefront_order_items VALUES (gen_random_uuid(), 'لابتوب')"))
            for _ in range(2):
                for stmt in split_statements(dict(MIGRATIONS)[MIGRATION]):
                    if stmt.strip():
                        await conn.exec_driver_sql(stmt)
            cols = {(r.table_name, r.column_name) for r in (await conn.execute(text(
                "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = :s"),
                {"s": schema})).all()}
            assert {("categories", "name_en"), ("subcategories", "name_en"), ("products", "description_en"),
                    ("helpdesk_offerings", "description_en"), ("storefront_order_items", "product_name_en")} <= cols
            assert (await conn.execute(text("SELECT description_en FROM helpdesk_offerings"))).scalars().all() == [""]
            # A line from before keeps its name, with no English.
            assert (await conn.execute(text("SELECT product_name, product_name_en FROM storefront_order_items"))).all() == [
                ("لابتوب", None)]
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
