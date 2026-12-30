"""The kinds a section type's content and settings are built from (ADR-021 D2).

A kind checks one stored value, cleans what the owner typed (rich text only) and describes itself
as JSON Schema for the editor. Nothing here reads the database: links to pages and records are
checked for shape here and for existence at publish, by the document checks.

Problems have a level:
- `error`: the value has the wrong shape; a save is refused;
- `must`: the section cannot be published like this (a required field is empty in a site language);
- `can_wait`: listed in the publish checklist only (missing alt text).
"""
from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass
from typing import Any

import nh3

from app.framework.manifest import PAGE_ICONS, page_url
from app.platform.site.outside_links import allowed_outside

LANGUAGE = re.compile(r"^[a-z]{2,3}$")
MENU_KEY = re.compile(r"^[a-z][a-z0-9_]{1,23}$")
ITEM_ID = re.compile(r"^i_[a-z0-9]{4,16}$")
SECTION_ID = re.compile(r"^s_[a-z0-9]{8,16}$")
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
SOURCE = re.compile(r"^[a-z][a-z0-9_]{0,31}\.[a-z][a-z0-9_]{0,47}$")  # inventory.products
# The templates a link can open, with their routes (D6, D11): those with an address of their own.
# A product, category, service or article is opened through a `record` target instead.
TEMPLATE_ROUTES = {
    "home": "/", "shop": "/shop", "search": "/search", "cart": "/cart", "checkout": "/checkout",
    "service-list": "/services", "booking": "/book", "track": "/track", "article-list": "/blog",
    "account": "/account", "wishlist": "/wishlist", "compare": "/compare",
}
UPLOAD = re.compile(r"^/uploads/[A-Za-z0-9_-][A-Za-z0-9/_.-]{0,400}$")
MONEY = re.compile(r"^\d{1,10}(\.\d{1,2})?$")
TOKEN = re.compile(r"\{([a-z][a-z0-9_.]{0,63})\}")
PHONE = re.compile(r"^\+?[0-9][0-9 ]{2,19}$")
EMAIL = re.compile(r"^[^@\s<>\"']{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$")

# Section tones a theme defines (D8); a section picks a surface, never a colour.
SURFACES = ("default", "paper", "soft", "ink", "brand")
LINK_STYLES = ("primary", "secondary", "link", "whatsapp")
LINK_TARGETS = ("page", "template", "record", "anchor", "whatsapp", "phone", "email", "map", "outside")

# Rich text marks (D2): bold, italic, link and line break everywhere; `long` adds lists,
# h3/h4 and quotes. Paragraphs are always allowed.
_MARKS = frozenset({"p", "br", "strong", "b", "em", "i", "a"})
_LONG = _MARKS | {"ul", "ol", "li", "h3", "h4", "blockquote"}
_TAG = re.compile(r"<[^>]*>")

ERROR, MUST, CAN_WAIT = "error", "must", "can_wait"


@dataclass(frozen=True)
class Problem:
    path: str
    message: str
    level: str = ERROR

    def __str__(self) -> str:
        return f"{self.path}: {self.message}" if self.path else self.message


@dataclass(frozen=True)
class Check:
    """What a value is checked against. `languages`: the languages the section appears in, which
    publishing needs copy for (None skips completeness). Copy in other well-formed languages is
    kept, so a language switched off and on again loses nothing. `publish`: also report what stops
    or delays publishing."""
    languages: tuple[str, ...] | None = None
    publish: bool = False


def _join(path: str, key: str | int) -> str:
    return f"{path}.{key}" if path else str(key)


class Kind:
    """One field. `optional=False` makes it required at publish, never at save: a draft may be
    unfinished."""
    kind = "kind"

    def __init__(self, *, optional: bool = False, label: dict[str, str] | None = None):
        self.optional = optional
        self.label = label

    def problems(self, value: Any, path: str, check: Check) -> list[Problem]:
        raise NotImplementedError

    def is_empty(self, value: Any) -> bool:
        return value is None

    def clean(self, value: Any) -> Any:
        return value

    def json_schema(self) -> dict:
        raise NotImplementedError

    def schema(self) -> dict:
        out = {**self.json_schema(), "x-kind": self.kind}
        if not self.optional:
            out["x-required"] = True
        if self.label:
            out["x-label"] = dict(self.label)
        return out

    def required_problem(self, value: Any, path: str, check: Check) -> list[Problem]:
        if check.publish and not self.optional and self.is_empty(value):
            return [Problem(path, "is required", MUST)]
        return []


def _languages_schema(max_len: int, **extra) -> dict:
    return {"type": "object", "propertyNames": {"pattern": LANGUAGE.pattern},
            "additionalProperties": {"type": "string", "maxLength": max_len, **extra}}


def _per_language(value: Any, path: str, check: Check, *, max_len: int, one_line: bool,
                  measure=len) -> list[Problem]:
    if not isinstance(value, dict):
        return [Problem(path, 'must be text per language, like {"ar": "…", "en": "…"}')]
    out: list[Problem] = []
    for lang, text in value.items():
        where = _join(path, lang)
        if not isinstance(lang, str) or not LANGUAGE.match(lang):
            out.append(Problem(where, "isn't a language code"))
        if not isinstance(text, str):
            out.append(Problem(where, "must be text"))
        elif measure(text) > max_len:
            out.append(Problem(where, f"is longer than {max_len} characters"))
        elif one_line and ("\n" in text or "\r" in text):
            out.append(Problem(where, "must be one line"))
    return out


def _missing_languages(value: Any, path: str, check: Check, level: str, message: str) -> list[Problem]:
    if not check.publish or check.languages is None:
        return []
    value = value if isinstance(value, dict) else {}
    return [Problem(_join(path, lang), message, level) for lang in check.languages
            if not (isinstance(value.get(lang), str) and value[lang].strip())]


class Text(Kind):
    kind = "text"

    def __init__(self, max: int = 120, one_language: bool = False, **kw):
        super().__init__(**kw)
        self.max = max
        self.one_language = one_language  # somebody's own words or name: publishing needs no translation of them

    def is_empty(self, value):
        return not isinstance(value, dict) or not any(isinstance(v, str) and v.strip() for v in value.values())

    def problems(self, value, path, check):
        if value is None:
            return self.required_problem(value, path, check)
        out = _per_language(value, path, check, max_len=self.max, one_line=True)
        if not out and self.one_language:
            return self.required_problem(value, path, check)
        if not out and not self.optional:
            out += _missing_languages(value, path, check, MUST, "is empty in this language")
        return out

    def json_schema(self):
        return {**_languages_schema(self.max), "x-max": self.max}


class TokenText(Text):
    """Text that may carry the tokens the type declares, such as {shop.phone}."""
    kind = "token_text"

    def __init__(self, max: int = 120, tokens: tuple[str, ...] = (), **kw):
        super().__init__(max, **kw)
        self.tokens = tuple(tokens)

    def problems(self, value, path, check):
        out = super().problems(value, path, check)
        if isinstance(value, dict):
            for lang, text in value.items():
                for name in TOKEN.findall(text) if isinstance(text, str) else ():
                    if name not in self.tokens:
                        out.append(Problem(_join(path, lang), f"{{{name}}} isn't a token this field offers"))
        return out

    def json_schema(self):
        return {**super().json_schema(), "x-tokens": list(self.tokens)}


def _visible_length(markup: str) -> int:
    return len(_TAG.sub("", markup))


class RichText(Kind):
    """Sanitized HTML per language. `max` counts the visible characters, not the markup."""
    kind = "rich_text"

    def __init__(self, max: int = 400, long: bool = False, one_language: bool = False, **kw):
        super().__init__(**kw)
        self.max = max
        self.one_language = one_language
        self.long = long

    @property
    def tags(self) -> frozenset[str]:
        return _LONG if self.long else _MARKS

    def is_empty(self, value):
        return not isinstance(value, dict) or not any(
            isinstance(v, str) and _TAG.sub("", v).strip() for v in value.values())

    def clean(self, value):
        if not isinstance(value, dict):
            return value
        return {lang: self.sanitize(text) if isinstance(text, str) else text for lang, text in value.items()}

    def sanitize(self, markup: str) -> str:
        def attribute(tag, name, val):
            return val if name == "href" and page_url(val, "href") else None

        return nh3.clean(markup, tags=set(self.tags), attributes={"a": {"href"}}, attribute_filter=attribute,
                         url_schemes={"https", "http", "mailto", "tel"}, link_rel=None, strip_comments=True)

    def problems(self, value, path, check):
        if value is None:
            return self.required_problem(value, path, check)
        out = _per_language(value, path, check, max_len=self.max, one_line=False, measure=_visible_length)
        if not out:
            for lang, text in value.items():
                if self.sanitize(text) != text:
                    out.append(Problem(_join(path, lang), "holds markup that isn't allowed here"))
        if not out and self.one_language:
            return self.required_problem(value, path, check)
        if not out and not self.optional:
            out += _missing_languages(value, path, check, MUST, "is empty in this language")
        return out

    def json_schema(self):
        return {**_languages_schema(self.max * 8), "x-max": self.max, "x-marks": sorted(self.tags)}


def _exact_keys(value: dict, path: str, allowed: set[str], required: set[str] = frozenset()) -> list[Problem]:
    out = [Problem(_join(path, k), "isn't a field here") for k in value if k not in allowed]
    out += [Problem(_join(path, k), "is missing") for k in sorted(required) if k not in value]
    return out


class Media(Kind):
    """An uploaded photo or video with its focal point and alt text per language."""
    kind = "media"

    def __init__(self, kinds: tuple[str, ...] = ("image",), **kw):
        super().__init__(**kw)
        self.kinds = tuple(kinds)

    def problems(self, value, path, check):
        if value is None:
            return self.required_problem(value, path, check)
        if not isinstance(value, dict):
            return [Problem(path, "must be a media object")]
        out = _exact_keys(value, path, {"file", "kind", "focal", "alt", "by_lang"}, {"file", "kind"})
        if "file" in value and not (isinstance(value["file"], str) and UPLOAD.match(value["file"])
                                    and ".." not in value["file"]):
            out.append(Problem(_join(path, "file"), "must be a file uploaded to this site"))
        if "kind" in value and value["kind"] not in self.kinds:
            out.append(Problem(_join(path, "kind"), f"must be one of {', '.join(self.kinds)}"))
        focal = value.get("focal")
        if focal is not None and not (isinstance(focal, list) and len(focal) == 2 and all(
                isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1 for v in focal)):
            out.append(Problem(_join(path, "focal"), "must be two numbers from 0 to 1"))
        if "alt" in value:
            out += _per_language(value["alt"], _join(path, "alt"), check, max_len=200, one_line=True)
        by_lang = value.get("by_lang")
        if by_lang is not None:
            if not isinstance(by_lang, dict):
                out.append(Problem(_join(path, "by_lang"), "must be one file per language"))
            else:
                for lang, alt in by_lang.items():
                    where = _join(_join(path, "by_lang"), lang)
                    if not (isinstance(alt, dict) and set(alt) == {"file"} and isinstance(alt["file"], str)
                            and UPLOAD.match(alt["file"]) and ".." not in alt["file"]):
                        out.append(Problem(where, "must be {\"file\": an uploaded file}"))
        if not out and value.get("kind") == "image":
            out += _missing_languages(value.get("alt"), _join(path, "alt"), check, CAN_WAIT, "has no alt text")
        return out

    def json_schema(self):
        text = _languages_schema(200)
        return {"type": "object", "required": ["file", "kind"], "additionalProperties": False, "properties": {
            "file": {"type": "string", "pattern": UPLOAD.pattern},
            "kind": {"enum": list(self.kinds)},
            "focal": {"type": "array", "items": {"type": "number", "minimum": 0, "maximum": 1},
                      "minItems": 2, "maxItems": 2},
            "alt": text,
            "by_lang": {"type": "object", "additionalProperties": {
                "type": "object", "required": ["file"], "additionalProperties": False,
                "properties": {"file": {"type": "string", "pattern": UPLOAD.pattern}}}},
        }}


# Each target kind: its own fields and which of them it needs.
_TARGETS: dict[str, tuple[set[str], set[str]]] = {
    "page": ({"page"}, {"page"}),
    "template": ({"template"}, {"template"}),
    "record": ({"source", "id"}, {"source", "id"}),
    "anchor": ({"section"}, {"section"}),
    "whatsapp": ({"text"}, set()),
    "phone": ({"number"}, set()),
    "email": ({"address"}, set()),
    "map": (set(), set()),
    "outside": ({"url"}, {"url"}),
}


def _target_problems(to: Any, path: str, check: Check) -> list[Problem]:
    if not isinstance(to, dict) or to.get("kind") not in _TARGETS:
        return [Problem(path, f"must name a target kind: {', '.join(LINK_TARGETS)}")]
    fields, needed = _TARGETS[to["kind"]]
    out = _exact_keys(to, path, fields | {"kind"}, needed)
    if out:
        return out
    k = to["kind"]
    bad = {
        "page": lambda: not (isinstance(to["page"], str) and UUID.match(to["page"])),
        "template": lambda: to["template"] not in TEMPLATE_ROUTES,
        "record": lambda: not (isinstance(to["source"], str) and SOURCE.match(to["source"])
                               and isinstance(to["id"], str) and 0 < len(to["id"]) <= 64),
        "anchor": lambda: not (isinstance(to["section"], str) and SECTION_ID.match(to["section"])),
        "phone": lambda: "number" in to and not (isinstance(to["number"], str) and PHONE.match(to["number"])),
        "email": lambda: "address" in to and not (isinstance(to["address"], str) and EMAIL.match(to["address"])),
        "outside": lambda: not allowed_outside(to["url"]),
    }.get(k, lambda: False)
    if bad():
        what = {"outside": "isn't on the list of outside addresses a site may link to",
                "template": f"isn't one a link can open: {', '.join(TEMPLATE_ROUTES)}"}.get(k, "isn't valid")
        return [Problem(path, f"the {k} target {what}")]
    if k == "whatsapp" and "text" in to:
        return _per_language(to["text"], _join(path, "text"), check, max_len=500, one_line=False)
    return []


class Link(Kind):
    """A button or link: a label per language, a target resolved at render, and a style."""
    kind = "link"

    def __init__(self, label_max: int = 60, styles: tuple[str, ...] = LINK_STYLES, needs_label: bool = True, **kw):
        super().__init__(**kw)
        self.label_max = label_max
        self.styles = tuple(styles)
        self.needs_label = needs_label

    def problems(self, value, path, check):
        if value is None:
            return self.required_problem(value, path, check)
        if not isinstance(value, dict):
            return [Problem(path, "must be a link object")]
        out = _exact_keys(value, path, {"label", "to", "style"}, {"to"})
        if "to" in value:
            out += _target_problems(value["to"], _join(path, "to"), check)
        if "label" in value:
            out += _per_language(value["label"], _join(path, "label"), check, max_len=self.label_max, one_line=True)
        if "style" in value and value["style"] not in self.styles:
            out.append(Problem(_join(path, "style"), f"must be one of {', '.join(self.styles)}"))
        if not out and self.needs_label:
            out += _missing_languages(value.get("label"), _join(path, "label"), check, MUST, "has no label in this language")
        return out

    def json_schema(self):
        field_schemas = {
            "page": {"type": "string", "pattern": UUID.pattern},
            "template": {"enum": list(TEMPLATE_ROUTES)},
            "source": {"type": "string", "pattern": SOURCE.pattern},
            "id": {"type": "string", "maxLength": 64},
            "section": {"type": "string", "pattern": SECTION_ID.pattern},
            "text": _languages_schema(500),
            "number": {"type": "string", "pattern": PHONE.pattern},
            "address": {"type": "string", "pattern": EMAIL.pattern},
            "url": {"type": "string", "format": "uri", "x-trusted-outside": True},
        }
        targets = []
        for k, (fields, needed) in _TARGETS.items():
            props = {"kind": {"const": k}, **{f: field_schemas[f] for f in sorted(fields)}}
            targets.append({"type": "object", "required": ["kind", *sorted(needed)],
                            "additionalProperties": False, "properties": props})
        return {"type": "object", "required": ["to"], "additionalProperties": False, "properties": {
            "label": _languages_schema(self.label_max), "to": {"oneOf": targets},
            "style": {"enum": list(self.styles), "x-names": _named(self.styles)}}, "x-targets": list(LINK_TARGETS),
            "x-words": self.label_max if self.needs_label else 0}


class Icon(Kind):
    kind = "icon"

    def __init__(self, icons: tuple[str, ...] = PAGE_ICONS, **kw):
        super().__init__(**kw)
        self.icons = tuple(icons)

    def problems(self, value, path, check):
        if value is None:
            return self.required_problem(value, path, check)
        return [] if value in self.icons else [Problem(path, "isn't an icon of the platform set")]

    def json_schema(self):
        return {"enum": list(self.icons)}


# What the editor calls each option, whichever choice offers it; a number is its own name.
OPTION_NAMES: dict[str, dict[str, str]] = {key: {"ar": ar, "en": en} for key, ar, en in (
    ("default", "زي الصفحة", "As the page"), ("paper", "أبيض", "White"), ("soft", "هادي", "Soft"), ("ink", "غامق", "Dark"),
    ("brand", "لون المحل", "Shop colour"), ("auto", "تلقائي", "Automatic"), ("s", "صغيرة", "Small"), ("m", "متوسطة", "Medium"),
    ("l", "كبيرة", "Large"), ("start", "أول السطر", "At the start"), ("end", "آخر السطر", "At the end"),
    ("landscape", "بالعرض", "Landscape"), ("square", "مربعة", "Square"), ("portrait", "بالطول", "Portrait"),
    ("photo", "صورة", "Photo"), ("list", "قايمة", "List"), ("example", "مثال", "Example"), ("book", "غلاف كتاب", "Book cover"),
    ("narrow", "ضيق", "Narrow"), ("normal", "عادي", "Normal"), ("tablet", "التابلت", "Tablets"), ("desktop", "الكمبيوتر", "Computers"),
    ("light", "فاتح", "Light"), ("dark", "غامق", "Dark"), ("screen", "طول الشاشة", "The whole screen"), ("green", "أخضر", "Green"),
    ("amber", "أصفر", "Amber"), ("none", "من غير", "None"), ("name", "الاسم", "Name"), ("phone", "الهاتف", "Phone"),
    ("email", "الإيميل", "Email"), ("text", "سطر", "One line"), ("long_text", "كلام طويل", "Long text"), ("choice", "اختيار", "A choice"),
    ("date", "تاريخ", "Date"), ("consent", "موافقة", "Consent"), ("whatsapp", "واتساب", "WhatsApp"), ("address", "العنوان", "Address"),
    ("hours", "المواعيد", "Opening hours"), ("socials", "حسابات التواصل", "Social accounts"), ("search", "البحث", "Search"),
    ("language", "اللغة", "Language"), ("account", "الحساب", "Account"), ("saved", "المحفوظات", "Saved"), ("compare", "المقارنة", "Compare"),
    ("cart", "السلة", "Cart"), ("primary", "زرار أساسي", "Main button"), ("secondary", "زرار تاني", "Second button"), ("link", "كلام بلينك", "Text link"))}


def _named(options) -> dict:
    return {str(o): OPTION_NAMES[o] for o in options if o in OPTION_NAMES}


class Choice(Kind):
    kind = "choice"

    def __init__(self, *options, default=None, **kw):
        super().__init__(**kw)
        if not options:
            raise ValueError("a choice needs options")
        self.options = tuple(options)
        self.default = default

    def problems(self, value, path, check):
        if value is None:
            return self.required_problem(value, path, check)
        return [] if value in self.options else [
            Problem(path, f"must be one of {', '.join(map(str, self.options))}")]

    def json_schema(self):
        out = {"enum": list(self.options), "x-names": _named(self.options)}
        if self.default is not None:
            out["default"] = self.default
        return out


class Options(Kind):
    """Some of a fixed set of options, each at most once, in the owner's order."""
    kind = "options"

    def __init__(self, *options: str, max: int, **kw):
        super().__init__(**kw)
        self.options, self.max = tuple(options), max

    def problems(self, value, path, check):
        if value is None:
            return self.required_problem(value, path, check)
        if not (isinstance(value, list) and all(v in self.options for v in value) and len(set(value)) == len(value)):
            return [Problem(path, f"must list some of {', '.join(self.options)}, each once")]
        if len(value) > self.max:
            return [Problem(path, f"holds at most {self.max}")]
        return []

    def json_schema(self):
        return {"type": "array", "items": {"enum": list(self.options), "x-names": _named(self.options)}, "uniqueItems": True,
                "maxItems": self.max}


class Menu(Kind):
    """One of the site document's menus, by its name (D7): the owner edits its links once, for every
    part of the site that shows it."""
    kind = "menu"

    def problems(self, value, path, check):
        if value is None:
            return self.required_problem(value, path, check)
        return [] if isinstance(value, str) and MENU_KEY.match(value) else [Problem(path, "must be a menu's name")]

    def json_schema(self):
        return {"type": "string", "pattern": MENU_KEY.pattern, "examples": ["main"]}


class Surface(Choice):
    """The section's tone from the theme (D8)."""
    kind = "surface"

    def __init__(self, default: str = "default", **kw):
        super().__init__(*SURFACES, default=default, **kw)


class Bool(Kind):
    kind = "bool"

    def __init__(self, default: bool | None = None, **kw):
        super().__init__(**kw)
        self.default = default

    def problems(self, value, path, check):
        if value is None:
            return self.required_problem(value, path, check)
        return [] if isinstance(value, bool) else [Problem(path, "must be true or false")]

    def json_schema(self):
        out: dict = {"type": "boolean"}
        if self.default is not None:
            out["default"] = self.default
        return out


class Number(Kind):
    kind = "number"

    def __init__(self, min: float | None = None, max: float | None = None, integer: bool = False,
                 unit: str | None = None, default: float | None = None, **kw):
        super().__init__(**kw)
        self.min, self.max, self.integer, self.unit, self.default = min, max, integer, unit, default

    def problems(self, value, path, check):
        if value is None:
            return self.required_problem(value, path, check)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or (self.integer and not isinstance(value, int)):
            return [Problem(path, "must be a whole number" if self.integer else "must be a number")]
        if (self.min is not None and value < self.min) or (self.max is not None and value > self.max):
            return [Problem(path, f"must be from {self.min} to {self.max}")]
        return []

    def json_schema(self):
        out: dict = {"type": "integer" if self.integer else "number"}
        if self.min is not None:
            out["minimum"] = self.min
        if self.max is not None:
            out["maximum"] = self.max
        if self.unit:
            out["x-unit"] = self.unit
        if self.default is not None:
            out["default"] = self.default
        return out


class Duration(Number):
    kind = "duration"

    def __init__(self, unit: str = "minutes", max: int = 100_000, **kw):
        super().__init__(min=0, max=max, integer=True, unit=unit, **kw)


class Money(Kind):
    """An amount in the shop's currency (D14), stored as a decimal string so it is never a float."""
    kind = "money"

    def problems(self, value, path, check):
        if value is None:
            return self.required_problem(value, path, check)
        return [] if isinstance(value, str) and MONEY.match(value) else [
            Problem(path, 'must be an amount like "1999" or "1999.50"')]

    def json_schema(self):
        return {"type": "string", "pattern": MONEY.pattern}


class Date(Kind):
    kind = "date"

    def problems(self, value, path, check):
        if value is None:
            return self.required_problem(value, path, check)
        try:
            _dt.date.fromisoformat(value)
            ok = isinstance(value, str) and len(value) == 10
        except (TypeError, ValueError):
            ok = False
        return [] if ok else [Problem(path, "must be a date like 2026-12-25")]

    def json_schema(self):
        return {"type": "string", "format": "date"}


class Time(Kind):
    kind = "time"

    def problems(self, value, path, check):
        if value is None:
            return self.required_problem(value, path, check)
        ok = isinstance(value, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", value) is not None
        return [] if ok else [Problem(path, "must be a time like 09:30")]

    def json_schema(self):
        return {"type": "string", "pattern": r"^([01]\d|2[0-3]):[0-5]\d$"}


class Record(Kind):
    """One ERP record the owner picked, from the sources the type allows."""
    kind = "record"

    def __init__(self, sources: tuple[str, ...], **kw):
        super().__init__(**kw)
        self.sources = tuple(sources)

    def problems(self, value, path, check):
        if value is None:
            return self.required_problem(value, path, check)
        if not isinstance(value, dict):
            return [Problem(path, "must be {source, id}")]
        out = _exact_keys(value, path, {"source", "id"}, {"source", "id"})
        if not out and value["source"] not in self.sources:
            out.append(Problem(_join(path, "source"), f"must be one of {', '.join(self.sources)}"))
        if not out and not (isinstance(value["id"], str) and 0 < len(value["id"]) <= 64):
            out.append(Problem(_join(path, "id"), "isn't a record id"))
        return out

    def json_schema(self):
        return {"type": "object", "required": ["source", "id"], "additionalProperties": False, "properties": {
            "source": {"enum": list(self.sources)}, "id": {"type": "string", "maxLength": 64}}}


class List(Kind):
    """Repeatable items, each with an `id` (i_…) and the item's fields. `min` applies at publish,
    `max` always. An item may hold one more list of plain kinds, never deeper."""
    kind = "list"

    def __init__(self, item: dict[str, Kind], min: int = 0, max: int = 20, **kw):
        super().__init__(**kw)
        self.item, self.min, self.max = dict(item), min, max

    def is_empty(self, value):
        return not value

    def clean(self, value):
        if not isinstance(value, list):
            return value
        return [{k: (self.item[k].clean(v) if k in self.item else v) for k, v in it.items()}
                if isinstance(it, dict) else it for it in value]

    def problems(self, value, path, check):
        if value is None:
            value = []
        if not isinstance(value, list):
            return [Problem(path, "must be a list")]
        out: list[Problem] = []
        if len(value) > self.max:
            out.append(Problem(path, f"holds at most {self.max} items"))
        if check.publish and len(value) < self.min:
            out.append(Problem(path, f"needs at least {self.min} items", MUST))
        seen: set[str] = set()
        for n, it in enumerate(value):
            where = _join(path, n)
            if not isinstance(it, dict):
                out.append(Problem(where, "must be an object"))
                continue
            iid = it.get("id")
            if not (isinstance(iid, str) and ITEM_ID.match(iid)):
                out.append(Problem(_join(where, "id"), "must look like i_k2m9 (i_ plus 4–16 lower-case letters or digits)"))
            elif iid in seen:
                out.append(Problem(_join(where, "id"), "is used twice in this list"))
            else:
                seen.add(iid)
            out += [Problem(_join(where, k), "isn't a field of this item") for k in it if k != "id" and k not in self.item]
            for key, kind in self.item.items():
                out += kind.problems(it.get(key), _join(where, key), check)
        return out

    def json_schema(self):
        props = {"id": {"type": "string", "pattern": ITEM_ID.pattern}}
        props.update({k: v.schema() for k, v in self.item.items()})
        return {"type": "array", "maxItems": self.max, "x-min": self.min, "x-order": list(self.item),
                "items": {"type": "object", "required": ["id"], "additionalProperties": False, "properties": props}}
