"""The shop's blocks drawn (ADR-020 P2-D3), without a database.

- Without records (Studio, export) every block draws its inert sample: no form posts anywhere.
- On the public site a block whose records were not read draws nothing.
- The card is compact: the heart is a small icon button, the add button is small, and there is no
  «احفظ للاحقاً» button on the card.
- The grid is two columns on phones and four on desktop.
- The listing keeps every choice in its links, counts facets, and a filtered or searched address
  is noindex; the product page names the document, carries Product and BreadcrumbList JSON-LD,
  a quantity, add to cart, WhatsApp order and the phone buy bar.
- A page without shop blocks gets neither the shop stylesheet nor any of its markup, and the
  cart and checkout of a site that has not opted into the storefront render as before.
"""
import re

from app.activities.general.modules.inventory.storefront.catalog import ListingQuery
from app.platform.site import render
from app.platform.site.storefront.shop import has_shop_block, shop_nodes

MONEY = "mizan.money.experimental.v0"
P1 = "11111111-1111-1111-1111-111111111111"
P2 = "22222222-2222-2222-2222-222222222222"
BRAND = "33333333-3333-3333-3333-333333333333"


def node(nid, ntype, settings=None, content=None):
    return {"id": nid, "type": ntype, "settings": {"desktop": settings or {}},
            "content": {"ar": content or {}, "en": content or {}}, "children": []}


def page(*blocks):
    return {"id": "n_root01", "type": "section", "settings": {}, "content": {}, "children": [
        {"id": "n_cols01", "type": "columns", "settings": {}, "content": {}, "children": [
            {"id": "n_col001", "type": "column", "settings": {}, "content": {}, "children": list(blocks)}]}]}


def card(pid, name, amount, **extra):
    return {"id": pid, "slug": name.lower().replace(" ", "-"), "name": name, "brand": "HP", "brand_id": BRAND,
            "specs": "16 GB · 512 GB", "price": {"schema": MONEY, "amount": amount, "currency": "EGP"},
            "compare_at": None, "image": None, "availability": "in_stock", **extra}


THEME = {"storefront": {"version": 1}, "header": {"icons": [{"icon": "whatsapp", "href": "https://wa.me/201000000000"}]}}


def doc(tree, shop=None, **kw):
    return render.render_document(tree, {"titles": {"ar": "المتجر"}, "canonical": "https://shop.example/site/s/shop"},
                                  kw.pop("theme", THEME), lang=kw.pop("lang", "ar"), link_base="/site/s",
                                  cart_add_base="/cart/s/shop/add", shop=shop, **kw)


def listing_data(query=None, items=None):
    return {"items": items if items is not None else [card(P1, "HP ProBook", "30000.00", compare_at={"schema": MONEY, "amount": "33000.00", "currency": "EGP"}),
                                                      card(P2, "Dell", "25000.00", availability="out_of_stock")],
            "total": 2, "page": 1, "pages": 3, "query": query or ListingQuery(), "show_price": True,
            "show_availability": True, "scope": None,
            "facets": {"brands": [{"id": BRAND, "name": "HP", "count": 1}],
                       "categories": [{"id": P2, "name": "لابتوبات", "count": 2}],
                       "price": {"min": "25000", "max": "30000", "currency": "EGP"}}}


def test_the_shop_blocks_are_found_in_a_tree():
    tree = page(node("n_list01", "product_listing"), node("n_head01", "heading", {"level": 2}, {"text": "x"}))
    assert has_shop_block(tree) and [n["id"] for n in shop_nodes(tree)] == ["n_list01"]
    assert not has_shop_block(page(node("n_head01", "heading", {"level": 2}, {"text": "x"})))


def test_without_records_every_block_draws_an_inert_sample():
    tree = page(node("n_list01", "product_listing"), node("n_detl01", "product_detail"),
                node("n_rail01", "product_rail", content={"title": "جديد"}), node("n_tile01", "category_tiles"))
    html = doc(tree)
    body = html.split("<body>")[1]
    assert body.count('class="mz-pc') >= 8
    assert "<form" not in body.split('class="mz-lst')[1].split("mz-filters")[0]
    assert 'method="post"' not in body
    assert "منتجات للتجربة" in body


def test_on_the_public_site_a_block_without_records_draws_nothing():
    html = doc(page(node("n_list01", "product_listing"), node("n_rail01", "product_rail")), shop={"blocks": {}})
    body = html.split("<body>")[1]
    assert "mz-pc" not in body and "mz-lst" not in body


def test_the_card_is_compact_with_a_heart_and_a_small_add_button():
    shop = {"blocks": {"n_list01": listing_data()}, "product_page": True, "wished": [P1], "account_href": "/account"}
    html = doc(page(node("n_list01", "product_listing")), shop)
    first = html.split('<article class="mz-pc')[1].split("</article>")[0]
    assert 'class="mz-pc-wish" href="/site/s/account"' in first and 'aria-label="احفظ في المفضلة"' in first
    assert "احفظ للاحقاً" not in html and "mz-wish-submit" not in html
    assert '<span>أضف</span>' in first and 'name="product" value="%s"' % P1 in first
    assert 'href="/site/s/product/hp-probook"' in first
    assert "<s>33,000 ج.م</s>" in first and "خصم 9٪" in first
    out = html.split('<article class="mz-pc mz-pc-out')[1].split("</article>")[0]
    assert "https://wa.me/201000000000?text=" in out and 'name="product"' not in out
    # A signed-in visitor's saved product is pressed and posts a removal.
    shop["wished"] = [P1]
    signed = doc(page(node("n_list01", "product_listing")), shop,
                 account={"state": "signed_in", "post_base": "/account/s/shop"})
    assert 'action="/account/s/shop/wishlist/remove?lang=ar"' in signed and 'aria-pressed="true"' in signed


def test_the_grid_is_two_columns_on_phones_and_four_on_desktop():
    css = render.SHOP_CSS
    assert ".mz-grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr))" in css
    phone = css[css.index("@media (max-width:768px)"):]
    assert ".mz-grid{grid-template-columns:repeat(2,minmax(0,1fr))" in phone


def test_the_listing_keeps_every_choice_and_a_filtered_address_is_noindex():
    query = ListingQuery(q="hp", brands=[BRAND], sort="price_asc", page=2)
    shop = {"blocks": {"n_list01": {**listing_data(query), "page": 2}}, "product_page": True}
    html = doc(page(node("n_list01", "product_listing")), shop)
    assert '<meta name="robots" content="noindex,follow">' in html
    # Each pager link keeps the search, the brand and the sort.
    assert 'href="?q=hp&amp;brand=%s&amp;sort=price_asc&amp;p=3"' % BRAND in html
    assert 'href="?q=hp&amp;brand=%s&amp;sort=price_asc"' % BRAND in html         # page 1
    # Removing the brand chip keeps the rest.
    assert 'class="mz-chip" href="?q=hp&amp;sort=price_asc"' in html
    assert 'name="brand" value="%s" checked' % BRAND in html
    assert "صفحة 2 من 3" in html and '"@type":"ItemList"' in html
    plain = doc(page(node("n_list01", "product_listing")), {"blocks": {"n_list01": listing_data()}, "product_page": True})
    assert "noindex" not in plain


def test_no_results_echo_the_search_with_a_way_on():
    shop = {"blocks": {"n_list01": {**listing_data(ListingQuery(q="zzz"), items=[]), "total": 0, "pages": 1}}}
    html = doc(page(node("n_list01", "product_listing")), shop)
    assert "مفيش نتايج لـ «zzz»" in html and "امسح البحث" in html and "wa.me/201000000000?text=" in html


def test_the_product_page():
    detail = {**card(P1, "لابتوب HP i7-13645HX", "30000.00"), "gallery": [
        {"schema": "x", "src": "/uploads/t/a/product_image/1.png", "alt": "a"},
        {"schema": "x", "src": "/uploads/t/a/product_image/2.png", "alt": "a"}],
        "specs": [{"name": "الرامات", "value": "16 GB"}], "description": "لابتوب قوي للشغل والألعاب.",
        "category": {"id": P2, "name": "لابتوبات"}, "related": [card(P2, "Dell", "25000.00")], "currency": "EGP"}
    shop = {"blocks": {"n_detl01": detail}, "product_page": True, "shop_path": "/shop", "category_path": "/category",
            "delivery": {"zones": 3, "from": "50.00", "free": True, "pickup": True, "pickup_address": "السويس"}}
    html = doc(page(node("n_detl01", "product_detail")), shop, route_kind="p")
    assert "<title>لابتوب HP i7-13645HX</title>" in html
    assert "<h1" in html and "<bdi>HP i7\u201113645HX</bdi>" in html
    assert '"@type":"Product"' in html and '"@type":"BreadcrumbList"' in html and '"availability":"https://schema.org/InStock"' in html
    assert html.count("<figure id=") == 2 and 'class="mz-pd-thumbs"' in html and "1 / 2" in html
    assert 'name="qty"' in html and 'id="mz-buy-n_detl01"' in html and 'form="mz-buy-n_detl01"' in html
    assert "اطلب على واتساب" in html and "التوصيل لـ 3 مناطق، من 50 ج.م" in html
    assert 'href="/site/s/category/c/%s"' % P2 in html            # the crumb to the category page
    assert 'href="/site/s/shop?brand=%s"' % BRAND in html          # the brand to the filtered listing
    assert "mz-has-buybar" in html and "منتجات مشابهة" in html
    assert '<meta name="description" content="لابتوب قوي للشغل والألعاب.">' in html


def test_the_hero_is_the_home_pages_main_heading():
    hero = node("n_hero01", "shop_hero", {"f1_icon": "Truck"},
                {"title": "وريا <mark>للكمبيوتر</mark>", "lead": "صيانة وبيع", "primary_label": "تسوّق",
                 "primary_href": "/shop", "secondary_label": "واتساب", "secondary_href": "https://wa.me/201000000000",
                 "f1_title": "توصيل", "f1_text": "لكل السويس", "f2_title": "ضمان"})
    html = doc(page(hero), is_home=True)
    body = html.split("<body>")[1]
    assert '<h1 dir="auto">وريا <mark>للكمبيوتر</mark></h1>' in body
    assert 'href="/site/s/shop"' in body and 'href="https://wa.me/201000000000"' in body
    assert body.count('class="mz-hero-feat"') == 2
    assert "mz-hero-inner" not in doc(page(node("n_hero01", "shop_hero"))).split("<body>")[1]   # no title, no hero


def test_pages_without_shop_blocks_are_untouched():
    plain = page(node("n_head01", "heading", {"level": 1}, {"text": "مرحبا"}))
    html = render.render_document(plain, {"titles": {"ar": "x"}}, None, lang="ar")
    assert render.SHOP_CSS not in html and "mz-pc" not in html
    cart = page(node("n_cart01", "cart"))
    legacy = render.render_document(cart, {"titles": {"ar": "x"}}, None, lang="ar",
                                    cart={"lines": [{"id": P1, "name": "x", "qty": 1, "unit": "1", "total": "1"}],
                                          "total": "1", "set_base": "/cart/s/cart/set"})
    assert "mz-cart-sf" not in legacy and "mz-cart-photo" not in legacy and render.SHOP_CSS not in legacy
    sf = doc(cart, cart={"lines": [{"id": P1, "name": "x", "qty": 1, "unit": "1", "total": "1", "image": None}],
                         "total": "1", "set_base": "/cart/s/cart/set", "delivery_from": "50 ج.م", "delivery_choice": True})
    assert "mz-cart-sf" in sf and "التوصيل: بيتحدد في الخطوة الجاية (من 50 ج.م)" in sf


def test_the_storefront_checkout_has_steps_and_the_confirmation_only_for_its_own_order():
    tree = page(node("n_chk001", "checkout"))
    checkout = {"post_base": "/cart/s/checkout/checkout", "ordered": None,
                "summary": {"lines": [{"name": "HP", "qty": 2, "total": "60,000 ج.م"}], "total": "60,000 ج.م"}}
    html = doc(tree, checkout=checkout)
    assert html.count('class="mz-co-step"') == 3 and "ملخص الطلب" in html and "الدفع عند الاستلام" in html
    assert re.search(r'name="name"[^>]*required', html)
    conf = {"number": "ORD-202612-1234", "lines": [{"name": "HP", "qty": 2, "total": "60,000 ج.م"}],
            "subtotal": "60,000 ج.م", "fee": "50 ج.م", "total": "60,050 ج.م", "delivery_type": "delivery",
            "zone_name": "السويس"}
    done = doc(tree, checkout={**checkout, "ordered": "ORD-202612-1234", "confirmation": conf})
    assert "طلبك وصلنا" in done and "60,050 ج.م" in done and "السويس" in done and "اسأل عن طلبك على واتساب" in done
    other = doc(tree, checkout={**checkout, "ordered": "ORD-202612-9999", "confirmation": None})
    assert "طلبك وصلنا" not in other and "ORD-202612-9999" in other


def test_available_to_order_reads_the_same_in_the_label_the_json_ld_and_the_button():
    # sf2 trial: uncounted stock printed «متوفر» and InStock. «متاح بالطلب» keeps the add button
    # (the cart accepts it) and says BackOrder; out of stock has no add button and says so.
    detail = {**card(P1, "ماوس لوجيتك B100", "265.00", availability="on_order"), "gallery": [], "specs": [],
              "description": None, "category": None, "related": [], "currency": "EGP"}
    shop = {"blocks": {"n_detl01": detail}, "product_page": True, "shop_path": "/shop", "category_path": "/category"}
    html = doc(page(node("n_detl01", "product_detail")), shop, route_kind="p")
    assert "متاح بالطلب" in html and "متوفر<" not in html
    assert '"availability":"https://schema.org/BackOrder"' in html and 'name="qty"' in html
    out = {**detail, "availability": "out_of_stock"}
    html = doc(page(node("n_detl01", "product_detail")), {**shop, "blocks": {"n_detl01": out}}, route_kind="p")
    assert "غير متوفر حاليًا" in html and '"availability":"https://schema.org/OutOfStock"' in html
    assert 'name="qty"' not in html and "اسأل عن التوفر على واتساب" in html
