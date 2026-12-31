"""Ready sections for the on-page editor's «+ أضف قسم» (ADR-017 D5, Phase 4).

`GET /site/simple/sections` is the gallery: which kinds this workspace can add and the shop's own
data the previews draw (products on the site, categories, services, the WhatsApp number), plus
the example lines the sections start with, so the editor can mark them «ده كلام مثال».
`POST /site/simple/sections/{kind}` builds one section with the kit's own builders (one source of
section shapes), with fresh node ids, checks it against the engine's limits inside the page it
goes into (at most 4 product sections and 12 fixed product cards, none on a category page), and
returns the rows to insert. Nothing is written: the editor inserts them and its autosave writes
the draft through the same validators as every other edit.

Links inside pages stay on the site, except the trusted outside links (outside_links.py): the
WhatsApp section's «كلّمنا على واتساب» button opens a chat on the shop's number with a message
already written, and the address & hours section gets «افتح الخريطة» when the owner gives a Google
Maps link. Every other address off the site is still refused.
"""
from __future__ import annotations

import json
import logging
import secrets
import uuid
from urllib.parse import quote

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.framework import public_pages
from app.platform.site import stand_ins

from . import kit
from .site_kit import site_kit

log = logging.getLogger(__name__)
MODULE = "module:"  # what comes before its address in the kind of a strip a module brings (framework/public_pages.py)

# The gallery, in the order it is shown, with its three groups (edit.html state 4).
GROUPS = {"products": "yours", "category": "yours", "categories": "yours", "services": "yours",
          "banner": "about", "why": "about", "reviews": "about", "faq": "about",
          "ask": "reach", "hours": "reach", "whatsapp": "reach"}
KINDS = tuple(GROUPS)
PRODUCT_KINDS = ("products", "category")
COUNTS = (2, 4, 6)
MAX_CARD_SECTIONS = 4
MAX_FIXED_CARDS = 12
TEXT_MAX = 200
DATA_PRODUCTS = 60

# Lines a section starts with that the owner is meant to replace. The editor marks every one of
# them «ده كلام مثال» (and the publish check can count them); they are never the shop's facts.
STARTER = {
    "banner_title": ("عروض الأسبوع", "This week’s offers"),
    "banner_text": ("اكتب هنا العرض أو الخبر بكلامك.", "Write your offer or news here, in your words."),
    "review_quote": stand_ins.QUOTE,
    "review_name": stand_ins.NAME,
    "faq_q1": ("بتوصّلوا لحد فين؟", "Where do you deliver?"),
    "faq_a1": ("اكتب هنا المناطق اللي بتوصّل لها وسعر التوصيل.", "Write the areas you deliver to and the delivery fee here."),
    "faq_q2": ("الدفع إزاي؟", "How do I pay?"),
    "faq_a2": ("اكتب هنا طرق الدفع اللي بتقبلها.", "Write the ways you accept payment here."),
    "faq_q3": ("ينفع أرجّع المنتج؟", "Can I return a product?"),
    "faq_a3": ("اكتب هنا سياسة الاسترجاع باختصار.", "Write your returns policy here, in short."),
    "faq_q4": ("المنتجات أصلية؟", "Are the products genuine?"),
    "faq_a4": ("اكتب هنا الضمان اللي بتقدمه.", "Write the warranty you give here."),
    "hours_address": ("اكتب هنا عنوان المحل.", "Write the shop’s address here."),
    "hours_hours": ("اكتب هنا مواعيد الشغل، زي: كل يوم من 10 الصبح لـ 10 بالليل.", "Write your opening hours here, like: every day 10 am to 10 pm."),
}
COPY = {
    "products_title": ("منتجات مختارة", "Featured products"),
    "categories_title": ("تسوّق بالفئة", "Shop by category"),
    "browse": ("تصفّح", "Browse"),
    "services_title": ("خدماتنا", "Our services"),
    "request_service": ("اطلب خدمة", "Request a service"),
    "see": ("شوف المنتجات", "See the products"),
    "reviews_title": ("قالوا عننا", "What customers say"),
    "faq_title": ("أسئلة بتتسأل كتير", "Common questions"),
    "hours_title": ("مواعيدنا ومكاننا", "Hours and location"),
    "whatsapp_title": ("عندك سؤال؟ كلمنا واتساب", "A question? Message us on WhatsApp"),
    "whatsapp_text": ("واتساب: {number}", "WhatsApp: {number}"),
    "whatsapp_button": ("كلّمنا على واتساب", "Chat with us on WhatsApp"),
    # The message the chat opens with, so the owner knows the customer came from the site.
    "whatsapp_message": ("أهلاً، شفت موقعكم وعندي سؤال.", "Hello, I saw your website and I have a question."),
    "map_button": ("افتح الخريطة", "Open the map"),
    "ask_text": ("اكتب اللي بتدور عليه وسيب رقمك.", "Write what you are looking for and leave your number."),
    "ask_name": ("الاسم", "Name"),
    "ask_phone": ("رقم الموبايل", "Phone"),
    "ask_what": ("عايز إيه؟", "What do you need?"),
    "ask_button": ("ابعت الطلب", "Send the request"),
    "ask_done": ("وصلنا طلبك.", "We got your request."),
}
LINKS = ("/", "/shop", "/services", "/contact", "/policies", "/track", "/account")


class SectionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page_id: uuid.UUID
    tree: dict
    at: int = Field(ge=0, le=500)
    lang: str = Field("ar", pattern="^(ar|en)$")
    options: dict = Field(default_factory=dict)


def starter_lines() -> list[str]:
    out = []
    for ar, en in STARTER.values():
        out += [ar, en]
    return out


# ---- the engine's limits, in the owner's words ---------------------------------------------

def card_plans(tree) -> list[dict]:
    """The card plans on a page: one entry per card section (the first language's plan)."""
    plans = []

    def walk(node):
        if not isinstance(node, dict):
            return
        card = node.get("card")
        if isinstance(card, dict) and isinstance(card.get("content"), dict) and card["content"]:
            plans.append(next(iter(card["content"].values())))
        for child in node.get("children") or []:
            walk(child)
    walk(tree)
    return plans


def has_repeat(tree) -> bool:
    if not isinstance(tree, dict):
        return False
    return "repeat" in tree or any(has_repeat(c) for c in tree.get("children") or [])


def _route_listing(node) -> bool:
    """A listing of the category the page's address names (kit v3's category page)."""
    if not isinstance(node, dict):
        return False
    if node.get("type") == "product_listing" and ((node.get("settings") or {}).get("desktop") or {}).get("scope") == "route":
        return True
    return any(_route_listing(c) for c in node.get("children") or [])


def product_room(tree) -> tuple[int, int, str | None]:
    """(product sections left, fixed cards left, why none fit) on this page."""
    if has_repeat(tree) or _route_listing(tree):
        return 0, 0, "repeat"
    plans = card_plans(tree)
    fixed = sum(p.get("limit", 0) for p in plans if isinstance(p, dict) and p.get("mode") not in ("list", "route")
                and isinstance(p.get("limit"), int))
    sections_left = MAX_CARD_SECTIONS - len(plans)
    cards_left = MAX_FIXED_CARDS - fixed
    if sections_left <= 0:
        return 0, cards_left, "sections"
    if cards_left < 1:
        return sections_left, 0, "cards"
    return sections_left, cards_left, None


ROOM_REASON = {
    "repeat": "صفحة الفئة بتعرض منتجات الفئة لوحدها، ومينفعش يتحط معاها قسم منتجات تاني.",
    "sections": "الصفحة دي فيها 4 أقسام منتجات، ودي أقصى حاجة. امسح واحد الأول.",
    "cards": "الصفحة دي فيها 12 منتج ثابت، ودي أقصى حاجة. قلّل عدد المنتجات في قسم تاني الأول.",
}


# ---- what the workspace has --------------------------------------------------------------

async def facts(db: AsyncSession) -> dict:
    """The shop's own data for the gallery and the builders."""
    from app.platform.tenancy.context import current_tenant_id
    from .service import load_snapshot
    snap = await load_snapshot(db)
    tid = current_tenant_id.get()
    record = snap.record or {}
    answers = record.get("answers") if isinstance(record.get("answers"), dict) else {}
    languages = [lang for lang in (answers.get("languages") or []) if lang in ("ar", "en")] or ["ar", "en"]
    out = {"languages": languages, "activity": answers.get("activity") or snap.activity,
           "has_inventory": snap.has_inventory, "has_helpdesk": snap.has_helpdesk,
           "whatsapp": answers.get("whatsapp") or snap.store_phone or None,
           "products": [], "categories": [], "services": [],
           "header_whatsapp": any(isinstance(i, dict) and i.get("icon") == "whatsapp"
                                  for i in ((snap.settings_value.get("header") or {}).get("icons") or [])),
           "strips": {p.prefix: p.strip for p in public_pages.pages(snap.modules) if p.strip},
           "module_pages": {address for address, _ in snap.module_pages},
           "pages": sorted({("/" if p.is_home else "/" + p.slug) for p in snap.pages if p.status != "archived"}
                           | ({"/"} if any(p.slug == "home" for p in snap.pages) else set()))}
    if snap.has_inventory:
        from app.activities.general.modules.inventory.models.product import Category, Product
        on_site = on_site_ids(snap.c_row.value if snap.c_row is not None else None)
        # The card reader shows only products in the catalogue selection (P) too, so the gallery's
        # products are the ones a card can really draw: on the site in both records, and active.
        catalogue = set(on_site_ids(snap.p_row.value if snap.p_row is not None else None))
        active = {str(pid): (str(cat) if cat else None) for pid, cat, _ in snap.products}
        ids = [uuid.UUID(x) for x in on_site if x in active and (not catalogue or x in catalogue)]
        if ids:
            rows = (await db.execute(
                select(Product.id, Product.name, Product.name_en, Product.retail_price, Product.image_url, Product.category_id)
                .where(Product.tenant_id == tid, Product.id.in_(ids)).order_by(Product.created_at.desc(), Product.id)
                .limit(DATA_PRODUCTS))).all()
            out["products"] = [{"id": str(r.id), "name": r.name, "name_en": r.name_en,
                                "price": None if r.retail_price is None else str(r.retail_price),
                                "image_url": r.image_url, "category_id": str(r.category_id) if r.category_id else None}
                               for r in rows]
        counts: dict[str, int] = {}
        for p in out["products"]:
            if p["category_id"]:
                counts[p["category_id"]] = counts.get(p["category_id"], 0) + 1
        english = dict((await db.execute(select(Category.id, Category.name_en).where(
            Category.tenant_id == tid, Category.id.in_([uuid.UUID(x) for x in counts])))).all()) if counts else {}
        out["categories"] = [{"id": str(cid), "name": name.strip()[:200], "name_en": (english.get(cid) or "").strip()[:200] or None,
                              "count": counts[str(cid)]}
                             for cid, name in snap.categories
                             if str(cid) in counts and isinstance(name, str) and name.strip()]
    if snap.has_helpdesk:
        from app.activities.general.modules.helpdesk.models import HelpdeskOffering
        rows = (await db.execute(
            select(HelpdeskOffering.name, HelpdeskOffering.name_en, HelpdeskOffering.starting_amount, HelpdeskOffering.currency)
            .where(HelpdeskOffering.tenant_id == tid, HelpdeskOffering.is_active.is_(True))
            .order_by(HelpdeskOffering.created_at).limit(6))).all()
        out["services"] = [{"name": r.name, "name_en": r.name_en, "price": str(r.starting_amount), "currency": r.currency}
                           for r in rows]
    return out


def _category_name(category: dict, lang: str) -> str:
    return (category.get("name_en") if lang == "en" else None) or category["name"]


def on_site_ids(raw) -> list[str]:
    """The products on the site, from the display policy record (stored as JSON text)."""
    try:
        value = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return []
    products = value.get("products") if isinstance(value, dict) else None
    return [str(x) for x in products] if isinstance(products, list) else []


def availability(kind: str, f: dict) -> str | None:
    """Why a kind cannot be added in this workspace, in the owner's words; None when it can."""
    if kind.startswith(MODULE):
        prefix = kind.removeprefix(MODULE)
        return None if prefix in f["module_pages"] else f["strips"][prefix].empty[0]
    if kind in PRODUCT_KINDS or kind == "categories":
        if not f["has_inventory"]:
            return "المخزن مش مفعّل في مساحة العمل دي."
        if not f["products"]:
            return "مفيش منتجات في الموقع لسه. شغّل «يظهر في الموقع» لمنتج الأول."
        if kind != "products" and not f["categories"]:
            return "مفيش فئات فيها منتجات في الموقع لسه."
        if kind == "categories" and "/category" not in f["pages"]:
            return "موقعك لسه مفيهوش صفحة الفئة. «حدّث من بياناتي» بيعملها."
    if kind == "services":
        if not f["has_helpdesk"]:
            return "الدعم الفني مش مفعّل في مساحة العمل دي."
        if not f["services"]:
            return "مفيش خدمات في الدعم الفني لسه."
    return None


async def gallery(db: AsyncSession) -> dict:
    f = await facts(db)
    brought = [{"kind": MODULE + prefix, "group": "yours", "reason": availability(MODULE + prefix, f),
                **{key: {"ar": pair[0], "en": pair[1]} for key, pair in (("name", strip.title), ("line", strip.line), ("empty", strip.empty))}}
               for prefix, strip in f["strips"].items()]
    return {"kinds": [{"kind": k, "group": GROUPS[k], "reason": availability(k, f)} for k in KINDS] + brought,
            "data": {**{key: f[key] for key in ("languages", "products", "categories", "services", "whatsapp", "pages", "header_whatsapp")},
                     "ask": site_kit(f.get("activity"))["labels"]["ask"]},
            "limits": {"card_sections": MAX_CARD_SECTIONS, "fixed_cards": MAX_FIXED_CARDS, "counts": list(COUNTS)},
            "starter": starter_lines()}


# ---- options -----------------------------------------------------------------------------

def _bad(detail: str):
    raise HTTPException(422, detail)


def _text(value, default: str = "") -> str:
    if value is None:
        return default
    if not isinstance(value, str) or len(value) > TEXT_MAX:
        _bad("الكلام أطول من اللازم.")
    return value.strip()


def options_for(kind: str, raw: dict, f: dict, cards_left: int) -> dict:
    """The plain choices one kind takes (at most five), checked and filled in."""
    allowed = {"products": {"count", "pick", "title"}, "category": {"count", "category_id"},
               "categories": {"ids", "title"}, "services": {"button"},
               "banner": {"background", "photo", "link"}, "why": set(), "reviews": {"count"},
               "faq": {"count"}, "ask": set(), "hours": {"address", "hours", "map"}, "whatsapp": {"number"}}.get(kind, set())
    if not isinstance(raw, dict) or set(raw) - allowed:
        _bad("الاختيارات دي مش متاحة للقسم ده.")
    out: dict = {}
    if kind in PRODUCT_KINDS:
        count = raw.get("count", 4)
        if count not in COUNTS:
            _bad("عدد المنتجات لازم يكون 2 أو 4 أو 6.")
        out["count"] = min(count, cards_left)
    if kind == "products":
        pick = raw.get("pick") or []
        on_site = {p["id"] for p in f["products"]}
        if not isinstance(pick, list) or len(pick) > 6 or len(set(pick)) != len(pick) or any(x not in on_site for x in pick):
            _bad("اختار لحد 6 منتجات من اللي في الموقع.")
        # «الأحدث» is the newest products on the site now, the same ones the gallery's preview
        # draws from the same list, pinned in the section: what the owner saw is what goes in.
        # (Unpinned, a card follows the catalogue in the reader's own order, not the newest.)
        out["pick"] = pick[:out["count"]] if pick else [p["id"] for p in f["products"][:out["count"]]]
        out["count"] = len(out["pick"])
        title = raw.get("title")
        if title is not None and (not isinstance(title, dict) or set(title) - {"ar", "en"}):
            _bad("العنوان مش مظبوط.")
        out["title"] = {lang: _text((title or {}).get(lang)) for lang in ("ar", "en")}
    if kind == "category":
        cats = {c["id"]: c for c in f["categories"]}
        cid = raw.get("category_id") or (f["categories"][0]["id"] if f["categories"] else None)
        if cid not in cats:
            _bad("اختار فئة فيها منتجات في الموقع.")
        out["category"] = cats[cid]
        ids = [p["id"] for p in f["products"] if p["category_id"] == cid]
        out["pick"] = ids[:out["count"]]
        out["count"] = len(out["pick"])
    if kind == "categories":
        cats = {c["id"]: c for c in f["categories"]}
        ids = raw.get("ids") or [c["id"] for c in f["categories"][:kit.HOME_CATEGORY_TILES]]
        if not isinstance(ids, list) or not 1 <= len(ids) <= kit.HOME_CATEGORY_TILES or any(x not in cats for x in ids) or len(set(ids)) != len(ids):
            _bad("اختار من فئة لـ 6 فئات فيها منتجات في الموقع.")
        out["categories"] = [cats[x] for x in ids]
        title = raw.get("title")
        out["title"] = {lang: _text((title or {}).get(lang)) for lang in ("ar", "en")} if isinstance(title, dict) else {"ar": "", "en": ""}
    if kind == "services":
        out["button"] = raw.get("button", True) is True
    if kind == "banner":
        from app.framework.manifest import page_url
        background = raw.get("background", "photo" if raw.get("photo") else "brand")
        if background not in ("photo", "brand", "dark"):
            _bad("الخلفية لازم تكون صورة أو لون المحل أو غامقة.")
        photo = raw.get("photo")
        if background == "photo":
            if not isinstance(photo, str) or not photo.startswith("/uploads/") or not page_url(photo, "url"):
                _bad("اختار صورة من صورك أو ارفع واحدة.")
            out["photo"] = photo
        out["background"] = background
        link = raw.get("link", "/shop" if "/shop" in f["pages"] else "/contact")
        if link not in LINKS or link not in f["pages"]:
            _bad("الزرار لازم يودّي على صفحة من صفحات موقعك.")
        out["link"] = link
    if kind in ("reviews", "faq"):
        count = raw.get("count", 2 if kind == "reviews" else 3)
        if count not in ((2, 3) if kind == "reviews" else (2, 3, 4)):
            _bad("العدد ده مش متاح.")
        out["count"] = count
    if kind == "hours":
        out["address"] = _text(raw.get("address"))
        out["hours"] = _text(raw.get("hours"))
        from app.platform.site.outside_links import google_maps_link
        map_link = raw.get("map")
        if map_link is not None and not isinstance(map_link, str):
            _bad("لينك الخريطة مش مظبوط.")
        map_link = (map_link or "").strip()
        if map_link and not google_maps_link(map_link):
            _bad("حط لينك المحل من خرايط جوجل، زي https://maps.app.goo.gl/…")
        out["map"] = map_link
    if kind == "whatsapp":
        number = _text(raw.get("number"), f["whatsapp"] or "")
        if not number or len(number) > 40 or not all(ch.isdigit() or ch in "+ -()" for ch in number) \
                or sum(ch.isdigit() for ch in number) < 8:
            _bad("اكتب رقم الواتساب زي 01012345678.")
        out["number"] = number
        out["digits"] = kit.whatsapp_digits(number)
    return out


# ---- the builders --------------------------------------------------------------------------

def _page(languages) -> kit._Page:
    # A fresh seed per section: the kit's id rule (n_ + sha256 of seed, role and path) then gives
    # ids no other node on the page has.
    return kit._Page("section-" + secrets.token_hex(8), tuple(languages))


def _title_band(p, path, pair_or_text):
    pick = (lambda lang: pair_or_text[lang]) if isinstance(pair_or_text, dict) else (lambda lang: kit._pick(pair_or_text, lang))
    return p.band(path, [p.heading(path + "/title", pick)])


def _typed(text: str, lang: str, typed_lang: str, fallback):
    """A line the owner typed (in the language being edited), else the example in each language."""
    if text:
        return text if lang == typed_lang else ""
    return kit._pick(fallback, lang)


def whatsapp_chat(digits: str, message: str) -> str:
    """https://wa.me/<digits> with the first message already written (a trusted outside link)."""
    return f"https://wa.me/{digits}?text={quote(message, safe='')}"


def build(kind: str, o: dict, f: dict, typed_lang: str = "ar") -> list[dict]:
    """The rows one section is made of (a title band goes with the cards or tiles it names)."""
    langs = f["languages"]
    p = _page(langs)
    if kind.startswith(MODULE):
        return [p.band("strip", [p.node("strip/cards", "module_strip", settings={"desktop": {"pages": kind.removeprefix(MODULE), "limit": 3}})])]
    copy = site_kit(f.get("activity"))
    if kind in PRODUCT_KINDS:
        if kind == "products":
            title = {lang: o["title"].get(lang) or kit._pick(COPY["products_title"], lang) for lang in langs}
        else:
            title = {lang: _category_name(o["category"], lang) for lang in langs}
        plan = {"limit": max(1, o["count"])}
        if o.get("pick"):
            plan["products"] = list(o["pick"])
        return [_title_band(p, "title", title), kit._card_row(p, "cards", plan)]
    if kind == "categories":
        title = {lang: o["title"].get(lang) or kit._pick(COPY["categories_title"], lang) for lang in langs}
        tiles = p.row("tiles", [
            p.column(f"tile/{c['id']}", [
                p.heading(f"tile/{c['id']}/name", lambda lang, c=c: _category_name(c, lang), level=3),
                p.node(f"tile/{c['id']}/button", "button",
                       p.per_lang(lambda lang, c=c: {"label": kit._pick(COPY["browse"], lang), "href": "/category/c/" + c["id"]}),
                       settings={"desktop": {"style": "ghost"}}),
            ], {"desktop": {"padding": "s", "background": "card", "rounded": True}, "mobile": {"padding": "s"}})
            for c in o["categories"]])
        return [_title_band(p, "title", title), tiles]
    if kind == "services":
        children = [p.preset("catalog", "services_catalog")]
        if o["button"] and "/services" in f["pages"]:
            children.append(p.node("button", "button", p.per_lang(lambda lang: {"label": kit._pick(COPY["request_service"], lang), "href": "/services"}),
                                   settings={"desktop": {"style": "secondary"}}))
        return [p.band("services", children)]
    if kind == "banner":
        column = {"desktop": {"padding": "l", "align": "start", "background": "dark" if o["background"] != "brand" else "primary"},
                  "mobile": {"padding": "m"}}
        if o["background"] == "photo":
            column["desktop"].update({"background_image": o["photo"], "background_dim": "strong"})
        return [p.band("banner", [
            p.heading("banner/title", lambda lang: kit._pick(STARTER["banner_title"], lang), level=2, extra_settings={"size": "l", "tone": "on_dark"}),
            p.text("banner/text", lambda lang: kit._pick(STARTER["banner_text"], lang), {"tone": "on_dark"}),
            p.node("banner/button", "button", p.per_lang(lambda lang: {"label": kit._pick(COPY["see"], lang), "href": o["link"]}),
                   settings={"desktop": {"style": "soft"}}),
        ], settings={"desktop": {"bleed": True, "background": column["desktop"]["background"]}}, column_settings=column)]
    if kind == "why":
        return [p.band("why", [
            p.heading("why/title", lambda lang: copy["why_title"][lang]),
            p.node("why/items", "icon_list", p.per_lang(lambda lang: {"items": [{"icon": i["icon"], "text": i[lang]} for i in copy["why"]]})),
        ])]
    if kind == "reviews":
        cards = [p.column(f"review/{i}", [
            p.text(f"review/{i}/quote", lambda lang: kit._pick(STARTER["review_quote"], lang)),
            p.text(f"review/{i}/name", lambda lang: kit._pick(STARTER["review_name"], lang), {"variant": "note"}),
        ], {"desktop": {"padding": "m", "background": "card", "rounded": True}, "mobile": {"padding": "s"}})
            for i in range(o["count"])]
        return [_title_band(p, "title", COPY["reviews_title"]), p.row("reviews", cards)]
    if kind == "faq":
        items = []
        for i in range(1, o["count"] + 1):
            items.append(p.heading(f"faq/{i}/q", lambda lang, i=i: kit._pick(STARTER[f"faq_q{i}"], lang), level=3))
            items.append(p.text(f"faq/{i}/a", lambda lang, i=i: kit._pick(STARTER[f"faq_a{i}"], lang)))
        return [p.band("faq", [p.heading("faq/title", lambda lang: kit._pick(COPY["faq_title"], lang)), *items])]
    if kind == "ask":
        # The contact form's block in its one-line layout: what a visitor sends is a message like any other. Without an
        # email field the phone is needed (public_forms.py), so there is always a way to answer.
        return [p.band("ask", [
            p.heading("ask/title", lambda lang: copy["labels"]["ask"][lang]),
            p.text("ask/text", lambda lang: kit._pick(COPY["ask_text"], lang)),
            p.node("ask/form", "form", p.per_lang(lambda lang: {
                field: kit._pick(COPY[words], lang) for field, words in (
                    ("name_label", "ask_name"), ("phone_label", "ask_phone"), ("message_label", "ask_what"),
                    ("submit_label", "ask_button"), ("success_message", "ask_done"))}),
                   settings={"desktop": {"layout": "inline", "field_name": True, "field_phone": True, "field_email": False}}),
        ], column_settings={"desktop": {"padding": "m", "background": "card", "rounded": True}, "mobile": {"padding": "s"}})]
    if kind == "hours":
        return [p.band("hours", [
            p.heading("hours/title", lambda lang: kit._pick(COPY["hours_title"], lang)),
            p.text("hours/address", lambda lang: _typed(o["address"], lang, typed_lang, STARTER["hours_address"])),
            p.text("hours/hours", lambda lang: _typed(o["hours"], lang, typed_lang, STARTER["hours_hours"])),
            *([p.node("hours/map", "button", p.per_lang(lambda lang: {"label": kit._pick(COPY["map_button"], lang), "href": o["map"]}),
                      settings={"desktop": {"style": "secondary"}})] if o.get("map") else []),
        ], column_settings={"desktop": {"padding": "m", "background": "card", "rounded": True}, "mobile": {"padding": "s"}})]
    if kind == "whatsapp":
        return [p.band("whatsapp", [
            p.heading("whatsapp/title", lambda lang: kit._pick(COPY["whatsapp_title"], lang), extra_settings={"tone": "on_dark"}),
            p.text("whatsapp/number", lambda lang: kit._pick(COPY["whatsapp_text"], lang).format(number=o["number"]), {"tone": "on_dark"}),
            p.node("whatsapp/button", "button", p.per_lang(lambda lang: {"label": kit._pick(COPY["whatsapp_button"], lang),
                                                                         "href": whatsapp_chat(o["digits"], kit._pick(COPY["whatsapp_message"], lang))}),
                   settings={"desktop": {"style": "soft"}}),
        ], settings={"desktop": {"bleed": True, "background": "primary"}},
            column_settings={"desktop": {"padding": "l", "align": "center", "background": "primary"}, "mobile": {"padding": "m"}})]
    raise HTTPException(404, "القسم ده مش موجود")


async def add(db: AsyncSession, kind: str, data: SectionIn) -> dict:
    """The rows to insert at `at`, checked inside the page they go into. Writes nothing."""
    from app.platform.site import service as site_service
    from app.platform.site.models import SitePage
    f = await facts(db)
    if kind not in GROUPS and not (kind.startswith(MODULE) and kind.removeprefix(MODULE) in f["strips"]):
        raise HTTPException(404, "القسم ده مش موجود")
    page = await db.get(SitePage, data.page_id)
    if page is None or page.status == "archived":
        raise HTTPException(404, "الصفحة مش موجودة")
    tree = data.tree
    rows = tree.get("children") if isinstance(tree, dict) else None
    if not isinstance(rows, list) or tree.get("type") != "section" or data.at > len(rows):
        _bad("الصفحة مش مظبوطة. افتحها تاني.")
    reason = availability(kind, f)
    if reason:
        _bad(reason)
    cards_left = MAX_FIXED_CARDS
    if kind in PRODUCT_KINDS:
        _, cards_left, why = product_room(tree)
        if why:
            _bad(ROOM_REASON[why])
    options = options_for(kind, data.options, f, cards_left)
    added = build(kind, options, f, data.lang)
    combined = {**tree, "children": rows[:data.at] + added + rows[data.at:]}
    try:
        await site_service.check_bound_tree(db, combined)
    except HTTPException as exc:
        # A kit section that does not fit a page the owner can see is the engine's limit or a bug;
        # the owner gets a plain line and the log gets the full reason.
        log.warning("simple section %s refused on page %s: %s", kind, data.page_id, exc.detail)
        _bad("القسم ده مينفعش يتحط في الصفحة دي.")
    return {"rows": added, "kind": kind, "options": {k: v for k, v in options.items() if k in ("count", "background", "link")}}
