"""The "store from data" kit (ADR-017 D2): fixed first-party page trees and site settings.

Pure functions only. Given the owner's answers and a few facts read from the workspace
(which modules are active, which categories are on the site), they return the pages and
the header, footer and colours the kit would write. Nothing here reads the database or the
request, so the same answers and the same data always produce byte-identical output: a node
id is `n_` + the first 16 hex characters of sha256("simple-v1|<role>|<path>").

Every tree uses only shapes the backend already validates (fixed, list and route card plans,
the v2 category repeat, the v2 route bindings and the bilingual Studio presets). The caller
still validates every tree and the settings before any write (ADR-017 D4, build order 3-4).
"""
from __future__ import annotations

import hashlib
import html
import json
from copy import deepcopy

from app.framework.manifest import (PAGE_BINDINGS_ROUTE_SCHEMA, PAGE_CARD_SCHEMA,
                                    PAGE_REPEAT_CATEGORY_SCHEMA)

KIT = "mizan.store-from-data"
KIT_VERSION = 2
ID_SEED = "simple-v1"
# Every role the kit knows, in the order pages are listed and written.
ROLES = ("home", "shop", "product", "category", "cart", "checkout", "contact", "services",
         "track", "account", "policies")
PRODUCT_ROLES = ("shop", "product", "category", "cart", "checkout")
HOME_CATEGORY_TILES = 6
BAR_CATEGORY_LINKS = 12
LINK_LABEL_MAX = 40
FOOTER_LINE_MAX = 120

# The Studio's bilingual presets (nativePresets.ts `both(...)`), copied exactly so a kit page
# reads like a page built in the Studio. test_simple_kit_preset_parity.py parses the TS and
# fails when the two copies drift.
PRESETS = {
    "cart": {
        "en": {"title": "Shopping cart", "empty_message": "Your cart is empty.", "qty_label": "Quantity",
               "update_label": "Update", "remove_label": "Remove", "total_label": "Total"},
        "ar": {"title": "سلة التسوق", "empty_message": "السلة فارغة.", "qty_label": "الكمية",
               "update_label": "تحديث", "remove_label": "إزالة", "total_label": "الإجمالي"}},
    "checkout": {
        "en": {"title": "Checkout", "name_label": "Name", "phone_label": "Phone", "address_label": "Address",
               "notes_label": "Notes", "submit_label": "Place order",
               "success_message": "Thank you! We will call you to confirm your order.", "order_label": "Order number"},
        "ar": {"title": "إتمام الطلب", "name_label": "الاسم", "phone_label": "رقم الهاتف", "address_label": "العنوان",
               "notes_label": "ملاحظات", "submit_label": "تأكيد الطلب",
               "success_message": "تم استلام طلبك بنجاح! سنتصل بك لتأكيد الطلب.", "order_label": "رقم الطلب"}},
    "maintenance_track": {
        "en": {"title": "Track your repair", "code_label": "Tracking code", "phone_label": "Phone",
               "submit_label": "Track my device",
               "not_found_text": "We could not find a repair for that code and phone number. Check both and try again."},
        "ar": {"title": "تتبع الصيانة", "code_label": "كود التتبع", "phone_label": "رقم الهاتف",
               "submit_label": "تتبع جهازي",
               "not_found_text": "لم نجد طلبًا بهذا الكود ورقم الهاتف. راجع البيانات وحاول مرة أخرى."}},
    "account": {
        "en": {"title": "Your account", "phone_label": "Phone number", "send_label": "Send me a code",
               "code_label": "The code", "verify_label": "Verify", "signed_in_message": "You are signed in.",
               "signout_label": "Sign out", "error_text": "That code is not right. Try again."},
        "ar": {"title": "حسابك", "phone_label": "رقم الهاتف", "send_label": "أرسل لي الكود", "code_label": "الكود",
               "verify_label": "تأكيد", "signed_in_message": "تم تسجيل دخولك.", "signout_label": "تسجيل الخروج",
               "error_text": "الكود غير صحيح. حاول مرة أخرى."}},
    "service_request": {
        "en": {"title": "Request a service", "intro": "Tell us what you need and we will call you.",
               "name_label": "Your name", "phone_label": "Phone number", "service_label": "Service",
               "note_label": "What do you need?", "submit_label": "Send request",
               "success_message": "Thank you. We will contact you soon.",
               "empty_message": "No services are available to request yet."},
        "ar": {"title": "اطلب خدمة", "intro": "أخبرنا بما تحتاجه وسنتصل بك.", "name_label": "الاسم",
               "phone_label": "رقم الهاتف", "service_label": "الخدمة", "note_label": "ما الذي تحتاجه؟",
               "submit_label": "إرسال الطلب", "success_message": "شكرًا لك. سنتواصل معك قريبًا.",
               "empty_message": "لا توجد خدمات متاحة للطلب حاليًا."}},
    "services_catalog": {
        "en": {"title": "Our services", "empty_message": "No services are listed yet.",
               "starting_price_label": "Starting from"},
        "ar": {"title": "خدماتنا", "empty_message": "لا توجد خدمات متاحة حاليًا.", "starting_price_label": "يبدأ من"}},
    "account_wishlist": {
        "en": {"title": "Saved items", "empty_text": "You have not saved anything yet.",
               "signin_text": "Sign in to see your saved items.", "remove_label": "Remove"},
        "ar": {"title": "محفوظاتي", "empty_text": "لم تحفظ أي شيء بعد.", "signin_text": "سجّل الدخول لترى ما حفظته.",
               "remove_label": "إزالة"}},
    "account_orders": {
        "en": {"title": "Your orders", "empty_text": "You have not placed an order yet.",
               "signin_text": "Sign in to see your orders.", "status_pending": "Pending",
               "status_confirmed": "Confirmed", "status_preparing": "Preparing",
               "status_out_for_delivery": "Out for delivery", "status_completed": "Completed",
               "status_cancelled": "Cancelled"},
        "ar": {"title": "طلباتي", "empty_text": "لم تطلب أي شيء بعد.", "signin_text": "سجّل الدخول لترى طلباتك.",
               "status_pending": "جديد", "status_confirmed": "مؤكد", "status_preparing": "قيد التجهيز",
               "status_out_for_delivery": "في الطريق", "status_completed": "مكتمل", "status_cancelled": "ملغي"}},
    "account_addresses": {
        "en": {"title": "Your addresses", "empty_text": "You have not saved an address yet.", "label_label": "Label",
               "name_label": "Recipient name", "phone_label": "Phone", "address_label": "Address",
               "save_label": "Save address", "delete_label": "Delete", "default_label": "Make default",
               "default_badge": "Default", "saved_text": "Saved.", "error_text": "Check the name, phone and address.",
               "full_text": "You can save up to ten addresses.", "signin_text": "Sign in to see your addresses."},
        "ar": {"title": "دفتر العناوين", "empty_text": "لم تحفظ أي عنوان بعد.", "label_label": "اسم العنوان",
               "name_label": "اسم المستلم", "phone_label": "رقم الهاتف", "address_label": "العنوان",
               "save_label": "حفظ العنوان", "delete_label": "حذف", "default_label": "اجعله الافتراضي",
               "default_badge": "افتراضي", "saved_text": "تم الحفظ.", "error_text": "راجع الاسم ورقم الهاتف والعنوان.",
               "full_text": "يمكنك حفظ عشرة عناوين كحد أقصى.", "signin_text": "سجّل الدخول لترى عناوينك."}},
    # The contact_form preset: a heading, one line and the form, in that order. The heading and
    # the line are ordinary heading and text blocks; their keys here only tell them apart.
    "contact_heading": {"en": {"text": "We would love to hear from you."}, "ar": {"text": "يسعدنا أن نسمع منك."}},
    "contact_text": {
        "en": {"html": "<p>Visitors send a message through this form; you read every message in the Website tab.</p>"},
        "ar": {"html": "<p>يرسل الزوار رسائلهم من هذا النموذج، وتقرأ كل رسالة في تاب الموقع.</p>"}},
    "form": {
        "en": {"title": "Contact us", "name_label": "Name", "email_label": "Email", "phone_label": "Phone",
               "message_label": "Message", "submit_label": "Send",
               "success_message": "Thank you! We will get back to you soon."},
        "ar": {"title": "تواصل معنا", "name_label": "الاسم", "email_label": "البريد الإلكتروني",
               "phone_label": "رقم الموبايل", "message_label": "الرسالة", "submit_label": "إرسال",
               "success_message": "شكرًا لك. سنتواصل معك قريبًا."}},
}

# The kit's own words. Every entry exists in both languages, so a fresh site has no gaps.
COPY = {
    "title_home": ("الرئيسية", "Home"),
    "title_shop": ("المتجر", "Shop"),
    "title_product": ("المنتج", "Product"),
    "title_category": ("القسم", "Category"),
    "title_cart": ("السلة", "Cart"),
    "title_checkout": ("إتمام الطلب", "Checkout"),
    "title_contact": ("تواصل معنا", "Contact us"),
    "title_track": ("تتبع الصيانة", "Track a repair"),
    "title_account": ("حسابي", "My account"),
    "title_policies": ("السياسات", "Policies"),
    "shop_now": ("تسوّق دلوقتي", "Shop now"),
    "see_services": ("شوف خدماتنا", "See our services"),
    "categories": ("الأقسام", "Categories"),
    "browse": ("تصفّح", "Browse"),
    "from_products": ("من منتجاتنا", "From our products"),
    "all_products": ("كل المنتجات", "All products"),
    "request_service": ("اطلب خدمة", "Request a service"),
    "contact_band_title": ("عندك سؤال؟", "Have a question?"),
    "contact_band_text": ("كلمنا أو ابعتلنا رسالة، وهنرد عليك.", "Call us or send a message and we will get back to you."),
    "contact_us": ("تواصل معنا", "Contact us"),
    "shop_intro": ("كل منتجاتنا في مكان واحد.", "All our products in one place."),
    "shop_empty": ("مفيش منتجات معروضة دلوقتي.", "No products are listed right now."),
    "product_name": ("اسم المنتج", "Product name"),
    "product_price": ("السعر", "Price"),
    "product_image": ("صورة المنتج", "Product photo"),
    "product_description": ("وصف المنتج", "Product description"),
    "product_availability": ("متوفر", "In stock"),
    "back_to_shop": ("كل المنتجات", "All products"),
    "shop_by_category": ("تسوّق بالفئة", "Shop by category"),
    "contact_intro": ("ابعتلنا رسالة من النموذج ده وهنرد عليك.", "Send us a message with this form and we will reply."),
    "whatsapp_line": ("واتساب: {number}", "WhatsApp: {number}"),
    "nav_home": ("الرئيسية", "Home"),
    "nav_shop": ("المتجر", "Shop"),
    "nav_contact": ("تواصل معنا", "Contact"),
    "nav_policies": ("السياسات", "Policies"),
    "nav_track": ("تتبع الصيانة", "Track a repair"),
    # The storefront chrome (ADR-020): the header search and the trust strip. Every promise is
    # one the site keeps by construction (the checkout is cash on delivery, the number is the
    # owner's, tracking exists when the track page does), never a claim the kit cannot back.
    "search_placeholder": ("ابحث في المتجر", "Search the shop"),
    "trust_cod_title": ("الدفع عند الاستلام", "Cash on delivery"),
    "trust_cod_text": ("من غير دفع أونلاين", "No online payment"),
    "trust_whatsapp_title": ("اسألنا على واتساب", "Ask us on WhatsApp"),
    "trust_track_title": ("تتبع جهازك", "Track your device"),
    "trust_track_text": ("برقم التذكرة من الموقع", "With your ticket code on the site"),
    "icon_cart": ("السلة", "Cart"),
    "icon_account": ("حسابي", "My account"),
    "icon_whatsapp": ("واتساب", "WhatsApp"),
}


def canonical(value) -> str:
    """The same canonical JSON as service.page_token: sorted keys, no spaces, UTF-8 text."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def page_hash(tree, titles) -> str:
    """What the kit-made mark records for one page (ADR-017 D2.4)."""
    return hashlib.sha256(canonical({"tree": tree, "titles": titles}).encode()).hexdigest()


def settings_hash(value) -> str:
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def node_id(role: str, path: str) -> str:
    return "n_" + hashlib.sha256(f"{ID_SEED}|{role}|{path}".encode()).hexdigest()[:16]


def _pick(pair, lang: str) -> str:
    ar, en = pair
    return ar if lang == "ar" else en


class _Page:
    """One page's node factory: ids from the role and a stable path, content per site language."""

    def __init__(self, role: str, languages: tuple[str, ...]):
        self.role = role
        self.languages = languages

    def node(self, path, ntype, content=None, settings=None, children=None, **extra):
        node = {"id": node_id(self.role, path), "type": ntype, "settings": settings or {},
                "content": {lang: content[lang] for lang in self.languages if lang in content} if content else {}}
        if children is not None:
            node["children"] = children
        node.update(extra)
        return node

    def per_lang(self, fn) -> dict:
        return {lang: fn(lang) for lang in self.languages}

    def copy(self, key, field="text", fmt=None):
        def make(lang):
            text = _pick(COPY[key], lang)
            return {field: text.format(**fmt) if fmt else text}
        return self.per_lang(make)

    def text(self, path, value_fn, settings=None):
        return self.node(path, "text", self.per_lang(lambda lang: {"html": _paragraphs(value_fn(lang))}),
                         settings={"desktop": settings} if settings else {})

    def heading(self, path, value_fn, level=2, extra_settings=None):
        return self.node(path, "heading", self.per_lang(lambda lang: {"text": value_fn(lang)}),
                         settings={"desktop": {"level": level, **(extra_settings or {})}})

    def button(self, path, label_key, href, style="primary"):
        return self.node(path, "button", self.per_lang(lambda lang: {"label": _pick(COPY[label_key], lang), "href": href}),
                         settings={"desktop": {"style": style}})

    def preset(self, path, ntype, settings=None, copy_key=None, untitled=False):
        """`untitled`: the block follows the page's level-1 title, so its own title would print
        the page title twice (the Studio's duplicateTitle.ts names that pair); it comes without."""
        copy = PRESETS[copy_key or ntype]
        content = {lang: deepcopy(copy[lang]) for lang in self.languages}
        if untitled:
            for values in content.values():
                values.pop("title", None)
        return self.node(path, ntype, content, settings=settings or {})

    def column(self, path, children, settings=None):
        return self.node(path, "column", settings=settings or {"desktop": {"padding": "s"}, "mobile": {"padding": "s"}},
                         children=children)

    def row(self, path, columns, settings=None):
        base = {"desktop": {"columns": len(columns), "gap": "m"}, "mobile": {"stack": True}}
        if settings:
            for device, values in settings.items():
                base.setdefault(device, {}).update(values)
        return self.node(path, "columns", settings=base, children=columns)

    def band(self, path, children, settings=None, column_settings=None):
        """A one-column row: the usual band of a page."""
        return self.row(path, [self.column(path + "/col", children, column_settings)], settings)

    def title_band(self, path, lead_fn=None, title_fn=None, size=None):
        """The page title band (ADR-020 D6) in its own row: the page title unless `title_fn`
        gives another, and an optional lead. It is the page's one level-1 heading."""
        def content(lang):
            out = {}
            if title_fn:
                out["title"] = title_fn(lang)
            if lead_fn:
                out["lead"] = lead_fn(lang)
            return out
        values = self.per_lang(content)
        band = self.node(path, "page_band", values if any(values.values()) else None,
                         settings={"desktop": {"size": size}} if size else {})
        return self.row(path + "/row", [self.column(path + "/col", [band], {"desktop": {"padding": "none"}})])

    def root(self, rows):
        return self.node("root", "section", settings={"desktop": {"max_width": "wide", "gap": "m"},
                                                      "mobile": {"gap": "s"}}, children=rows)


def _paragraphs(text: str) -> str:
    return "".join("<p>" + html.escape(line) + "</p>" for line in text.split("\n") if line.strip())


def _name(answers, lang: str) -> str:
    name = answers["name"]
    return name.get(lang) or name.get("ar") or name.get("en")


def _titles(role, languages, copy):
    if role == "services":
        pair = (copy["labels"]["services"]["ar"], copy["labels"]["services"]["en"])
    else:
        pair = COPY["title_" + role]
    return {lang: _pick(pair, lang) for lang in languages}


def default_language(languages) -> str:
    return "ar" if "ar" in languages else languages[0]


def wanted_roles(answers: dict, facts: dict) -> tuple[list[str], list[str]]:
    """The roles this build writes, and plain warnings for what it leaves out."""
    sells = answers["sells"]
    roles = {"home", "contact", "policies"}
    warnings: list[str] = []
    if sells["products"]:
        if facts["has_inventory"]:
            roles.update(("shop", "product", "cart", "checkout"))
            if facts["categories"]:
                roles.add("category")
            else:
                warnings.append("no_categories")
        else:
            warnings.append("inventory_inactive")
    if sells["services"]:
        if facts["has_helpdesk"]:
            roles.add("services")
        else:
            warnings.append("helpdesk_inactive")
    if sells["track"]:
        roles.add("track")
    if sells["accounts"]:
        roles.add("account")
    return [r for r in ROLES if r in roles], warnings


def _card_template(p: _Page, path: str, image_settings=None, heading_level=3):
    """A product card column: square picture, name, price - the Studio's product_card preset order."""
    image = p.node(path + "/image", "image", p.per_lang(lambda lang: {"alt": _pick(COPY["product_image"], lang)}),
                   settings={"desktop": {"frame": "square", "rounded": True, **(image_settings or {})}})
    name = p.heading(path + "/name", lambda lang: _pick(COPY["product_name"], lang), level=heading_level)
    price = p.text(path + "/price", lambda lang: _pick(COPY["product_price"], lang))
    return image, name, price


def _card_plan(p: _Page, image, name, price, **plan):
    targets = {"name": name["id"], "price": price["id"], "image": image["id"]}
    return {"schema": PAGE_CARD_SCHEMA,
            "content": {lang: {"module": "inventory", "source": "website_cards",
                               **({k: (v(lang) if callable(v) else v) for k, v in plan.items()}), "targets": dict(targets)}
                        for lang in p.languages}}


def _card_row(p: _Page, path: str, plan: dict, image_settings=None, heading_level=3, column_settings=None):
    image, name, price = _card_template(p, path + "/card", image_settings, heading_level)
    column = p.column(path + "/card", [image, name, price],
                      column_settings or {"desktop": {"padding": "s", "background": "card", "rounded": True},
                                          "mobile": {"padding": "s"}})
    column["card"] = _card_plan(p, image, name, price, **plan)
    return p.node(path, "columns", settings={"desktop": {"columns": 1, "gap": "m"}, "mobile": {"stack": True}},
                  children=[column])


def build_home(answers, copy, facts, roles):
    p = _Page("home", tuple(answers["languages"]))
    has_products = "shop" in roles
    has_services = "services" in roles
    target, label = ("/shop", "shop_now") if has_products else (("/services", "see_services") if has_services
                                                                else ("/contact", "contact_us"))
    rows = [p.band("banner", [
        p.heading("banner/title", lambda lang: _name(answers, lang), level=1,
                  extra_settings={"size": "l", "tone": "on_dark"}),
        p.text("banner/line", lambda lang: copy["banner_line"][lang], {"tone": "on_dark"}),
        p.button("banner/button", label, target, style="primary"),
    ], settings={"desktop": {"bleed": True, "background": "dark"}},
        column_settings={"desktop": {"padding": "l", "align": "start", "background": "dark"}, "mobile": {"padding": "m"}})]
    tiles = facts["categories"][:HOME_CATEGORY_TILES] if has_products else []
    if tiles:
        rows.append(p.band("categories", [p.heading("categories/title", lambda lang: _pick(COPY["categories"], lang))]))
        rows.append(p.row("categories/tiles", [
            p.column(f"categories/tile/{c['id']}", [
                p.heading(f"categories/tile/{c['id']}/name", lambda lang, c=c: c["name"], level=3),
                p.button(f"categories/tile/{c['id']}/button", "browse", "/category/c/" + c["id"], style="ghost"),
            ], {"desktop": {"padding": "s", "background": "card", "rounded": True}, "mobile": {"padding": "s"}})
            for c in tiles]))
    if has_products:
        rows.append(p.band("products", [p.heading("products/title", lambda lang: _pick(COPY["from_products"], lang))]))
        rows.append(_card_row(p, "products/cards", {"limit": 4}))
        rows.append(p.band("products/more", [p.button("products/more/button", "all_products", "/shop", style="secondary")]))
    if has_services:
        rows.append(p.band("services", [
            p.preset("services/catalog", "services_catalog"),
            p.button("services/button", "request_service", "/services", style="secondary"),
        ]))
    rows.append(p.band("why", [
        p.heading("why/title", lambda lang: copy["why_title"][lang]),
        p.node("why/items", "icon_list", p.per_lang(
            lambda lang: {"items": [{"icon": item["icon"], "text": item[lang]} for item in copy["why"]]})),
    ]))
    rows.append(p.band("contact", [
        p.heading("contact/title", lambda lang: _pick(COPY["contact_band_title"], lang), extra_settings={"tone": "on_dark"}),
        p.text("contact/text", lambda lang: _pick(COPY["contact_band_text"], lang), {"tone": "on_dark"}),
        p.button("contact/button", "contact_us", "/contact", style="soft"),
    ], settings={"desktop": {"bleed": True, "background": "primary"}},
        column_settings={"desktop": {"padding": "l", "align": "center", "background": "primary"}, "mobile": {"padding": "m"}}))
    return p.root(rows)


def build_shop(answers, copy, facts, roles):
    p = _Page("shop", tuple(answers["languages"]))
    return p.root([
        p.title_band("head", lambda lang: _pick(COPY["shop_intro"], lang)),
        _card_row(p, "list", {"mode": "list", "per_page": 12, "empty": lambda lang: _pick(COPY["shop_empty"], lang)}),
    ])


def _route_binding(p: _Page, field: str):
    return {"schema": PAGE_BINDINGS_ROUTE_SCHEMA,
            "content": {lang: {"html": {"mode": "route", "module": "inventory", "source": "products",
                                        "field": field, "on_missing": "hide"}} for lang in p.languages}}


def build_product(answers, copy, facts, roles):
    p = _Page("product", tuple(answers["languages"]))
    card = _card_row(p, "item", {"mode": "route"}, image_settings={"width": "half"}, heading_level=1,
                     column_settings={"desktop": {"padding": "m", "background": "card", "rounded": True},
                                      "mobile": {"padding": "s"}})
    image = card["children"][0]["children"][0]
    image["settings"]["mobile"] = {"width": "full"}
    description = p.text("details/description", lambda lang: _pick(COPY["product_description"], lang))
    description["bindings"] = _route_binding(p, "description")
    availability = p.text("details/availability", lambda lang: _pick(COPY["product_availability"], lang))
    availability["bindings"] = _route_binding(p, "availability")
    return p.root([card, p.band("details", [description, availability,
                                            p.button("details/back", "back_to_shop", "/shop", style="secondary")])])


def build_category(answers, copy, facts, roles):
    p = _Page("category", tuple(answers["languages"]))
    image, name, price = _card_template(p, "list/card")
    template = p.column("list/card", [image, name, price],
                        {"desktop": {"padding": "s", "background": "card", "rounded": True}, "mobile": {"padding": "s"}})
    template["repeat"] = {"schema": PAGE_REPEAT_CATEGORY_SCHEMA,
                          "slots": {"heading": "name", "text": "price", "image": "image"},
                          "content": {lang: {"module": "inventory", "source": "category_products", "category": "route",
                                             "limit": 24, "on_missing": "hide"} for lang in p.languages}}
    return p.root([
        p.title_band("head", title_fn=lambda lang: _pick(COPY["shop_by_category"], lang)),
        p.node("list", "columns", settings={"desktop": {"columns": 1, "gap": "m"}, "mobile": {"stack": True}},
               children=[template]),
        p.band("more", [p.button("more/button", "all_products", "/shop", style="secondary")]),
    ])


def build_cart(answers, copy, facts, roles):
    p = _Page("cart", tuple(answers["languages"]))
    return p.root([p.title_band("head", size="compact"), p.band("cart", [p.preset("cart/block", "cart", untitled=True)])])


def build_checkout(answers, copy, facts, roles):
    p = _Page("checkout", tuple(answers["languages"]))
    return p.root([p.title_band("head", size="compact"),
                   p.band("checkout", [p.preset("checkout/block", "checkout", untitled=True)])])


def whatsapp_digits(number: str | None) -> str | None:
    """Digits for https://wa.me/<digits>: an Egyptian mobile written locally (01xxxxxxxxx)
    gets its country code, a leading 00 or + is dropped. None when there is no number."""
    if not number:
        return None
    digits = "".join(ch for ch in number if ch.isdigit())
    if digits.startswith("00"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("01"):
        digits = "20" + digits[1:]
    return digits or None


def build_contact(answers, copy, facts, roles):
    p = _Page("contact", tuple(answers["languages"]))
    whatsapp = answers.get("whatsapp")
    rows = [p.title_band("head", lambda lang: _pick(COPY["contact_intro"], lang))]
    if whatsapp:
        # The number stays text here; tel: and wa.me links are allowed in page trees since
        # 23 Dec 2026 (outside_links.py), and the «أضف قسم» WhatsApp section carries the button.
        rows.append(p.band("whatsapp", [p.text("head/whatsapp", lambda lang: _pick(COPY["whatsapp_line"], lang).format(number=whatsapp))]))
    return p.root([
        *rows,
        p.band("form", [
            p.preset("form/heading", "heading", settings={"desktop": {"level": 2}}, copy_key="contact_heading"),
            p.preset("form/text", "text", copy_key="contact_text"),
            p.preset("form/form", "form", settings={"desktop": {"field_name": True, "field_phone": True}}, untitled=True),
        ]),
    ])


def build_services(answers, copy, facts, roles):
    p = _Page("services", tuple(answers["languages"]))
    return p.root([
        p.title_band("head"),
        p.band("catalog", [p.preset("catalog/block", "services_catalog", untitled=True)]),
        p.band("request", [p.preset("request/block", "service_request")]),
    ])


def build_track(answers, copy, facts, roles):
    p = _Page("track", tuple(answers["languages"]))
    return p.root([p.title_band("head"), p.band("track", [p.preset("track/block", "maintenance_track", untitled=True)])])


def build_account(answers, copy, facts, roles):
    p = _Page("account", tuple(answers["languages"]))
    return p.root([p.title_band("head", size="compact")]
                  + [p.band(kind, [p.preset(kind + "/block", kind, untitled=kind == "account")])
                     for kind in ("account", "account_orders", "account_addresses", "account_wishlist")])


def build_policies(answers, copy, facts, roles):
    p = _Page("policies", tuple(answers["languages"]))
    rows = [p.title_band("head")]
    for key in ("returns", "shipping", "warranty", "privacy"):
        entry = copy["policies"][key]
        rows.append(p.band(key, [
            p.heading(key + "/title", lambda lang, e=entry: e["title"][lang]),
            p.text(key + "/body", lambda lang, e=entry: e["body"][lang]),
        ], column_settings={"desktop": {"padding": "m", "background": "card", "rounded": True}, "mobile": {"padding": "s"}}))
    return p.root(rows)


BUILDERS = {"home": build_home, "shop": build_shop, "product": build_product, "category": build_category,
            "cart": build_cart, "checkout": build_checkout, "contact": build_contact, "services": build_services,
            "track": build_track, "account": build_account, "policies": build_policies}


def build_pages(answers: dict, copy: dict, facts: dict) -> tuple[list[dict], list[str]]:
    """[{role, slug, titles, tree}] for every wanted role, and the warnings for what was left out.

    `facts`: {"has_inventory": bool, "has_helpdesk": bool, "categories": [{"id", "name"}]}, the
    categories being the ones on the site after this build, in display order.
    """
    roles, warnings = wanted_roles(answers, facts)
    pages = []
    for role in roles:
        tree = BUILDERS[role](answers, copy, facts, roles)
        pages.append({"role": role, "slug": role, "titles": _titles(role, answers["languages"], copy), "tree": tree})
    return pages, warnings


# --- Header, footer and colours (ADR-017 D2.2) ---------------------------------------

def _rgb(hex_value: str) -> tuple[int, int, int]:
    return int(hex_value[1:3], 16), int(hex_value[3:5], 16), int(hex_value[5:7], 16)


def _luminance(hex_value: str) -> float:
    def channel(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (channel(c) for c in _rgb(hex_value))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


WHITE = "#FFFFFF"
NEAR_BLACK = "#111111"


def on_colour(background: str) -> str:
    """White or near-black, whichever reads better on the colour."""
    return WHITE if contrast(WHITE, background) >= contrast(NEAR_BLACK, background) else NEAR_BLACK


def _raised(hex_value: str, amount: float = 0.12) -> str:
    r, g, b = _rgb(hex_value)
    return "#" + "".join(f"{round(c + (255 - c) * amount):02X}" for c in (r, g, b))


def _labels(languages, pair) -> dict:
    return {lang: _pick(pair, lang)[:LINK_LABEL_MAX] for lang in languages}


def _link(languages, pair, href) -> dict:
    labels = _labels(languages, pair)
    return {"label": labels[default_language(languages)], "labels": labels, "href": href}


def build_settings(answers: dict, copy: dict, roles: list[str], facts: dict) -> dict:
    """The site settings value the kit writes: colours, typography, header and footer."""
    languages = answers["languages"]
    default = default_language(languages)
    colors = answers["colors"]
    light = {
        "background": colors["background"], "foreground": colors["foreground"], "card": colors["card"],
        "primary": colors["primary"], "primary-foreground": on_colour(colors["primary"]),
        "dark": colors["dark"], "dark-foreground": on_colour(colors["dark"]), "dark-raised": _raised(colors["dark"]),
    }
    typography = {"family": "plex-arabic" if "ar" in languages else "sans-serif"}
    logo = answers["logo"]
    if logo["kind"] == "name":
        typography["display"] = logo["style"]
    name = _name(answers, default)
    services_label = (copy["labels"]["services"]["ar"], copy["labels"]["services"]["en"])
    links = [_link(languages, COPY["nav_home"], "/")]
    if "shop" in roles:
        links.append(_link(languages, COPY["nav_shop"], "/shop"))
    if "services" in roles:
        links.append(_link(languages, services_label, "/services"))
    links.append(_link(languages, COPY["nav_contact"], "/contact"))
    digits = whatsapp_digits(answers.get("whatsapp"))
    # WhatsApp first: on a phone it is the one icon the storefront header keeps (the cart and the
    # account move to the tab bar, ADR-020 D3).
    icons = []
    if digits:
        icons.append({"icon": "whatsapp", **_link(languages, COPY["icon_whatsapp"], "https://wa.me/" + digits)})
    if "account" in roles:
        icons.append({"icon": "user", **_link(languages, COPY["icon_account"], "/account")})
    if "cart" in roles:
        icons.append({"icon": "cart", **_link(languages, COPY["icon_cart"], "/cart"), "badge": True})
    header = {"brand": name[:80], "links": links, "actions": [], "icons": icons, "layout": "inline", "sticky": True,
              "surface": "dark"}
    if "shop" in roles:
        labels = _labels(languages, COPY["search_placeholder"])
        header.update({"search_enabled": True, "search_target": "/shop",
                       "search_placeholder": labels[default_language(languages)],
                       "search_placeholder_labels": labels})
    # The shop's name in each language the owner wrote it (the name step): the English page shows
    # the English name; a language without its own name shows the default one.
    brand_labels = {lang: _name(answers, lang)[:80] for lang in languages if _name(answers, lang)[:80] != name[:80]}
    if brand_labels:
        header["brand_labels"] = brand_labels
    if logo["kind"] == "upload":
        # No logo_alt: the logo's alt text is then the shop's name in the page's language.
        header["logo"] = logo["url"]
    if "category" in roles and facts["categories"]:
        header["bar_links"] = [{"label": c["name"][:LINK_LABEL_MAX], "href": "/category/c/" + c["id"]}
                               for c in facts["categories"][:BAR_CATEGORY_LINKS]]

    def line(lang):
        return (_name(answers, lang) + " · " + copy["banner_line"][lang])[:FOOTER_LINE_MAX].strip()

    lines = [{lang: line(lang) for lang in languages}]
    if answers.get("whatsapp"):
        lines.append({lang: _pick(COPY["whatsapp_line"], lang).format(number=answers["whatsapp"])[:FOOTER_LINE_MAX]
                      for lang in languages})
    footer_links = [_link(languages, COPY["nav_policies"], "/policies"), _link(languages, COPY["nav_contact"], "/contact")]
    if "track" in roles:
        footer_links.append(_link(languages, COPY["nav_track"], "/track"))
    footer = {"lines": lines, "links": footer_links, "layout": "split", "surface": "dark"}
    if digits:
        footer["socials"] = [{"icon": "whatsapp", "label": _pick(COPY["icon_whatsapp"], default),
                              "href": "https://wa.me/" + digits}]
    return {"colors": {"light": light}, "typography": typography, "header": header, "footer": footer,
            "storefront": storefront_settings(answers, roles), "follow_workspace": False}


def _trust(icon: str, languages, title_key: str, text) -> dict:
    title = _labels(languages, COPY[title_key])
    texts = _labels(languages, text) if isinstance(text, tuple) else {lang: text[:80] for lang in languages}
    default = default_language(languages)
    row = {"icon": icon, "title": title[default], "text": texts[default][:80]}
    if any(title[lang] != row["title"] for lang in languages):
        row["title_labels"] = title
    if any(texts[lang][:80] != row["text"] for lang in languages):
        row["text_labels"] = {lang: texts[lang][:80] for lang in languages}
    return row


def storefront_settings(answers: dict, roles: list[str]) -> dict:
    """The storefront opt-in the kit writes (ADR-020 D1, D9): the tab bar follows the header, and
    the trust strip holds only promises the site keeps."""
    languages = answers["languages"]
    trust = []
    if "checkout" in roles:
        trust.append(_trust("Banknote", languages, "trust_cod_title", COPY["trust_cod_text"]))
    if answers.get("whatsapp"):
        trust.append(_trust("MessageCircle", languages, "trust_whatsapp_title", str(answers["whatsapp"]).strip()))
    if "track" in roles:
        trust.append(_trust("Wrench", languages, "trust_track_title", COPY["trust_track_text"]))
    out = {"version": 1}
    if trust:
        out["trust"] = trust
    return out
