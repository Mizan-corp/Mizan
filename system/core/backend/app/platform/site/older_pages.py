"""A page from before sections as a page made of sections (ADR-021), with the owner's own words, photos and links.

`page()` reads a schema-1 tree row by row and writes the section that shows the same thing. What no section shows yet is
never dropped in silence: it comes back by name in `Page.missing`, for whoever looks at the result (tryout.py). Nothing
is written here, and the older page is left as it is."""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from html import unescape
from urllib.parse import parse_qs, urlsplit

from .documents import clean_document, document_problems, new_document
from .outside_links import allowed_outside
from .sections.kinds import TEMPLATE_ROUTES, UPLOAD
from .spoken import spoken

Words = dict[str, str]  # language → copy

_ROUTES = {route: name for name, route in TEMPLATE_ROUTES.items()}
_TAGS = re.compile(r"<[^>]+>")
_CONTAINERS = ("section", "columns", "column")
_CATEGORY = re.compile(r"^/category/(?:c/)?([^/?#]+)$")
# How a thing without words of its own is named to the owner.
NAMES: dict[str, Words] = {
    "gallery": {"ar": "معرض صور", "en": "A photo gallery"}, "video_embed": {"ar": "فيديو أو خريطة", "en": "A video or a map"},
    "image": {"ar": "صورة", "en": "A photo"}, "reviews": {"ar": "آراء العملاء", "en": "Customer reviews"},
    "form": {"ar": "نموذج", "en": "A form"},
    "other": {"ar": "قسم في الصفحة", "en": "A section of the page"},
}
REQUEST_WORDS: dict[str, Words] = {
    "form": {"ar": "ابعتلنا رسالة", "en": "Send us a message"}, "chat": {"ar": "اسأل على واتساب", "en": "Ask on WhatsApp"},
}
_FORM_FIELDS = (("name", "field_name", False), ("email", "field_email", True), ("phone", "field_phone", False))


class NoSection(Exception):
    """No section shows this row."""


@dataclass
class Page:
    document: dict
    missing: list[Words] = field(default_factory=list)


@dataclass(frozen=True)
class Shop:
    """What a row's links and sections need to know of the site it is on."""
    languages: tuple[str, ...]
    pages: Mapping[str, str]  # a page's address segment → its id
    whatsapp: bool = False  # the shop has a number a WhatsApp link can open


def words(node: Mapping, name: str, languages: Iterable[str]) -> Words:
    """A field of an older block in each language that has it."""
    content = node.get("content") if isinstance(node.get("content"), dict) else {}
    out = {}
    for lang in languages:
        value = (content.get(lang) or {}).get(name) if isinstance(content.get(lang), dict) else None
        if isinstance(value, str) and value.strip():
            out[lang] = spoken(value.strip())
    return out


def plain(value: Words) -> Words:
    return {k: " ".join(unescape(_TAGS.sub(" ", v)).split()) for k, v in value.items()}


def only_whatsapp(value: Words) -> bool:
    """«واتساب: 010…» and nothing else."""
    return all(re.fullmatch(r"(واتساب|WhatsApp)\s*:?\s*\+?[\d\s]{8,20}", v) for v in plain(value).values())


def _desktop(node: Mapping) -> dict:
    settings = node.get("settings")
    return (settings.get("desktop") if isinstance(settings, dict) else None) or {}


def leaves(node: Mapping) -> list[dict]:
    """The blocks inside a node a visitor sees, in the order they are read."""
    out: list[dict] = []
    for child in node.get("children") or []:
        if not isinstance(child, dict) or _desktop(child).get("visible") is False:
            continue
        out += leaves(child) if child.get("type") in _CONTAINERS else [child]
    return out


def link_to(href: str | None, shop: Shop, languages_text: Words | None = None) -> dict | None:
    """Where an older link leads, as a section's link says it; None when nothing on the site or allowed outside it."""
    if not isinstance(href, str) or not href or href.startswith("#"):
        return None
    if href.startswith("/") and not href.startswith("//"):
        path = urlsplit(href).path.rstrip("/") or "/"
        if path in _ROUTES and (path == "/" or path[1:] in shop.pages):
            return {"kind": "template", "template": _ROUTES[path]}
        if path[1:] in shop.pages:
            return {"kind": "page", "page": shop.pages[path[1:]]}
        return {"kind": "path", "path": href} if path.split("/")[1] in shop.pages else None
    if href.startswith("tel:"):
        return {"kind": "phone", "number": href[4:]}
    if href.startswith("mailto:"):
        return {"kind": "email", "address": href[7:]}
    url = urlsplit(href)
    if url.hostname in ("wa.me", "api.whatsapp.com") and shop.whatsapp:
        said = (parse_qs(url.query).get("text") or [""])[0]
        return {"kind": "whatsapp", **({"text": languages_text or {lang: said for lang in shop.languages}} if said else {})}
    return {"kind": "outside", "url": href} if allowed_outside(href) else None


class _Reader:
    def __init__(self, shop: Shop, types: Mapping, *, home: bool, prefix: str):
        self.shop, self.types, self.home, self.prefix = shop, types, home, prefix
        self.hero: dict | None = None
        self.sections: list[dict] = []
        self.missing: list[Words] = []
        self.names: dict[str, Words] = {}  # section id → what the owner calls it
        self.count = 0
        self.title: Words | None = None  # a title alone on its row belongs to the row after it
        self.title_text: Words | None = None

    # ---- writing ------------------------------------------------------------------------------
    def id(self) -> str:
        self.count += 1
        return f"i_{self.prefix}{self.count:04d}"

    def add(self, kind: str, variant: str, content: dict, *, data: dict | None = None, name: Words | None = None, **settings) -> None:
        if kind not in self.types:
            raise NoSection
        uid = f"s_{self.prefix}{len(self.names):05d}"
        self.names[uid] = name or content.get("title") or NAMES["other"]
        self.sections.append({
            "id": uid, "type": kind, "type_version": self.types[kind].version, "variant": variant, "variant_phone": None, "settings": settings,
            "show_on": ["phone", "computer"], "languages": list(self.shop.languages),
            "content": {k: v for k, v in content.items() if v not in (None, {}, [])}, **({"data": data} if data else {})})

    def words(self, node: Mapping, name: str) -> Words:
        return words(node, name, self.shop.languages)

    def html(self, nodes: Iterable[Mapping]) -> Words:
        parts = [self.words(n, "html") for n in nodes]
        return {lang: "".join(p.get(lang, "") for p in parts) for lang in self.shop.languages if any(p.get(lang) for p in parts)}

    def button(self, node: Mapping, label: str = "label", href: str = "href", style: str = "primary") -> dict | None:
        said, where = self.words(node, label), self.words(node, href)
        if not said or not where:
            return None
        texts = {lang: (parse_qs(urlsplit(url).query).get("text") or [""])[0] for lang, url in where.items() if "text=" in url}
        to = link_to(next(iter(where.values())), self.shop, texts or None)
        if to is None:
            self.missing.append({lang: f"زرار «{v}»" if lang == "ar" else f"The “{v}” button" for lang, v in said.items()})
            return None
        return {"to": to, "label": said, "style": "whatsapp" if to["kind"] == "whatsapp" else style}

    def buttons(self, nodes: Iterable[Mapping]) -> list[dict]:
        links = [x for x in (self.button(n, style="primary" if i == 0 else "secondary") for i, n in enumerate(nodes)) if x]
        return [{"id": self.id(), "link": x, **({"icon": "MessageCircle"} if x["style"] == "whatsapp" else {})} for x in links]

    def photo(self, src, alt: Words | None = None) -> dict | None:
        return {"file": src, "kind": "image", "alt": alt or {}} if isinstance(src, str) and UPLOAD.match(src) else None

    def take_title(self) -> dict:
        title, text = self.title, self.title_text
        self.title = self.title_text = None
        return {"title": title, "lead": text}

    # ---- reading ------------------------------------------------------------------------------
    def row(self, row: Mapping) -> None:
        found = leaves(row)
        if not found:
            return
        columns = [c for c in row.get("children") or [] if isinstance(c, dict) and c.get("type") == "column"] or [row]
        kinds = [n["type"] for n in found]
        if len(columns) == 1 and kinds in (["heading"], ["heading", "text"]) and not self._panel(columns[0]):
            self.lost_title()
            self.title, self.title_text = self.words(found[0], "text"), self.html(found[1:]) or None
            return
        title = self.title
        try:
            self.section(columns, found, kinds)
        except NoSection:
            said = title or self.title or next((self.words(n, "text") or self.words(n, "title") for n in found
                                       if self.words(n, "text") or self.words(n, "title")), None)
            self.missing.append(said or next((NAMES[k] for k in kinds if k in NAMES), NAMES["other"]))
            self.title = self.title_text = None

    def lost_title(self) -> None:
        """A title the row after it had no use for is a line of text of its own."""
        if self.title:
            head = self.take_title()
            if head["lead"]:
                self.add("rich-text", "prose", {"title": head["title"], "body": head["lead"]}, spacing="m")
            else:
                self.missing.append(head["title"])

    @staticmethod
    def _panel(column: Mapping) -> bool:
        return _desktop(column).get("background") in ("primary", "dark", "card") or bool(_desktop(column).get("background_image"))

    def section(self, columns: list[dict], found: list[dict], kinds: list[str]) -> None:
        plans = [c["card"] for c in columns if isinstance(c.get("card"), dict)]
        if plans:
            return self.products(plans)
        if len(found) == 1 and hasattr(self, f"_{kinds[0]}"):
            return getattr(self, f"_{kinds[0]}")(found[0])
        if any("bindings" in n or "repeat" in n for n in [*columns, *found]):
            raise NoSection
        if "services_catalog" in kinds and set(kinds) <= {"services_catalog", "heading", "text", "button"}:
            return self.services(found)
        if "form" in kinds and set(kinds) <= {"heading", "text", "form"} and kinds.count("form") == 1:
            return self.form(found)
        if len(columns) == 1:
            return self.one_column(columns[0], found, kinds)
        if all(_CATEGORY.match(next(iter(self.words(n, "href").values()), "")) for n in found if n["type"] == "button") and "button" in kinds \
                and set(kinds) <= {"heading", "button", "image"}:
            return self.categories([_CATEGORY.match(next(iter(self.words(n, "href").values()))).group(1) for n in found if n["type"] == "button"])
        if len(columns) == 2 and "image" in kinds:
            return self.beside_photo(columns)
        return self.cards(columns)

    # Blocks that are a row by themselves
    def _shop_hero(self, node: Mapping) -> None:
        points, icons = [], _desktop(node)
        for i in range(1, 5):
            title = self.words(node, f"f{i}_title")
            if title:
                points.append({"id": self.id(), "title": title, "icon": icons.get(f"f{i}_icon"), "text": self.words(node, f"f{i}_text"),
                               "href": self.words(node, f"f{i}_href")})
        actions = [x for x in (self.button(node, "primary_label", "primary_href"), self.button(node, "secondary_label", "secondary_href", "secondary")) if x]
        self.hero = {"title": self.words(node, "title"), "eyebrow": self.words(node, "eyebrow"),
                     "lead": {k: f"<p>{v}</p>" for k, v in self.words(node, "lead").items()}, "does": self.words(node, "lead"),
                     "actions": actions, "points": points}
        self.add("hero", "split-paths", {"title": self.hero["title"], "eyebrow": self.hero["eyebrow"], "lead": self.hero["lead"]}, surface="ink")

    def _page_band(self, node: Mapping) -> None:
        photo = self.photo(next(iter(self.words(node, "image").values()), None), self.words(node, "image_alt"))
        self.add("page-header", "band-photo" if photo else "band-compact",
                 {"title": self.words(node, "title"), "lead": {k: f"<p>{v}</p>" for k, v in self.words(node, "lead").items()}, "photo": photo}, surface="ink")

    def _category_tiles(self, node: Mapping) -> None:
        self.categories([], node)

    def _product_rail(self, node: Mapping) -> None:
        if _desktop(node).get("source") == "category":
            self.title = self.title or self.words(node, "title") or None
            raise NoSection
        self.only_at_home()
        self.add("product-rail", "compact", {"title": self.words(node, "title"), "link": self.button(node, "more_label", "more_href", "link")},
                 data={"products": {"source": "inventory.shop_products", "mode": "query", "limit": _desktop(node).get("limit") or 8}}, spacing="m")

    def only_at_home(self) -> None:
        """The shop's records are shown by sections on the home page; elsewhere the page keeps what it does today."""
        if not self.home:
            raise NoSection

    def categories(self, keys: list[str], node: Mapping | None = None) -> None:
        self.only_at_home()
        head = {"title": self.words(node, "title"), "link": self.button(node, "more_label", "more_href", "link")} if node else self.take_title()
        if any(s["type"] == "category-nav" for s in self.sections):
            return  # the page shows the categories already
        binding = {"source": "inventory.category_photos", "mode": "pick", "ids": keys} if keys else {"source": "inventory.category_photos", "mode": "query"}
        self.add("category-nav", "photo-strip", head, data={"categories": binding}, spacing="m", count=True)

    def products(self, plans: list[dict]) -> None:
        self.only_at_home()
        plan = next(iter((plans[0].get("content") or {}).values()), None) or {}
        if len(plans) != 1 or plan.get("mode") not in (None, "list") or "category" in plan:
            raise NoSection
        ids = [str(x) for x in plan.get("products") or []]
        binding = {"mode": "pick", "ids": ids} if ids else {"mode": "query", "limit": max(1, min(24, plan.get("limit") or 8))}
        self.add("product-rail", "compact", self.take_title(), data={"products": {"source": "inventory.shop_products", **binding}}, spacing="m")

    def services(self, found: list[dict]) -> None:
        self.only_at_home()
        catalog = next(n for n in found if n["type"] == "services_catalog")
        head = self.take_title()
        heading = next((n for n in found if n["type"] == "heading"), None)
        title = head["title"] or (self.words(heading, "text") if heading else None) or self.words(catalog, "title") or {"ar": "خدماتنا", "en": "Our services"}
        button = next((self.button(n, style="link") for n in found if n["type"] == "button"), None)
        texts = self.html(n for n in found if n["type"] == "text")
        self.add("service-menu", "compact-priced", {"title": title, "lead": head["lead"] or texts, "link": button,
                                                    "service_link": {"to": button["to"]} if button else None},
                 data={"services": {"source": "helpdesk.service_prices", "mode": "query"}}, spacing="m")

    def form(self, found: list[dict]) -> None:
        node = next(n for n in found if n["type"] == "form")
        if found[-1] is not node:
            raise NoSection
        head = self.take_title()
        heading = next((n for n in found if n["type"] == "heading"), None)
        title = self.words(node, "title") or (self.words(heading, "text") if heading else None) or head["title"]
        lead = self.html(n for n in found if n["type"] == "text") or head["lead"]
        shown = _desktop(node)
        fields = [{"id": self.id(), "kind": kind, "label": self.words(node, f"{kind}_label") or self._label(kind),
                   "required": kind == "name" or (kind == "phone" and shown.get("field_email") is False)}
                  for kind, setting, default in _FORM_FIELDS if shown.get(setting, default)]
        message = {"id": self.id(), "kind": "long_text", "label": self.words(node, "message_label") or self._label("message"), "required": True}
        common = {"title": title or REQUEST_WORDS["form"], "lead": lead,
                  "submit": self.words(node, "submit_label") or self._label("submit"),
                  "success": self.words(node, "success_message") or self._label("success")}
        if shown.get("layout") == "inline":
            chat = {"to": {"kind": "whatsapp"}, "label": REQUEST_WORDS["chat"], "style": "whatsapp"} if self.shop.whatsapp else None
            self.add("request-form", "chat-prefill", {**common, "fields": [{**message, "kind": "text"}, *fields], "chat": chat}, panel="ink", spacing="m")
        else:
            self.add("form", "beside-contact", {**common, "fields": [*fields, message]}, spacing="m")

    @staticmethod
    def _label(kind: str) -> Words:
        return {"name": {"ar": "الاسم", "en": "Name"}, "email": {"ar": "الإيميل", "en": "Email"},
                "phone": {"ar": "رقم الموبايل", "en": "Mobile number"}, "message": {"ar": "الرسالة", "en": "Message"},
                "submit": {"ar": "إرسال", "en": "Send"}, "success": {"ar": "وصلتنا رسالتك.", "en": "We got your message."}}[kind]

    # Rows the owner put together from headings, text, photos and buttons
    def one_column(self, column: Mapping, found: list[dict], kinds: list[str]) -> None:
        head = {}
        rest, title = list(found), None
        if rest[0]["type"] == "heading":
            title = self.words(rest.pop(0), "text")
        elif self.title:
            head = self.take_title()
            title = head["title"]
        kinds = [n["type"] for n in rest]
        if kinds == ["icon_list"]:
            return self.icon_list(rest[0], title)
        if title and len(rest) >= 2 and kinds[0] == "heading" and set(kinds) == {"heading", "text"}:
            return self.questions(title, rest)
        photo = _desktop(column).get("background_image")
        images = [n for n in rest if n["type"] == "image"]
        if set(kinds) - {"text", "button", "image"} or len(images) > 1 or (photo and images):
            raise NoSection
        texts, buttons = [n for n in rest if n["type"] == "text"], [n for n in rest if n["type"] == "button"]
        body = self.html(texts)
        if photo or images:
            media = self.photo(photo) if photo else self._image(images[0])
            if media is None or not title:
                raise NoSection
            return self.add("image-with-text", "panel" if photo else "side-by-side",
                            {"title": title, "body": body, "photo": media, "actions": self.buttons(buttons)}, spacing="m")
        if buttons and title:
            return self.add("cta-band", "centered-buttons", {"title": title, "text": body, "actions": self.buttons(buttons)}, spacing="m")
        if body and not buttons:
            if not title and self.shop.whatsapp and only_whatsapp(body):
                return  # «واتساب: 010…»: the contact details beside the form say it
            return self.add("rich-text", "prose-card" if title else "prose", {"title": title, "body": body}, spacing="s")
        raise NoSection

    def _image(self, node: Mapping) -> dict | None:
        return self.photo(next(iter(self.words(node, "src").values()), None), self.words(node, "alt"))

    def icon_list(self, node: Mapping, title: Words | None) -> None:
        rows: list[dict] = []
        content = node.get("content") or {}
        for lang in self.shop.languages:
            for i, item in enumerate((content.get(lang) or {}).get("items") or []):
                while len(rows) <= i:
                    rows.append({"id": self.id(), "title": {}})
                rows[i]["title"][lang] = item.get("text") or ""
                if item.get("icon"):
                    rows[i]["icon"] = item["icon"]
        self.add("features", "icon-cards", {"title": title, "items": rows}, spacing="m", columns=3)

    def questions(self, title: Words, rest: list[dict]) -> None:
        items: list[dict] = []
        for node in rest:
            if node["type"] == "heading":
                items.append({"id": self.id(), "q": self.words(node, "text"), "nodes": []})
            else:
                items[-1]["nodes"].append(node)
        if any(not i["nodes"] or not i["q"] for i in items):
            raise NoSection
        self.add("faq", "accordion", {"title": title, "items": [
            {"id": i["id"], "q": i["q"], "a": self.html(i["nodes"])} for i in items]}, spacing="m")

    def beside_photo(self, columns: list[dict]) -> None:
        for photo_column, text_column in (columns, columns[::-1]):
            photos, texts = leaves(photo_column), leaves(text_column)
            if [n["type"] for n in photos] == ["image"] and texts and set(n["type"] for n in texts) <= {"heading", "text", "button"}:
                media = self._image(photos[0])
                headings = [n for n in texts if n["type"] == "heading"]
                if media and len(headings) <= 1:
                    title = self.words(headings[0], "text") if headings else self.take_title()["title"]
                    return self.add("image-with-text", "side-by-side", {
                        "title": title, "body": self.html(n for n in texts if n["type"] == "text"), "photo": media,
                        "actions": self.buttons(n for n in texts if n["type"] == "button")}, spacing="m")
        raise NoSection

    def cards(self, columns: list[dict]) -> None:
        """Cards side by side, each a title and its text; a card that opens with the text is somebody's words."""
        items, said = [], []
        for column in columns:
            inside = leaves(column)
            kinds = [n["type"] for n in inside]
            if kinds == ["text", "text"] and _desktop(inside[1]).get("variant") == "note":
                said.append({"id": self.id(), "quote": self.html(inside[:1]), "name": plain(self.html(inside[1:]))})
                continue
            icon = _desktop(inside.pop(0)).get("icon") if kinds[:1] == ["icon"] else None
            if [n["type"] for n in inside] not in (["heading"], ["heading", "text"], ["heading", "text", "text"]):
                raise NoSection
            items.append({"id": self.id(), "icon": icon, "title": self.words(inside[0], "text"), "text": self.html(inside[1:])})
        if said:
            self.title = self.title or NAMES["reviews"]
            if items:
                raise NoSection
            return self.add("reviews", "cards", {**self.take_title(), "items": said}, spacing="m", columns=min(3, max(2, len(said))))
        self.add("features", "icon-cards", {**self.take_title(), "items": [{k: v for k, v in i.items() if v} for i in items]},
                 spacing="m", columns=min(4, max(2, len(columns))))


def page(tree: Mapping, shop: Shop, types: Mapping, *, home: bool = False, prefix: str = "older") -> tuple[Page, dict | None]:
    """(the page as sections and what they don't show, the words of its opening for whoever builds one from them)."""
    reader = _Reader(shop, types, home=home, prefix=prefix)
    for row in tree.get("children") or []:
        if isinstance(row, dict) and _desktop(row).get("visible") is not False:
            reader.row(row)
    reader.lost_title()
    document = clean_document({**new_document("page"), "sections": reader.sections}, types)
    # A section whose words don't fit is one the new kind can't show: the owner's copy is never cut.
    wrong = {int(m.group(1)) for m in (re.match(r"sections\W+(\d+)", p.path) for p in document_problems(
        document, kind="page", template=None, types=types, site_languages=shop.languages) if not p.path.endswith(".to")) if m}
    reader.missing += [reader.names[document["sections"][i]["id"]] for i in sorted(wrong)]
    document["sections"] = [s for i, s in enumerate(document["sections"]) if i not in wrong]
    return Page(document, reader.missing), reader.hero
