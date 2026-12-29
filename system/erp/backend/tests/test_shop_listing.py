"""The shop's blocks read the catalogue through the owner's consent (ADR-020 P2-D3), against the database.

A shop with three published products in two categories, two brands, a spec on the card, a
previous price and extra photos:
- the listing filters by brand, category, price, stock and search, sorts, pages, and counts each
  facet with every other filter applied (what choosing it gives);
- a v4 consent shows the products as before: no brand, no specs, no previous price, no extra
  photos; v5 shows them;
- prices off: no price filter, no price sort, no prices on the cards;
- a product not in the site catalogue never appears, and its page answers None;
- the product page has the gallery (main photo first, then the extra ones in order), the specs,
  its published category and related products from the same category;
- tiles count only what a visitor can reach; a category listing scoped by the route lists only it;
- the public page renders the listing, the product page with JSON-LD, and a filtered listing is
  noindex.
"""
import json
import uuid
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.activities.general.modules.inventory.models.product import Category, Product
from app.activities.general.modules.inventory.storefront import cards, catalog, provider
from app.db.base import AsyncSessionLocal
from app.framework.storefront_runtime import SourceContext
from app.platform.settings.models import StoreSetting
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from main import app
from tests.test_product_image_website_card import PNG, _workspace, pytestmark  # noqa: F401


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


def _client():
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _shop() -> dict:
    env = await _workspace()
    t = env["tenant_id"]
    current_tenant_id.set(t)
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, t)
        laptops = Category(id=uuid.uuid4(), tenant_id=t, name="لابتوبات", code="01")
        screens = Category(id=uuid.uuid4(), tenant_id=t, name="شاشات", code="02")
        hidden_cat = Category(id=uuid.uuid4(), tenant_id=t, name="مخفي")
        s.add_all([laptops, screens, hidden_cat])
        await s.flush()
        hp = Product(id=uuid.uuid4(), tenant_id=t, name="لابتوب HP ProBook", name_en="HP ProBook", code=f"HP-{t.hex[:5]}",
                     retail_price=Decimal("30000"), compare_at_price=Decimal("33000"), category_id=laptops.id,
                     stock_status="tracked", is_active=True)
        dell = Product(id=uuid.uuid4(), tenant_id=t, name="لابتوب Dell", name_en="Dell laptop", code=f"DL-{t.hex[:5]}",
                       retail_price=Decimal("25000"), category_id=laptops.id, is_active=True)
        lg = Product(id=uuid.uuid4(), tenant_id=t, name="شاشة LG 24", name_en="LG 24 monitor", code=f"LG-{t.hex[:5]}",
                     retail_price=Decimal("5000"), category_id=screens.id, is_active=True)
        off = Product(id=uuid.uuid4(), tenant_id=t, name="منتج مش على الموقع", code=f"OF-{t.hex[:5]}",
                      retail_price=Decimal("10"), category_id=laptops.id, is_active=True)
        s.add_all([hp, dell, lg, off])
        await s.commit()
    env.update(laptops=laptops.id, screens=screens.id, hp=hp.id, dell=dell.id, lg=lg.id, off=off.id,
               products=[hp.id, dell.id, lg.id, env["product"]])
    async with _client() as c:
        h = env["h"]
        hp_brand = (await c.post("/brands", json={"name": "HP"}, headers=h)).json()["id"]
        dell_brand = (await c.post("/brands", json={"name": "Dell"}, headers=h)).json()["id"]
        for pid, brand in ((hp.id, hp_brand), (dell.id, dell_brand)):
            r = await c.put(f"/products/{pid}", json={"brand_id": brand}, headers=h)
            assert r.status_code == 200, r.text
        ram = (await c.post("/product-specs", json={"name": "الرامات", "name_en": "RAM", "unit": "GB", "on_card": True},
                            headers=h)).json()
        r = await c.put(f"/products/{hp.id}/specs", json={"values": [{"attribute_id": ram["id"], "value": "16"}]}, headers=h)
        assert r.status_code == 200, r.text
        for i in range(2):
            r = await c.post(f"/products/{hp.id}/image" if i == 0 else f"/products/{hp.id}/images", headers=h,
                             files={"file": (f"hp{i}.png", PNG, "image/png")})
            assert r.status_code == 200, r.text
    env.update(hp_brand=hp_brand, dell_brand=dell_brand)
    # HP has 2 in stock; nothing else is stock-counted.
    await _sql(env, "INSERT INTO warehouses (id, tenant_id, code, name, is_active)"
                    " VALUES (gen_random_uuid(), :t, 'WH1', 'المحل', true)")
    await _sql(env, "INSERT INTO stock_movements (id, tenant_id, product_id, movement_type, qty, unit_cost, unit_price, warehouse_id, created_at)"
                    " SELECT gen_random_uuid(), :t, :p, 'opening_stock', 2, 20000, 20000, w.id, now() FROM warehouses w"
                    " WHERE w.tenant_id = :t LIMIT 1", p=hp.id)
    await _sql(env, "INSERT INTO stock_balances (product_id, warehouse_id, qty) SELECT :p, id, 2 FROM warehouses WHERE tenant_id = :t", p=hp.id)
    await _sql(env, "INSERT INTO warehouse_product_status (product_id, warehouse_id, status) SELECT :p, id, 'tracked' FROM warehouses"
                    " WHERE tenant_id = :t", p=hp.id)
    await _consent(env)
    return env


async def _sql(env, sql, **params):
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await s.execute(text(sql), {"t": env["tenant_id"], **params})
        await s.commit()


async def _consent(env, schema=cards.SCHEMA_V5, show_price=True):
    ids = [str(p) for p in env["products"]]
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await s.execute(text("DELETE FROM store_settings WHERE tenant_id = :t AND key IN (:a, :b)"),
                        {"t": env["tenant_id"], "a": provider.SETTING_KEY, "b": cards.SETTING_KEY})
        s.add(StoreSetting(key=provider.SETTING_KEY, value=json.dumps(
            {"schema": provider.SCHEMA, "products": ids, "categories": [str(env["laptops"]), str(env["screens"])]})))
        s.add(StoreSetting(key=cards.SETTING_KEY, value=json.dumps(
            {"schema": schema, "products": ids, "show_price": show_price, "show_image": True,
             "show_description": True, "show_availability": True, "currency": "EGP" if show_price else None})))
        await s.commit()


async def _read(env, fn, *args, language="ar", **kw):
    current_tenant_id.set(env["tenant_id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        ctx = SourceContext(env["tenant_id"], language, frozenset({"inventory", "website"}), "public")
        return await fn(s, ctx, *args, **kw)


def _q(**kw):
    return catalog.listing_query(_Params(kw))


class _Params(dict):
    def getlist(self, key):
        value = self.get(key)
        return value if isinstance(value, list) else ([value] if value else [])


async def test_the_listing_filters_counts_sorts_and_pages():
    env = await _shop()
    out = await _read(env, catalog.read_listing, _q())
    names = [i["name"] for i in out["items"]]
    assert out["total"] == 4 and "منتج مش على الموقع" not in names
    facets = out["facets"]
    assert facets["out_of_stock"] is False and out["in_scope"] == 4
    assert {(b["name"], b["count"]) for b in facets["brands"]} == {("HP", 1), ("Dell", 1)}
    assert {(c["name"], c["count"]) for c in facets["categories"]} == {("لابتوبات", 2), ("شاشات", 1)}
    assert (Decimal(facets["price"]["min"]), Decimal(facets["price"]["max"])) == (Decimal("265"), Decimal("30000"))
    hp = next(i for i in out["items"] if i["id"] == str(env["hp"]))
    assert (hp["brand"], hp["specs"], hp["compare_at"]["amount"], hp["availability"]) == ("HP", "16 GB", "33000.00", "in_stock")
    assert hp["image"]["src"].startswith("/uploads/t/")
    # Availability (sf2 trial): stock never recorded is «متاح بالطلب», never «متوفر».
    dell = next(i for i in out["items"] if i["id"] == str(env["dell"]))
    assert dell["availability"] == "on_order"
    await _sql(env, "UPDATE products SET stock_status = 'tracked' WHERE id = :p", p=env["dell"])
    out = await _read(env, catalog.read_listing, _q())
    assert next(i for i in out["items"] if i["id"] == str(env["dell"]))["availability"] == "out_of_stock"
    assert out["facets"]["out_of_stock"] is True
    # «خبّي غير المتوفر» hides only what cannot be ordered.
    hidden = await _read(env, catalog.read_listing, _q(stock="1"))
    assert str(env["dell"]) not in [i["id"] for i in hidden["items"]] and hidden["total"] == 3
    await _sql(env, "UPDATE products SET allow_backorder = true WHERE id = :p", p=env["dell"])
    out = await _read(env, catalog.read_listing, _q())
    assert next(i for i in out["items"] if i["id"] == str(env["dell"]))["availability"] == "on_order"
    await _sql(env, "UPDATE products SET stock_status = 'untracked', allow_backorder = false WHERE id = :p", p=env["dell"])
    # Brand: the brand facet keeps counting every brand (choosing another widens), categories narrow.
    out = await _read(env, catalog.read_listing, _q(brand=env["hp_brand"]))
    assert [i["name"] for i in out["items"]] == ["لابتوب HP ProBook"]
    assert {(c["name"], c["count"]) for c in out["facets"]["categories"]} == {("لابتوبات", 1)}
    assert {b["name"] for b in out["facets"]["brands"]} == {"HP", "Dell"}
    # Readable words (sf2 trial): ?brand=hp and ?cat=لابتوبات filter like the ids, which still work,
    # and the page writes the words back.
    out = await _read(env, catalog.read_listing, _q(brand="hp"))
    assert [i["name"] for i in out["items"]] == ["لابتوب HP ProBook"]
    assert {(b["name"], b["slug"]) for b in out["facets"]["brands"]} == {("HP", "hp"), ("Dell", "dell")}
    assert out["query"].slugs[("brand", str(env["hp_brand"]))] == "hp"
    out = await _read(env, catalog.read_listing, _q(cat="لابتوبات"))
    assert {i["name"] for i in out["items"]} == {"لابتوب HP ProBook", "لابتوب Dell"}
    assert ("لابتوبات", "لابتوبات") in {(c["name"], c["slug"]) for c in out["facets"]["categories"]}
    out = await _read(env, catalog.read_listing, _q(brand="no-such-brand"))
    assert out["total"] == 4
    # Category, price range, search and sort.
    out = await _read(env, catalog.read_listing, _q(cat=str(env["laptops"]), sort="price_asc"))
    assert [i["name"] for i in out["items"]] == ["لابتوب Dell", "لابتوب HP ProBook"]
    out = await _read(env, catalog.read_listing, _q(min="1000", max="26000"))
    assert {i["name"] for i in out["items"]} == {"لابتوب Dell", "شاشة LG 24"}
    out = await _read(env, catalog.read_listing, _q(q="probook"))
    assert [i["name"] for i in out["items"]] == ["لابتوب HP ProBook"]
    out = await _read(env, catalog.read_listing, _q(min="٥٠٠٠", max="٥٠٠٠"))
    assert [i["name"] for i in out["items"]] == ["شاشة LG 24"]
    # Junk never fails: an unknown sort, a bad id, a bad page.
    out = await _read(env, catalog.read_listing, _q(sort="evil", cat="nope", p="x", min="1e999"))
    assert out["total"] == 4
    # Paging: 12 per page clamps a page past the end to the last page.
    out = await _read(env, catalog.read_listing, _q(p="9"))
    assert (out["page"], out["pages"]) == (1, 1)


async def test_the_website_page_counts_what_a_visitor_can_see():
    """A product taken off the site, or stopped, may still be in the cards' own list."""
    env = await _shop()
    await _sql(env, """UPDATE sys_roles SET grants = grants || '["site.design"]'::jsonb WHERE tenant_id = :t""")

    async def same(*gone):
        listed = await _read(env, catalog.read_listing, _q())
        async with _client() as c:
            r = await c.get("/site/module-settings/inventory/choices", headers=env["h"])
        assert r.status_code == 200, r.text
        shown = r.json()["products"]["shown"]
        assert [p["id"] for p in shown] == [i["id"] for i in listed["items"]] and len(shown) == listed["total"]
        assert {p["id"] for p in shown} == {str(p) for p in env["products"] if p not in gone}

    await same()
    left = [str(p) for p in env["products"] if p != env["dell"]]
    await _sql(env, "UPDATE store_settings SET value = :v WHERE tenant_id = :t AND key = :k", k=provider.SETTING_KEY, v=json.dumps(
        {"schema": provider.SCHEMA, "products": left, "categories": [str(env["laptops"]), str(env["screens"])]}))
    await same(env["dell"])
    await _sql(env, "UPDATE products SET is_active = false WHERE tenant_id = :t AND id = :p", p=env["lg"])
    await same(env["dell"], env["lg"])


async def test_v4_consent_shows_the_products_as_before_and_prices_off_hides_price_filters():
    env = await _shop()
    await _consent(env, schema=cards.SCHEMA_V4)
    out = await _read(env, catalog.read_listing, _q())
    hp = next(i for i in out["items"] if i["id"] == str(env["hp"]))
    assert (hp["brand"], hp["specs"], hp["compare_at"]) == (None, None, None)
    assert out["facets"]["brands"] == []
    detail = await _read(env, catalog.read_detail, str(env["hp"]))
    assert len(detail["gallery"]) == 1 and detail["specs"] == []
    await _consent(env, show_price=False)
    out = await _read(env, catalog.read_listing, _q(sort="price_desc", min="1000"))
    assert out["facets"]["price"] is None and all(i["price"] is None for i in out["items"])
    assert out["total"] == 4   # the price filter does nothing when prices are off


async def test_a_product_with_no_price_is_shown_to_ask_about():
    env = await _shop()
    await _sql(env, "UPDATE products SET retail_price = 0 WHERE id = :p", p=env["lg"])
    lg = str(env["lg"])
    page = await _read(env, catalog.read_listing, _q())
    card = next(x for x in page["items"] if x["id"] == lg)
    assert (card["price"], card["ask_price"]) == (None, True)
    assert not any(x["ask_price"] for x in page["items"] if x["id"] in (str(env["hp"]), str(env["dell"])))
    assert Decimal(page["facets"]["price"]["min"]) > 0
    for sort in ("price_asc", "price_desc"):  # no price isn't the cheapest
        assert (await _read(env, catalog.read_listing, _q(sort=sort)))["items"][-1]["id"] == lg
    assert lg not in {x["id"] for x in (await _read(env, catalog.read_listing, _q(max="26000")))["items"]}
    item = await _read(env, cards.read_route_item, lg, ("name", "price", "priced"))
    assert (item["price"], item["priced"]) == (None, False)
    assert (await _read(env, cards.read_route_item, str(env["hp"]), ("name", "priced")))["priced"] is True


async def test_the_product_page_rail_and_tiles():
    env = await _shop()
    detail = await _read(env, catalog.read_detail, str(env["hp"]))
    assert len(detail["gallery"]) == 2
    assert detail["specs"] == [{"name": "الرامات", "value": "16 GB"}]
    assert detail["category"] == {"id": str(env["laptops"]), "slug": "لابتوبات", "name": "لابتوبات"}
    assert [r["name"] for r in detail["related"]] == ["لابتوب Dell"]
    english = await _read(env, catalog.read_detail, str(env["hp"]), language="en")
    assert (english["name"], english["specs"][0]["name"]) == ("HP ProBook", "RAM")
    assert await _read(env, catalog.read_detail, str(env["off"])) is None
    assert await _read(env, catalog.read_detail, "not-a-uuid") is None
    tiles = await _read(env, catalog.read_tiles)
    assert [(t["name"], t["count"]) for t in tiles] == [("لابتوبات", 2), ("شاشات", 1)]


async def test_a_products_own_warranty_reaches_its_page_and_clears():
    # sf2 trial gap c: the ERP product form's warranty line, over the shop's; "" clears it.
    env = await _shop()
    async with _client() as c:
        r = await c.put(f"/products/{env['hp']}", json={"warranty": "ضمان سنتين من الوكيل", "warranty_en": "2-year warranty"},
                        headers=env["h"])
        assert r.status_code == 200 and r.json()["warranty"] == "ضمان سنتين من الوكيل"
    assert (await _read(env, catalog.read_detail, str(env["hp"])))["warranty"] == "ضمان سنتين من الوكيل"
    assert (await _read(env, catalog.read_detail, str(env["hp"]), language="en"))["warranty"] == "2-year warranty"
    assert (await _read(env, catalog.read_detail, str(env["dell"])))["warranty"] is None
    async with _client() as c:
        r = await c.put(f"/products/{env['hp']}", json={"warranty": "", "warranty_en": ""}, headers=env["h"])
        assert (r.json()["warranty"], r.json()["warranty_en"]) == (None, None)
    rail = await _read(env, catalog.read_rail, "category", str(env["screens"]))
    assert [r["name"] for r in rail] == ["شاشة LG 24"]
    scoped = await _read(env, catalog.read_listing, _q(), scope_category=str(env["screens"]))
    assert [i["name"] for i in scoped["items"]] == ["شاشة LG 24"] and scoped["scope_name"] == "شاشات"
    assert scoped["facets"]["categories"] == []


async def test_the_resolver_and_the_renderer_draw_the_shop():
    from app.platform.site.render import render_document
    from app.platform.site.storefront.shop import resolve_shop

    env = await _shop()

    def node(nid, ntype, settings=None):
        return {"id": nid, "type": ntype, "settings": {"desktop": settings or {}}, "content": {}, "children": []}

    tree = {"id": "n_root01", "type": "section", "settings": {}, "content": {}, "children": [
        {"id": "n_cols01", "type": "columns", "settings": {}, "content": {}, "children": [
            {"id": "n_col001", "type": "column", "settings": {}, "content": {}, "children": [
                node("n_list01", "product_listing"), node("n_detl01", "product_detail")]}]}]}
    current_tenant_id.set(env["tenant_id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        ctx = SourceContext(env["tenant_id"], "ar", frozenset({"inventory", "website"}), "public", route_item=str(env["hp"]))
        shop = await resolve_shop(s, tree, ctx, _Params({"brand": env["hp_brand"]}), route_kind="p",
                                  shop_path="/shop")
    assert set(shop["blocks"]) == {"n_list01", "n_detl01"}
    html = render_document(tree, {"titles": {"ar": "المتجر"}, "canonical": "https://shop.example/site/s/product/hp"},
                           {"storefront": {"version": 1}}, lang="ar", link_base="/site/s",
                           cart_add_base="/cart/s/product/add", shop=shop)
    assert html.count('class="mz-pc') >= 2
    assert '<meta name="robots" content="noindex,follow">' in html          # a filtered listing
    assert '"@type":"Product"' in html and '"priceCurrency":"EGP"' in html
    assert "<title>لابتوب HP ProBook</title>" in html
    assert 'name="qty"' in html and 'action="/cart/s/product/add?lang=ar"' in html
    assert "mz-has-buybar" in html


async def test_the_canvas_draws_the_shop_blocks_from_the_server():
    env = await _shop()
    h = env["h"]
    # The canvas belongs to whoever may manage the site.
    await _sql(env, "UPDATE sys_roles SET grants = grants || CAST('[\"site.design\"]' AS jsonb) WHERE tenant_id = :t")
    await _sql(env, "UPDATE users SET permissions = permissions || CAST('[\"site.design\"]' AS jsonb) WHERE tenant_id = :t")
    listing = {"id": "n_list01", "type": "product_listing", "settings": {"desktop": {}}, "content": {}}
    async with _client() as c:
        r = await c.post("/site/storefront/block-preview", json={"node": listing, "language": "ar"}, headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["sample"] is False and "لابتوب HP ProBook" in r.json()["html"]
        assert "<form" not in r.json()["html"].split('class="mz-grid"')[1]   # cards are inert on the canvas
        detail = {"id": "n_detl01", "type": "product_detail", "settings": {"desktop": {}}, "content": {}}
        r = await c.post("/site/storefront/block-preview", json={"node": detail, "language": "en"}, headers=h)
        assert r.status_code == 200 and "<h1" in r.json()["html"]
        hero = {"id": "n_hero01", "type": "shop_hero", "settings": {"desktop": {"f1_icon": "Truck"}},
                "content": {"ar": {"title": "وريا", "f1_title": "توصيل"}, "en": {"title": "Wirya", "f1_title": "Delivery"}}}
        r = await c.post("/site/storefront/block-preview", json={"node": hero, "language": "en"}, headers=h)
        assert r.status_code == 200 and ">Wirya</h1>" in r.json()["html"] and "Delivery" in r.json()["html"]
        bad = await c.post("/site/storefront/block-preview", json={"node": {**listing, "type": "html"}}, headers=h)
        assert bad.status_code == 422
        anon = await c.post("/site/storefront/block-preview", json={"node": listing})
        assert anon.status_code in (401, 403)
