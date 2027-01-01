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
import uuid
from html import unescape
from pathlib import Path

from app.activities.general.modules.inventory.storefront.catalog import ListingQuery
from app.platform.site import render
from app.platform.site.shop_render import category_icon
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


def test_a_product_with_no_price_is_asked_about_not_ordered():
    free = card(P1, "HP ProBook", "0.00", ask_price=True)
    free["price"] = None
    shop = {"blocks": {"n_list01": listing_data(items=[free])}, "product_page": True, "wished": [], "account_href": "/account"}
    first = doc(page(node("n_list01", "product_listing")), shop).split('<article class="mz-pc')[1].split("</article>")[0]
    assert "اسأل عن السعر" in first and "https://wa.me/201000000000?text=" in first
    assert 'name="product"' not in first and "ج.م" not in first
    # No WhatsApp: the words, and nothing to press.
    bare = doc(page(node("n_list01", "product_listing")), shop, theme={"storefront": {"version": 1}}, lang="en")
    first = bare.split('<article class="mz-pc')[1].split("</article>")[0]
    assert '<p class="mz-ask">Ask for the price</p>' in first and 'name="product"' not in first


def test_a_sold_out_card_with_no_whatsapp_says_it_once_and_has_no_button():
    shop = {"blocks": {"n_list01": listing_data(items=[card(P1, "HP ProBook", "1500.00", availability="out_of_stock")])},
            "product_page": True, "wished": [], "account_href": "/account"}
    for lang, says in (("ar", "مش متوفر"), ("en", "Out of stock")):
        bare = doc(page(node("n_list01", "product_listing")), shop, theme={"storefront": {"version": 1}}, lang=lang)
        first = bare.split('<article class="mz-pc')[1].split("</article>")[0]
        assert "mz-btn" not in first and first.count(says) == 1


def test_a_refused_add_says_the_product_has_no_price():
    assert "من غير سعر" in render._cart_notice({"error": "price"}, "ar")
    assert "no price yet" in render._cart_notice({"error": "price"}, "en")


def test_a_category_without_a_photo_gets_the_icon_of_what_it_is_or_the_plain_box():
    said = {"لابتوب": "Laptop", "اللابتوبات المستعملة": "Laptop", "Used laptops": "Laptop", "سَمّاعات": "Headphones", "كاميرات المراقبة": "Camera",
            "الهواتف الذكية": "Smartphone", "شاشات كمبيوتر": "Monitor", "كتب": "BookOpen"}
    # What a word alone would have guessed wrong, and what no icon says.
    plain = ("شنط لابتوب", "Laptop bags", "شاشات موبايل", "Phone screens", "سماعات طبية", "بويات", "دهانات وفرش", "Paint", "قطع غيار", "", "٣")
    assert {name: category_icon(name) for name in said} == said
    assert {category_icon(name) for name in plain} == {"Package"}
    tree = page(node("n_tile01", "category_tiles"))
    items = [{"id": P1, "name": n, "count": 2, "slug": None} for n in ("بويات", "فرش", "لابتوب")]
    tiles = doc(tree, {"blocks": {"n_tile01": {"items": items}}}).split('class="mz-cat-ic">')[1:]
    assert [render._ICON_MARKUP[icon] in tile.split("</svg>")[0] for icon, tile in zip(("Package", "Package", "Laptop"), tiles, strict=True)] == [True] * 3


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


def test_the_listing_writes_brands_and_categories_by_their_words_and_drops_empty_fields():
    # sf2 trial: "?q=&brand=4f0c…&min=&max=" read as noise.
    from app.activities.general.modules.inventory.storefront.catalog import facet_slug, listing_query
    assert facet_slug("Logitech") == "logitech" and facet_slug("HP ProBook") == "hp-probook"
    assert facet_slug("ماوس وكيبورد") == "ماوس-وكيبورد" and facet_slug("لابتوبَات") == "لابتوبات"
    q = listing_query({"brand": "Logitech", "cat": P2})
    assert (q.brand_keys, q.brands, q.categories, q.category_keys) == (["logitech"], [], [uuid.UUID(P2)], [])
    query = ListingQuery(brands=[uuid.UUID(BRAND)], categories=[uuid.UUID(P2)],
                         slugs={("brand", BRAND): "hp", ("cat", P2): "لابتوبات"})
    data = listing_data(query)
    data["facets"]["brands"][0]["slug"] = "hp"
    data["facets"]["categories"][0]["slug"] = "لابتوبات"
    html = doc(page(node("n_list01", "product_listing")), {"blocks": {"n_list01": data}, "product_page": True})
    assert 'href="?cat=%D9%84%D8%A7%D8%A8%D8%AA%D9%88%D8%A8%D8%A7%D8%AA&amp;brand=hp&amp;p=2"' in html
    assert 'name="brand" value="hp" checked' in html and 'value="%s"' % BRAND not in html
    assert 'class="mz-chip" href="?brand=hp"' in html and "noindex" in html


def few(count, **more):
    """A category's own list: `count` products at one price, all in stock, of one brand."""
    items = [card(str(uuid.uuid4()), f"سماعة {i}", "890.00") for i in range(count)]
    return {**listing_data(items=items), "total": count, "pages": 1, "scope": P2, "scope_name": "سماعات", "in_scope": count,
            "facets": {"brands": [{"id": BRAND, "name": "HP", "count": count}], "categories": [], "out_of_stock": False,
                       "price": {"min": "890", "max": "890", "currency": "EGP"}}, **more}


def listing(data, lang="ar"):
    html = doc(page(node("n_list01", "product_listing")), {"blocks": {"n_list01": data}, "product_page": True}, lang=lang)
    return html[html.index('<div class="mz-lst'):]


def test_a_list_offers_only_what_would_change_it():
    one = listing(few(1))
    assert 'class="mz-lst mz-lst-plain"' in one
    assert not [x for x in ("mz-lst-side", "mz-lst-sheet", "mz-lst-sort", "mz-lst-search", "mz-lst-tools", "mz-filters") if f'class="{x}"' in one]
    # Two products: they can be put in order, and there is still nothing to filter by.
    two = listing(few(2))
    assert 'class="mz-lst-sort"' in two and 'name="min"' not in two and 'class="mz-lst-side"' not in two
    assert 'aria-label="الترتيب"' in two and "إعادة ضبط" not in two
    # Each filter comes with the first product it could leave out.
    prices = {"min": "350", "max": "890", "currency": "EGP"}
    # 192.50 was suggested as 192, and typing it hid that product (29 Dec 2026).
    data = few(7)
    data["facets"]["price"] = {"min": "33.75", "max": "192.50", "currency": "EGP"}
    hints = listing(data)
    assert 'placeholder="33"' in hints and 'placeholder="193"' in hints
    for facet, name in (({"price": prices}, "min"), ({"out_of_stock": True}, "stock"), ({"brands": [{"id": BRAND, "name": "HP", "count": 1}]}, "brand")):
        data = few(2)
        data["facets"].update(facet)
        drawn = set(re.findall(r'name="(min|stock|brand)"', listing(data)))
        assert drawn == {name}, facet
    # One the visitor set stays, to be changed or taken off.
    assert 'name="max"' in listing(few(1, query=ListingQuery(price_max=900))) and 'name="stock"' in listing(few(1, query=ListingQuery(in_stock=True)))


def test_a_categorys_search_says_where_it_looks_and_comes_with_enough_products():
    assert 'class="mz-lst-search"' not in listing(few(7))
    assert 'placeholder="ابحث في سماعات"' in listing(few(8)) and 'placeholder="Search in Headphones"' in listing(few(8, scope_name="Headphones"), "en")
    assert 'value="ماوس"' in listing(few(7, query=ListingQuery(q="ماوس")))  # a search that was made can be changed
    assert 'placeholder="ابحث في المنتجات"' in listing({**listing_data(), "total": 2})  # the shop's page


def test_the_price_filter_names_the_currency_as_the_page_writes_it():
    data = listing_data()
    assert "<small>ج.م</small>" in listing(data) and "<small>EGP</small>" in listing(data, "en")


def test_all_products_under_a_category_is_outlined_on_the_pages_shops_already_have():
    from app.platform.site.simple.kit import node_id

    link = {"label": "كل المنتجات", "href": "/shop"}
    html = doc(page(node(node_id("category", "more/button"), "button", {"style": "secondary"}, link), node("n_other1", "button", {"style": "secondary"}, link)))
    assert re.findall(r'class="mz-button mz-button-(\w+)"', html) == ["ghost", "secondary"]


def test_only_what_cannot_be_bought_is_red():
    css = (Path(render.__file__).parent / "assets" / "shop.css").read_text()
    assert ".mz-av-order{color:var(--sf-muted)}" in css and ".mz-av-out{color:#B42318}" in css


def test_the_next_page_arrow_points_on_and_the_previous_one_back():
    data = {**listing_data(), "page": 2, "pages": 3}
    html = doc(page(node("n_list01", "product_listing")), {"blocks": {"n_list01": data}, "product_page": True})
    pager = html.split('<nav class="mz-pager-n"')[1].split("</nav>")[0]
    # Drawn for Arabic (on is left); the stylesheet mirrors both in English.
    left, right = "m15 18-6-6 6-6", "m9 18 6-6-6-6"
    assert right in pager.split('rel="prev"')[1].split("</a>")[0] and left in pager.split('rel="next"')[1].split("</a>")[0]
    assert "[dir=ltr] .mz-pg-step .mz-sf-ic{transform:scaleX(-1)}" in html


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
            "delivery": {"zones": 3, "from": "50.00", "free": True, "pickup": True, "pickup_address": "السويس",
                         "list": [{"name": "السويس", "fee": "50.00"}, {"name": "الإسماعيلية", "fee": "80.00"},
                                  {"name": "بورسعيد", "fee": "90.00"}]}}
    html = doc(page(node("n_detl01", "product_detail")), shop, route_kind="p")
    assert "<title>لابتوب HP i7-13645HX</title>" in html
    assert "<h1" in html and "<bdi>HP i7\u201113645HX</bdi>" in html
    way = html.split('<ol class="mz-crumbs mz-pd-crumbs">')[1].split("</ol>")[0]
    assert way.count("<li>") == 3 and "لابتوبات" in way and "13645HX" not in way  # its name is the heading; search engines get it all:
    assert '"position":4,"name":"لابتوب HP i7-13645HX"' in html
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
    assert "mz-cart-sf" in sf and "التوصيل من 50 ج.م، بتختار منطقتك في الخطوة الجاية" in sf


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
    # Another browser's number (or none at all) is neither repeated nor confirmed (sf5 trial).
    assert "طلبك وصلنا" not in other and "ORD-202612-9999" not in other and "تم استلام طلبك" not in other
    assert "لو طلبت من المحل، هنكلمك على رقمك نأكد الطلب." in other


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
    assert "مش متوفر دلوقتي" in html and '"availability":"https://schema.org/OutOfStock"' in html
    assert 'name="qty"' not in html and "اسأل عن التوفر على واتساب" in html


ZONE = {"id": "z1", "name": "داخل السويس", "name_en": "Inside Suez", "fee": "50.00", "free_above": None,
        "days_min": 1, "days_max": 2}


def _pdp(delivery, lang="ar", **extra):
    detail = {**card(P1, "ماوس", "265.00"), "gallery": [], "specs": [], "description": None, "category": None,
              "related": [], "currency": "EGP", **extra}
    shop = {"blocks": {"n_detl01": detail}, "product_page": True, "shop_path": "/shop", "category_path": "/category",
            "delivery": delivery}
    return doc(page(node("n_detl01", "product_detail")), shop, route_kind="p", lang=lang)


def test_the_product_page_names_one_zone_and_counts_several_in_plain_words():
    # sf2 trial: «التوصيل لمنطقة 1، بـ 50 ج.م» / "Delivery to 1 area".
    one = {"zones": 1, "from": "50.00", "pickup": True, "pickup_address": "شارع الجيش",
           "pickup_address_en": "El Geish St", "list": [ZONE]}
    ar = _pdp(one)
    assert "التوصيل داخل السويس بـ 50 ج.م" in ar and "يصلك خلال 1\u20132 أيام" in ar and "منطقة 1" not in ar
    en = _pdp(one, "en")
    assert "Delivery inside Suez for 50 EGP" in en and "Arrives in 1\u20132 days" in en and "El Geish St" in en
    three = {"zones": 3, "from": "40.00", "pickup": False, "list": [
        ZONE, {"name": "السويس الجديدة", "fee": "40.00"}, {"name": "العين السخنة", "fee": "120.00", "days_min": 2}]}
    ar = _pdp(three)
    assert "<summary>التوصيل لـ 3 مناطق، من 40 ج.م</summary>" in ar and "العين السخنة" in ar and "يصلك خلال يومين" in ar
    assert "<summary>Delivery to 3 areas, from 40 EGP</summary>" in _pdp(three, "en")
    two = {**three, "zones": 2, "list": three["list"][:2]}
    assert "التوصيل لمنطقتين، من 40 ج.م" in _pdp(two)
    from app.platform.site import shop_render as sr
    assert [sr.areas_text(n, "ar") for n in (1, 2, 3, 10, 11)] == [
        "لمنطقة واحدة", "لمنطقتين", "لـ 3 مناطق", "لـ 10 مناطق", "لـ 11 منطقة"]
    assert sr.to_zone("السويس", "ar") == "للسويس" and sr.to_zone("مدينتي", "ar") == "لـمدينتي"
    assert sr.to_zone("Suez", "en") == "to Suez"


def test_the_checkout_summary_shows_the_chosen_delivery_and_the_total_for_each_choice():
    # sf2 trial: the summary said 265 while «داخل السويس 50» was chosen; 315 only after placing.
    tree = page(node("n_chk001", "checkout"))
    delivery = {"zones": [{**ZONE, "charge": "50.00"}], "pickup": {"enabled": True, "address": "شارع الجيش",
                                                                   "address_en": "El Geish St"},
                "subtotal": "265.00", "currency": "EGP", "has_lines": True}
    checkout = {"post_base": "/cart/s/checkout/checkout", "ordered": None, "delivery": delivery,
                "summary": {"lines": [{"name": "Logitech B100", "qty": 1, "total": "265 EGP"}], "total": "265 EGP"}}
    html = doc(tree, checkout=checkout, lang="en")
    assert 'class="mz-dopt-0"' in html and 'class="mz-dopt-1"' in html
    assert "Delivery · Inside Suez" in html and "315 EGP" in html and "Pickup at the shop" in html
    assert re.search(r'mz-co-sum-opt-1">.*?Free.*?265 EGP', html)
    show = ".mz-checkout-sf:has(.mz-delivery .mz-dopt-1:checked) .mz-co-sum-opt.mz-co-sum-opt-1"
    hide = ".mz-checkout-sf:has(.mz-delivery input:checked) .mz-co-sum-opt"
    assert show + "{display:block}" in html and hide + "{display:none}" in html

    # The chosen block must win over the hide-all rule (a browser showed neither:
    # the hide rule's "input" gave it one more point).
    def specificity(sel):
        sel = sel.replace(":has(", " ").replace(")", " ")
        classes = len(re.findall(r"\.[\w-]+|:(?!has)[\w-]+", sel))
        types = len(re.findall(r"(?:^|\s)[a-z]+", sel))
        return (0, classes, types)
    assert specificity(show) > specificity(hide)
    ar = doc(tree, checkout=checkout)
    assert "التوصيل · داخل السويس" in ar and "315 ج.م" in ar and "يصلك خلال 1\u20132 أيام" in ar


def test_the_cart_names_its_one_zone_and_the_confirmation_names_it_in_english():
    cart = page(node("n_cart01", "cart"))
    sf = doc(cart, cart={"lines": [{"id": P1, "name": "x", "qty": 1, "unit": "265 EGP", "total": "265 EGP"}],
                         "total": "265 EGP", "set_base": "/cart/s/cart/set", "currency": "EGP",
                         "delivery_zone": {**ZONE, "charge": "50.00"}, "delivery_pickup": True, "delivery_choice": True},
             lang="en")
    assert "Delivery inside Suez for 50 EGP, or pick it up at the shop for free" in sf and "Arrives in 1\u20132 days" in sf
    tree = page(node("n_chk001", "checkout"))
    conf = {"number": "ORD-202612-4383", "lines": [], "subtotal": "265 EGP", "fee": "50 EGP", "total": "315 EGP",
            "delivery_type": "delivery", "zone_name": "داخل السويس", "zone_name_en": "Inside Suez"}
    done = doc(tree, checkout={"post_base": "/x", "ordered": "ORD-202612-4383", "confirmation": conf}, lang="en")
    assert "Delivery · <span dir=\"auto\">Inside Suez</span>" in done and "داخل السويس" not in done
    pickup = {**conf, "delivery_type": "pickup", "fee": None, "pickup_address": "El Geish St"}
    done = doc(tree, checkout={"post_base": "/x", "ordered": "ORD-202612-4383", "confirmation": pickup}, lang="en")
    assert "Pickup at the shop · El Geish St" in done


def test_an_order_with_no_delivery_set_is_agreed_with_the_shop_never_free():
    tree = page(node("n_chk0000001", "checkout"))
    conf = {"number": "ORD-2612-0002", "lines": [], "subtotal": "265 ج.م", "fee": None, "total": "265 ج.م", "delivery_type": "delivery"}

    def words(html):
        body = re.sub(r"<style.*?</style>", "", html.split("<body", 1)[1], flags=re.S)
        return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", body)))

    def done(lang="ar", **over):
        return words(doc(tree, checkout={"post_base": "/x", "ordered": "ORD-2612-0002", "confirmation": {**conf, **over}}, lang=lang))
    ar, en = done(), done("en")
    assert "التوصيل هنتفق عليه معاك" in ar and "الإجمالي من غير التوصيل 265 ج.م" in ar and "ونتفق على التوصيل ومصاريفه" in ar
    assert "Delivery We'll agree it with you" in en and "Total before delivery" in en
    assert "مجاني" not in ar and "Free" not in en
    # A zone that costs nothing, and pickup, still say so.
    assert "التوصيل · السويس مجاني" in done(zone_name="السويس") and "استلام من المحل مجاني" in done(delivery_type="pickup")

    summary = {"lines": [{"name": "HP", "qty": 1, "total": "265 ج.م"}], "total": "265 ج.م"}
    before = words(doc(tree, checkout={"post_base": "/x", "ordered": None, "summary": summary}))
    assert "التوصيل هنتفق عليه معاك الإجمالي من غير التوصيل 265 ج.م" in before


def test_a_confirmation_opened_again_says_the_order_was_cancelled_or_delivered():
    """sf8 follow-up: the confirmation address opened after the order closed said «طلبك وصلنا» above
    «حالة الطلب: ملغي». Cancelled says so and how to reach the shop (its WhatsApp, its phone when the
    chrome has one); delivered says so, in the shop's words when it renamed that stage."""
    tree = page(node("n_chk001", "checkout"))
    conf = {"number": "ORD-2612-0001", "lines": [], "subtotal": "265 EGP", "total": "265 EGP", "delivery_type": "pickup"}

    def confirm(stage, lang="ar", theme=THEME):
        """The confirmation block alone (the page's CSS names its classes too)."""
        html = doc(tree, checkout={"post_base": "/x", "ordered": "ORD-2612-0001", "confirmation": {**conf, "stage": stage}},
                   lang=lang, theme=theme)
        start = html.index('<div class="mz-form mz-checkout mz-checkout-done')
        depth = 0
        for m in re.finditer(r"<div\b|</div>", html[start:]):
            depth += 1 if m.group(0) == "<div" else -1
            if depth == 0:
                return html[start:start + m.end()]
        raise AssertionError("the confirmation block isn't closed")

    cancelled = {"name": "ملغي", "name_en": "Cancelled", "kind": "cancelled", "renamed": False}
    html = confirm(cancelled)
    assert "<h2>الطلب ده اتلغى</h2>" in html and "طلبك وصلنا" not in html and "mz-order-cancelled" in html
    assert "عندك سؤال عن الإلغاء؟ كلّمنا على واتساب." in html and "https://wa.me/201000000000?text=" in html
    assert "tel:" not in html and "mz-order-next" not in html
    en = confirm(cancelled, "en")
    assert "<h2>This order was cancelled</h2>" in en and "Questions about the cancellation? Message us on WhatsApp." in en
    # A phone in the chrome (a header icon here) adds a call button.
    phone = {**THEME, "header": {"icons": [*THEME["header"]["icons"], {"icon": "phone", "href": "tel:+201000000000"}]}}
    html = confirm(cancelled, theme=phone)
    assert "عندك سؤال عن الإلغاء؟ كلّمنا على واتساب أو اتصل بينا." in html
    assert 'href="tel:+201000000000"' in html and "اتصل بالمحل" in html
    only_phone = {"storefront": {"version": 1}, "footer": {"links": [{"label": "اتصل", "href": "tel:0100"}]}}
    html = confirm(cancelled, theme=only_phone)
    assert "عندك سؤال عن الإلغاء؟ اتصل بينا." in html and 'href="tel:0100"' in html and "wa.me" not in html
    html = confirm(cancelled, theme={"storefront": {"version": 1}})
    assert "عندك سؤال عن الإلغاء؟ كلّم المحل." in html and "mz-order-actions" not in html

    done = {"name": "مكتمل", "name_en": "Completed", "kind": "done", "renamed": False}
    assert "<h2>الطلب اتسلّم</h2>" in confirm(done) and "<h2>This order was delivered</h2>" in confirm(done, "en")
    assert "عندك سؤال عن الإلغاء" not in confirm(done)
    renamed = {"name": "اتسلم للعميل", "name_en": "Handed over", "kind": "done", "renamed": True}
    assert "<h2>اتسلم للعميل</h2>" in confirm(renamed) and "<h2>Handed over</h2>" in confirm(renamed, "en")
    # Every other stage keeps the received heading and what happens next.
    for kind in ("open", "active", "waiting"):
        html = confirm({"name": "مؤكد", "name_en": "Confirmed", "kind": kind, "renamed": True})
        assert "<h2>طلبك وصلنا</h2>" in html and "mz-order-next" in html and "mz-order-cancelled" not in html


def test_money_reads_the_same_way_in_both_languages():
    # sf2 trial: English pages printed "43200.00 EGP".
    from app.framework.storefront_values import money_display, money_value
    assert money_display(money_value("43200", "EGP"), "en") == "43,200 EGP"
    assert money_display(money_value("43200", "EGP"), "ar") == "43,200 ج.م"
    assert money_display(money_value("265.50", "EGP"), "en") == "265.50 EGP"


def _pd(lang="ar", shop=None, **extra):
    detail = {**card(P1, "شاشة بنكيو 24 بوصة IPS", "5255.00"), "gallery": [], "related": [], "currency": "EGP",
              "category": None, "description": None,
              "specs": [{"name": "مقاس الشاشة", "value": "24 in"}, {"name": "الدقة", "value": "1920 × 1080"}], **extra}
    data = {"blocks": {"n_detl01": detail}, "product_page": True, "delivery": None, **(shop or {})}
    return doc(page(node("n_detl01", "product_detail")), data, route_kind="p", lang=lang)


def test_buy_now_adds_and_goes_on_to_the_checkout_from_the_page_and_the_bar():
    # sf2 trial gap b.
    html = _pd()
    assert html.count('name="go" value="checkout"') == 2 and html.count('form="mz-buy-n_detl01"') >= 2
    assert "اشتري دلوقتي" in html and "Buy now" in _pd("en")
    assert 'name="go"' not in _pd(availability="out_of_stock")


def test_whatsapp_is_on_a_phones_product_page_once():
    # Repairs' list, 30 Dec: the header, the button and the bar under them, all on one screen.
    html = _pd()
    info, bar = html.split('<div class="mz-pd-bar">')
    assert 'mz-btn-wa mz-pd-wide' in info and 'mz-btn-wa mz-btn-icon' in bar and ' mz-own-wa' in html
    css = render.SHOP_CSS
    assert ".mz-pd-buy .mz-pd-wide,.mz-sf.mz-own-wa .mz-header-icon-whatsapp{display:none}" in css
    sold_out = _pd(availability="out_of_stock")  # its one is the question under the name
    assert "mz-has-buybar mz-own-wa" in sold_out and "mz-btn-wa mz-pd-wide" not in sold_out
    # A shop that keeps orders off WhatsApp on its product page still has the header's.
    off = doc(page(node("n_detl01", "product_detail", {"whatsapp": False})),
              {"blocks": {"n_detl01": {**card(P1, "x", "5.00"), "gallery": [], "related": [], "specs": []}}, "delivery": None}, route_kind="p")
    assert "mz-header-icon-whatsapp" in off and " mz-own-wa" not in off


def test_a_used_products_card_says_so_and_a_new_ones_says_nothing():
    html = doc(page(node("n_list01", "product_listing")),
               {"blocks": {"n_list01": listing_data(items=[card(P1, "HP", "30000.00", tag="مستعمل <b>"), card(P2, "Dell", "25000.00")])}})
    assert html.count("mz-pc-tag\"") == 1 and '<span class="mz-pc-tag" dir="auto">مستعمل &lt;b&gt;</span>' in html


def _home(tracks=True, lang="ar", **content):
    from app.platform.site.simple import kit
    theme = {**THEME, "footer": {"links": [{"label": "تتبع الصيانة", "href": "/track"}] if tracks else []}}
    hero = {**node("n_hero01", "shop_hero", content={"title": "دلتا", "primary_label": "تسوّق دلوقتي", "primary_href": "/shop",
                                                       "secondary_label": "اطلب على واتساب", "secondary_href": "https://wa.me/201000000000", **content}),
            "id": kit.node_id("home", "banner/hero")}
    html = doc(page(hero), theme=theme, lang=lang, is_home=True)
    return html.split('<div class="mz-hero-acts">')[1].split("</div>")[0]


def test_a_repair_shops_home_leads_to_following_a_device():
    # Homes the wizard built before that button wrote WhatsApp there; WhatsApp is in every screen's header.
    assert 'href="/site/s/track">تتبع جهازك</a>' in _home() and "wa.me" not in _home()
    assert 'href="/site/s/track?lang=en">Track your device</a>' in _home(lang="en") or ">Track your device</a>" in _home(lang="en")
    assert "wa.me" in _home(tracks=False) and "/track" not in _home(tracks=False)
    assert "wa.me" in _home(secondary_label="كلّمني أنا") and "/track" not in _home(secondary_label="كلّمني أنا")  # the owner's own button


def test_the_description_that_only_repeats_the_specs_is_left_out():
    # sf2 trial: «الوصف» said "24 in · IPS · 1920 × 1080" under the specs table that says it.
    assert 'class="mz-pd-sec mz-pd-desc"' not in _pd(description="24 in · IPS · 1920 × 1080")
    assert 'class="mz-pd-sec mz-pd-desc"' in _pd(description="24 in · IPS · مثالية للألعاب")
    from app.platform.site.shop_render import repeats_specs
    assert not repeats_specs("أي حاجة", "x", [])


def test_warranty_and_returns_lines_with_the_policies_link():
    # sf2 trial gap c: hidden when empty; the product's own warranty wins; English when written.
    promises = {"warranty": "ضمان سنة من الوكيل", "warranty_en": "1-year agent warranty",
                "returns": "استرجاع خلال 14 يوم", "returns_en": None}
    shop = {"promises": promises, "policies_href": "/policies"}
    ar = _pd(shop=shop)
    assert "ضمان سنة من الوكيل" in ar and "استرجاع خلال 14 يوم" in ar
    assert '<a class="mz-lnk" href="/site/s/policies">السياسات</a>' in ar
    en = _pd("en", shop=shop)
    assert "1-year agent warranty" in en and "استرجاع خلال 14 يوم" in en and ">Policies</a>" in en
    assert ar.count('href="/site/s/policies">السياسات</a>') == 2  # warranty and returns (sf3 trial)
    # sf3 trial: the product's own warranty shows beside the shop's, not instead of it.
    own = _pd(warranty="ضمان سنة", shop={**shop, "promises": {**promises, "warranty": "ضمان مكتوب على الفاتورة"}})
    assert re.search(r"ضمان سنة <a[^>]*>السياسات</a>.*ضمان مكتوب على الفاتورة <a[^>]*>السياسات</a>.*"
                     r"استرجاع خلال 14 يوم <a[^>]*>السياسات</a>", own, re.S)
    assert own.count("ضمان سنة") == 1
    same = _pd(warranty="ضمان سنة من الوكيل", shop=shop)
    assert same.count(">ضمان سنة من الوكيل") == 1  # the same line once
    assert "السياسات" not in _pd(warranty="ضمان سنة", shop={"promises": promises})  # no policies page: no link
    assert 'class="mz-pd-box"' not in _pd()


def test_the_share_button_and_the_runtime_s_share_module():
    # sf2 trial gap d: the phone's share sheet or the link copied; a plain menu without script.
    # The script is the runtime's share module, a file on the site's host, never inline (ADR-021 D10).
    from app.platform.site.runtime_files import module_url
    html = _pd()
    assert 'data-mz-share="https://shop.example/site/s/product/' in html and 'data-mz-copied="اتنسخ الرابط"' in html
    assert '<details class="mz-share" data-mz-runtime="share">' in html
    # Every <script> is a runtime file from the site's host or a JSON data block.
    code = [tag for tag in re.findall(r"<script[^>]*>", html) if tag != '<script type="application/ld+json">']
    assert code == [f'<script type="module" src="{module_url("core")}">']
    assert f'<link rel="modulepreload" href="{module_url("share")}">' in html
    assert "https://wa.me/?text=https%3A%2F%2Fshop.example" in html and 'readonly dir="ltr"' in html
    plain = doc(page(node("n_head01", "heading", {"level": 1}, {"text": "مرحبا"})), None)
    assert "<script" not in plain and "modulepreload" not in plain


def test_the_phone_gallery_and_header_search_fit():
    # sf2 trial: a sliver of the next photo; «ابحـ» in a 90px search box.
    assert ".mz-pd-track figure{position:relative;flex:0 0 100%;min-width:0;" in render.SHOP_CSS
    css = (Path(render.__file__).parent / "assets" / "storefront.css").read_text()
    assert ".mz-sf .mz-header-search{order:9;flex:1 1 100%;" in css
    assert ".mz-sf .mz-header-rich .mz-header-main{min-height:60px;padding:8px 16px;gap:8px;flex-wrap:wrap}" in css


ONE_ZONE = {"zones": 1, "from": "50.00", "pickup": True, "pickup_address": "شارع الجيش",
            "pickup_address_en": "El Geish St", "list": [ZONE]}


def test_a_product_sold_without_stock_promises_its_own_window():
    # sf3 trial: «متاح بالطلب» items showed the zone's in-stock «يصلك خلال 1–2 يوم» while the shop
    # needs 2–4 or 2–5 days for them. The window is the preparation time plus the zone's days.
    lead = {"days_min": 1, "days_max": 2}
    ar = _pdp(ONE_ZONE, lead=lead)
    assert "يصلك خلال 2\u20134 أيام" in ar and "1\u20132 أيام" not in ar.split("يصلك خلال 2")[0]
    assert "جاهز للاستلام خلال 1\u20132 أيام" in ar
    en = _pdp(ONE_ZONE, "en", lead=lead)
    assert "Arrives in 2\u20134 days" in en and "Ready to pick up in 1\u20132 days" in en
    # Several zones: each one's window in the list.
    two = {"zones": 2, "from": "40.00", "pickup": False,
           "list": [ZONE, {**ZONE, "name": "العين السخنة", "name_en": "Ain Sokhna", "fee": "40.00", "days_min": 2, "days_max": 3}]}
    many = _pdp(two, lead={"days_min": 1, "days_max": 3})
    assert "يصلك خلال 2\u20135 أيام" in many and "يصلك خلال 3\u20136 أيام" in many
    # In stock: the zone's own days, no pickup line.
    plain = _pdp(ONE_ZONE)
    assert "يصلك خلال 1\u20132 أيام" in plain and "جاهز للاستلام" not in plain


def test_without_a_preparation_time_no_day_is_promised():
    unknown = {"unknown": True}
    ar = _pdp(ONE_ZONE, lead=unknown)
    assert "يصلك" not in ar and "ميعاد التوصيل بنأكده معاك في التليفون" in ar
    assert "ميعاد الاستلام بنأكده معاك في التليفون" in ar
    en = _pdp(ONE_ZONE, "en", lead=unknown)
    assert "Arrives" not in en and "We confirm the delivery date with you by phone" in en


def test_the_cart_line_keeps_its_days_on_their_own_line():
    # sf3 trial: "…pick it up at the shop for freeArrives in 1–2 days" / «مجانًايصلك».
    from app.platform.site.render import SHOP_CSS
    from app.platform.site.shop_render import cart_summary
    cart = {"delivery_zone": {**ZONE, "charge": "50.00", "days_min": 2, "days_max": 4}, "delivery_pickup": True}
    line = cart_summary(cart, "en")
    assert "for free<small>Arrives in 2\u20134 days</small>" in line
    assert ".mz-cart-delivery small{display:block;" in SHOP_CSS
    phone = cart_summary({"delivery_zone": {**ZONE, "charge": "50.00", "days_min": None, "days_max": None,
                                            "by_phone": True}}, "ar")
    assert "<small>ميعاد التوصيل بنأكده معاك في التليفون</small>" in phone and "يصلك" not in phone


def test_the_checkout_summary_shows_the_window_and_when_pickup_is_ready():
    tree = page(node("n_chk001", "checkout"))
    delivery = {"zones": [{**ZONE, "charge": "50.00", "days_min": 2, "days_max": 4}],
                "pickup": {"enabled": True, "address": "شارع الجيش", "address_en": "El Geish St"},
                "lead": {"days_min": 1, "days_max": 2}, "subtotal": "265.00", "currency": "EGP", "has_lines": True}
    checkout = {"post_base": "/cart/s/checkout/checkout", "ordered": None, "delivery": delivery,
                "summary": {"lines": [{"name": "Logitech B100", "qty": 1, "total": "265 EGP"}], "total": "265 EGP"}}
    ar = doc(tree, checkout=checkout)
    assert re.search(r"mz-co-sum-opt-0\">.*?يصلك خلال 2\u20134 أيام", ar)
    assert re.search(r"mz-co-sum-opt-1\">.*?جاهز للاستلام خلال 1\u20132 أيام", ar)
    # The delivery radio reads the same window (render._delivery_choices prints the zone's days).
    assert re.search(r'class="mz-dopt-0".*?يصلك خلال 2\u20134 أيام', ar, re.S)
    assert re.search(r'class="mz-dopt-1".*?شارع الجيش · جاهز للاستلام خلال 1\u20132 أيام', ar, re.S)
    # No preparation time set: no day anywhere, the phone line instead.
    phone = {**delivery, "zones": [{**ZONE, "charge": "50.00", "days_min": None, "days_max": None, "by_phone": True}],
             "lead": {"unknown": True}}
    ar = doc(tree, checkout={**checkout, "delivery": phone})
    assert "يصلك" not in ar and "جاهز للاستلام" not in ar
    assert re.search(r'class="mz-dopt-0".*?ميعاد التوصيل بنأكده معاك في التليفون', ar, re.S)
    assert re.search(r'class="mz-dopt-1".*?ميعاد الاستلام بنأكده معاك في التليفون', ar, re.S)


def test_days_read_the_way_allwirya_writes_them():
    # sf3 trial: «1–2 أيام» (not «1–2 يوم»), the number agreeing for single values; "1–2 days".
    from app.platform.site.delivery import days_text
    ar = {(1, 2): "يصلك خلال 1\u20132 أيام", (2, 4): "يصلك خلال 2\u20134 أيام", (10, 14): "يصلك خلال 10\u201314 يوم",
          (1, 1): "يصلك خلال يوم", (2, 2): "يصلك خلال يومين", (3, 3): "يصلك خلال 3 أيام", (11, 11): "يصلك خلال 11 يوم",
          (0, 0): "يصلك في نفس اليوم", (0, 1): "يصلك في نفس اليوم أو تاني يوم", (None, None): ""}
    for (lo, hi), want in ar.items():
        assert days_text(lo, hi, "ar") == want, (lo, hi)
    en = {(1, 2): "Arrives in 1\u20132 days", (1, 1): "Arrives in 1 day", (3, 3): "Arrives in 3 days"}
    for (lo, hi), want in en.items():
        assert days_text(lo, hi, "en") == want, (lo, hi)


def test_the_window_rules():
    from app.platform.site.delivery import pickup_days_text, with_lead
    from app.activities.general.modules.inventory.storefront.stock import lead_of, longest
    z = {"id": "z", "days_min": 1, "days_max": 2}
    assert with_lead(z, None) is z
    assert (with_lead(z, {"days_min": 1, "days_max": 3})["days_min"], with_lead(z, {"days_min": 1, "days_max": 3})["days_max"]) == (2, 5)
    assert with_lead({"id": "z", "days_min": None, "days_max": None}, {"days_min": 1, "days_max": 3})["days_min"] is None
    assert with_lead(z, {"unknown": True}) == {"id": "z", "days_min": None, "days_max": None, "by_phone": True}
    assert pickup_days_text({"days_min": 0, "days_max": 0}, "ar") == ""
    # One line: from stock, or the product's time, or unknown.
    assert lead_of(5, 2, None, None) is None
    assert lead_of(None, 1, 1, 3) == {"days_min": 1, "days_max": 3}
    assert lead_of(1, 2, 2, None) == {"days_min": 2, "days_max": 2}  # counted below the quantity
    assert lead_of(0, 1, None, None) == {"unknown": True}
    # An order: its slowest line; unknown wins.
    assert longest([None, {"days_min": 1, "days_max": 2}, {"days_min": 2, "days_max": 3}]) == {"days_min": 2, "days_max": 3}
    assert longest([{"days_min": 1, "days_max": 2}, {"unknown": True}]) == {"unknown": True}
    assert longest([None, None]) is None


# ── sf6 trial: delivery dates, pickup readiness ─────────────────────────────────────────────

CAL = {"today": "2026-12-25", "closed": []}  # a Friday


def test_delivery_dates_the_way_allwirya_shows_them():
    # «يصلك بين الأحد، 27 ديسمبر والأربعاء، 30 ديسمبر», calendar days from today in Cairo.
    from app.platform.site.delivery import zone_days_text
    z = {**ZONE, "days_min": 2, "days_max": 5, "calendar": CAL}
    assert zone_days_text(z, "ar") == "يصلك بين الأحد، 27 ديسمبر والأربعاء، 30 ديسمبر"
    assert zone_days_text(z, "en") == "Arrives Sunday 27 December \u2013 Wednesday 30 December"
    one = {**z, "days_min": 2, "days_max": 2}
    assert zone_days_text(one, "ar") == "يصلك الأحد، 27 ديسمبر" and zone_days_text(one, "en") == "Arrives Sunday 27 December"
    today = {**z, "days_min": 0, "days_max": 0}
    assert zone_days_text(today, "ar") == "يصلك النهارده" and zone_days_text(today, "en") == "Arrives today"
    # Where space is short (the cart line): the day count, the dates in brief.
    assert zone_days_text(z, "ar", short=True) == "يصلك خلال 2\u20135 أيام (27\u201330 ديسمبر)"
    assert zone_days_text(z, "en", short=True) == "Arrives in 2\u20135 days (27\u201330 Dec)"
    # Across a month and a year.
    late = {**z, "days_min": 1, "days_max": 3, "calendar": {"today": "2026-12-30", "closed": []}}
    assert zone_days_text(late, "ar") == "يصلك بين الخميس، 31 ديسمبر والسبت، 2 يناير"
    assert zone_days_text(late, "ar", short=True) == "يصلك خلال 1\u20133 أيام (31 ديسمبر \u2013 2 يناير)"
    assert zone_days_text(late, "en", short=True) == "Arrives in 1\u20133 days (31 Dec \u2013 2 Jan)"
    # No calendar (an older caller): the days as before. Phone: no date at all.
    assert zone_days_text({**ZONE}, "ar") == "يصلك خلال 1\u20132 أيام"
    assert zone_days_text({**z, "by_phone": True, "days_min": None, "days_max": None}, "ar").startswith("ميعاد التوصيل")


def test_the_days_the_shop_does_not_deliver_are_skipped():
    from datetime import date
    from app.platform.site.delivery import open_day, zone_days_text
    fri = date(2026, 12, 25)
    assert open_day(fri, 0, ["fri"]) == date(2026, 12, 26)           # closed today: the next open day
    assert open_day(fri, 2, ["fri", "sat"]) == date(2026, 12, 28)    # Sun 27 is the 1st, Mon 28 the 2nd
    assert open_day(date(2026, 12, 24), 1, ["fri"]) == date(2026, 12, 26)
    every_day = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    assert open_day(fri, 3, every_day) == date(2026, 12, 28)          # nothing open: read as nothing closed
    z = {**ZONE, "days_min": 1, "days_max": 2, "calendar": {"today": "2026-12-24", "closed": ["fri"]}}
    assert zone_days_text(z, "ar") == "يصلك بين السبت، 26 ديسمبر والأحد، 27 ديسمبر"
    # The short form counts the calendar days the dates are away.
    assert zone_days_text(z, "ar", short=True) == "يصلك خلال 2\u20133 أيام (26\u201327 ديسمبر)"


def test_the_product_page_cart_and_checkout_print_the_dates():
    lead = {"days_min": 1, "days_max": 2}
    one = {**ONE_ZONE, "list": [{**ZONE, "calendar": CAL}]}
    ar = _pdp(one, lead=lead)
    assert "يصلك بين الأحد، 27 ديسمبر والثلاثاء، 29 ديسمبر" in ar          # 1–2 + 1–2 = 2–4 days
    assert "جاهز للاستلام خلال 1\u20132 أيام" in ar
    en = _pdp(one, "en", lead=lead)
    assert "Arrives Sunday 27 December \u2013 Tuesday 29 December" in en
    from app.platform.site.shop_render import cart_summary
    line = cart_summary({"delivery_zone": {**ZONE, "charge": "50.00", "days_min": 2, "days_max": 4, "calendar": CAL},
                         "delivery_pickup": True}, "ar")
    assert "<small>يصلك خلال 2\u20134 أيام (27\u201329 ديسمبر)</small>" in line
    tree = page(node("n_chk001", "checkout"))
    delivery = {"zones": [{**ZONE, "charge": "50.00", "days_min": 2, "days_max": 4, "calendar": CAL}],
                "pickup": {"enabled": True, "address": "شارع الجيش", "address_en": None, "show_ready": True},
                "lead": lead, "subtotal": "265.00", "currency": "EGP", "has_lines": True}
    checkout = {"post_base": "/cart/s/checkout/checkout", "ordered": None, "delivery": delivery,
                "summary": {"lines": [{"name": "Logitech B100", "qty": 1, "total": "265 EGP"}], "total": "265 EGP"}}
    html = doc(tree, checkout=checkout)
    assert re.search(r'class="mz-dopt-0".*?يصلك بين الأحد، 27 ديسمبر والثلاثاء، 29 ديسمبر', html, re.S)
    assert re.search(r"mz-co-sum-opt-0\">.*?يصلك بين الأحد، 27 ديسمبر", html)


def test_pickup_without_a_readiness_time_when_the_owner_says_so():
    # sf6 trial: allwirya.live promises no readiness time: «نبلغك عندما يكون طلبك جاهزًا».
    from app.platform.site.delivery import pickup_days_text
    off = {"show_ready": False}
    assert pickup_days_text({"days_min": 1, "days_max": 3}, "ar", off) == "هنبلغك لما طلبك يجهز"
    assert pickup_days_text(None, "en", off) == "We'll tell you when it's ready"
    assert pickup_days_text({"unknown": True}, "ar", off) == "هنبلغك لما طلبك يجهز"
    assert pickup_days_text({"days_min": 1, "days_max": 3}, "ar", {"show_ready": True}) == "جاهز للاستلام خلال 1\u20133 أيام"
    assert pickup_days_text({"days_min": 1, "days_max": 3}, "ar") == "جاهز للاستلام خلال 1\u20133 أيام"  # absent: on
    lead = {"days_min": 1, "days_max": 3}
    ar = _pdp({**ONE_ZONE, "pickup_show_ready": False}, lead=lead)
    assert "هنبلغك لما طلبك يجهز" in ar and "جاهز للاستلام" not in ar
    tree = page(node("n_chk001", "checkout"))
    delivery = {"zones": [{**ZONE, "charge": "50.00"}], "lead": lead, "subtotal": "265.00", "currency": "EGP",
                "has_lines": True, "pickup": {"enabled": True, "address": "شارع الجيش", "address_en": None, "show_ready": False}}
    html = doc(tree, checkout={"post_base": "/x", "ordered": None, "delivery": delivery,
                               "summary": {"lines": [{"name": "x", "qty": 1, "total": "265 EGP"}], "total": "265 EGP"}})
    assert re.search(r'class="mz-dopt-1".*?شارع الجيش · هنبلغك لما طلبك يجهز', html, re.S)
    assert re.search(r"mz-co-sum-opt-1\">.*?هنبلغك لما طلبك يجهز", html) and "جاهز للاستلام" not in html


def test_the_product_page_says_the_day_count_under_the_dates():
    # sf8 trial: allwirya.live shows «يصلك خلال 2–5 أيام» under «يصلك بين الأحد، 27 ديسمبر والأربعاء، 30
    # ديسمبر»; ours showed the dates alone. Both, dates first, each its own muted line.
    lead = {"days_min": 1, "days_max": 3}            # 1–3 to get ready + 1–2 on the road = 2–5
    one = {**ONE_ZONE, "list": [{**ZONE, "calendar": CAL}]}
    ar = _pdp(one, lead=lead)
    assert ("<small>يصلك بين الأحد، 27 ديسمبر والأربعاء، 30 ديسمبر</small>"
            '<small class="mz-pd-days">يصلك خلال 2\u20135 أيام</small>') in ar
    en = _pdp(one, "en", lead=lead)
    assert ("<small>Arrives Sunday 27 December \u2013 Wednesday 30 December</small>"
            '<small class="mz-pd-days">Arrives in 2\u20135 days</small>') in en
    # In stock: the zone's own 1–2 days.
    assert '<small class="mz-pd-days">يصلك خلال 1\u20132 أيام</small>' in _pdp(one)
    # Counted in calendar days to the dates, as the cart's line counts them (Friday off: Sat–Sun).
    closed = {**ONE_ZONE, "list": [{**ZONE, "calendar": {"today": "2026-12-24", "closed": ["fri"]}}]}
    assert '<small class="mz-pd-days">يصلك خلال 2\u20133 أيام</small>' in _pdp(closed)
    # Several zones: each its dates, then its count.
    two = {"zones": 2, "from": "30.00", "pickup": False,
           "list": [{**ZONE, "calendar": CAL}, {**ZONE, "id": "z2", "name": "الإسماعيلية", "fee": "80.00",
                                                 "days_min": 2, "days_max": 3, "calendar": CAL}]}
    html = _pdp(two)
    assert '<small class="mz-pd-days" dir="auto">يصلك خلال 1\u20132 أيام</small>' in html
    assert '<small class="mz-pd-days" dir="auto">يصلك خلال 2\u20133 أيام</small>' in html


def test_no_count_where_it_would_repeat_or_promise_a_day():
    from app.platform.site.delivery import zone_count_text
    # The date confirmed by phone: unchanged, no day promised.
    lead = {"unknown": True}
    html = _pdp({**ONE_ZONE, "list": [{**ZONE, "calendar": CAL}]}, lead=lead)
    assert "ميعاد التوصيل" in html and "mz-pd-days" not in html
    # No calendar: the line is the count already. Today: «يصلك النهارده» says it.
    assert "mz-pd-days" not in _pdp(ONE_ZONE)
    assert zone_count_text({**ZONE, "days_min": 0, "days_max": 0, "calendar": CAL}, "ar") == ""
    assert zone_count_text({**ZONE, "days_min": 0, "days_max": 1, "calendar": CAL}, "ar") == "يصلك في نفس اليوم أو تاني يوم"
    # The cart's short line reads the same count.
    from app.platform.site.delivery import zone_days_text
    assert zone_days_text({**ZONE, "days_min": 2, "days_max": 5, "calendar": CAL}, "ar", short=True) == \
        "يصلك خلال 2\u20135 أيام (27\u201330 ديسمبر)"
    # The gallery's own counter keeps its class (`.mz-pd-count`, the badge on the photo).
    two_photos = [{"src": "/uploads/a.png", "alt": "a"}, {"src": "/uploads/b.png", "alt": "b"}]
    html = _pdp({**ONE_ZONE, "list": [{**ZONE, "calendar": CAL}]}, gallery=two_photos)
    assert '<span class="mz-pd-count"><bdi>1 / 2</bdi></span>' in html
