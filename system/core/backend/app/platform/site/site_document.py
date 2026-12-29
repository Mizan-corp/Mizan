"""The site document (ADR-021 D7): what belongs to the whole site rather than one page.

One row of `site_pages` per workspace with `kind = 'site'`, drafted and published like every
other document, so it shares their revisions, draft snapshots, restore and the one «انشر» press:

    {"schema": 2,
     "theme": {"id": "classic", "overrides": {...}, "reduce_motion"?},   the owner's own on top (D8)
     "identity": {"name", "tagline"?, "logo"?, "logo_on_dark"?, "icon"?, "share_image"?},
     "languages": {"list": ["ar", "en"], "default": "ar"},
     "search_engines": false,                       «يظهر في جوجل», off by default (D11)
     "analytics": {"ga4"?, "meta_pixel"?},          ids only (D12)
     "shell": {<home | page | template>: {...}},    phone shell defaults per kind of page (D6)
     "menus": {<key>: {"name"?, "items": [...]}}}   header, drawers, footer and tab bar (C28)

It never holds markup, and the only colours are the owner's four (`theme.overrides`): every other
one is worked out from them so it reads (tokens.site_surfaces). It is checked with the section content kinds, so a problem carries the path the editor
jumps to. Today's `site_settings` stays what schema-1 pages render until the reset (PLAN M1-38).
"""
from __future__ import annotations

import json
import re
from typing import Any

from . import themes, tokens, typefaces
from .documents import MAX_DOCUMENT_BYTES, SCHEMA, TEMPLATES
from .sections.kinds import (
    CAN_WAIT,
    ITEM_ID,
    LANGUAGE,
    MENU_KEY,
    MUST,
    Bool,
    Check,
    Choice,
    Icon,
    Kind,
    Link,
    List,
    Media,
    Options,
    Problem,
    Text,
    _exact_keys,
    _join,
)

SITE_KIND = "site"
THEMES = tuple(themes.themes())  # the theme packages, in the order an owner sees them (themes.py)
MAX_LANGUAGES = 6
MAX_MENUS = 8
GA4 = re.compile(r"^G-[A-Z0-9]{4,15}$")
META_PIXEL = re.compile(r"^[0-9]{6,20}$")
SHELL_PLACES = ("home", "page", *TEMPLATES)
SHELL_ACTIONS = ("search", "share", "filter")


class Fields(Kind):
    """A fixed group of named fields: an object with exactly these keys, each optional."""
    kind = "fields"

    def __init__(self, fields: dict[str, Kind], **kw):
        super().__init__(optional=True, **kw)
        self.fields = dict(fields)

    def problems(self, value, path, check):
        if value is None:
            return []
        if not isinstance(value, dict):
            return [Problem(path, "must be an object")]
        out = _exact_keys(value, path, set(self.fields))
        for key, kind in self.fields.items():
            out += kind.problems(value.get(key), _join(path, key), check)
        return out

    def json_schema(self):
        return {"type": "object", "additionalProperties": False, "x-order": list(self.fields),
                "properties": {k: v.schema() for k, v in self.fields.items()}}


class Pattern(Kind):
    """One string in a fixed format, such as an analytics id."""
    kind = "pattern"

    def __init__(self, pattern: re.Pattern, example: str, **kw):
        super().__init__(**kw)
        self.pattern, self.example = pattern, example

    def problems(self, value, path, check):
        if value is None:
            return self.required_problem(value, path, check)
        if isinstance(value, str) and self.pattern.fullmatch(value):
            return []
        return [Problem(path, f"must look like {self.example}")]

    def json_schema(self):
        return {"type": "string", "pattern": self.pattern.pattern, "examples": [self.example]}


def _menu_link() -> dict[str, Kind]:
    return {"link": Link(40, styles=("link",), label={"ar": "اللينك", "en": "Link"}), "icon": Icon(optional=True, label={"ar": "أيقونة", "en": "Icon"})}


# The owner's own on top of the theme (D8, M1-12); what is absent stays the theme's.
OVERRIDES = Fields({
    **{seed: Pattern(tokens.HEX, "#0097D1", optional=True) for seed in tokens.SEEDS},
    "workspace_colors": Bool(optional=True),  # the workspace's colours, under any of the four above
    "arabic": Choice(*typefaces.for_script("arabic"), optional=True),
    "latin": Choice(*typefaces.for_script("latin"), optional=True),
    "motion": Choice("lively", "calm", "none", optional=True),
    "smooth_scroll": Bool(optional=True),
})
THEME = Fields({
    "id": Choice(*THEMES, default="classic"), "overrides": OVERRIDES,
    "reduce_motion": Bool(optional=True),  # «قلّل الحركة لكل الزوار»: whatever the theme or a section says
})
IDENTITY = Fields({
    "name": Text(60, optional=True, label={"ar": "اسم الموقع", "en": "Site name"}),  # checked below: required in the default language only
    "tagline": Text(120, optional=True, label={"ar": "سطر عن المحل", "en": "A line about the shop"}),
    "logo": Media(optional=True, label={"ar": "اللوجو", "en": "Logo"}),
    # for `ink` and `brand` surfaces and dark themes
    "logo_on_dark": Media(optional=True, label={"ar": "اللوجو على خلفية غامقة", "en": "Logo on a dark background"}),
    # square: favicon and the installed app (PWA)
    "icon": Media(optional=True, label={"ar": "الأيقونة المربعة (في المتصفح وعلى الموبايل)", "en": "Square icon (in the browser and on phones)"}),
    "share_image": Media(optional=True, label={"ar": "الصورة اللي بتظهر لما اللينك يتبعت", "en": "The photo shown when a link is sent"}),
})
ANALYTICS = Fields({
    "ga4": Pattern(GA4, "G-AB12CD34EF", optional=True),
    "meta_pixel": Pattern(META_PIXEL, "123456789012345", optional=True),
})
SHELL = Fields({
    "app_bar": Choice("home", "inner", optional=True),
    "title": Choice("page", "record", "site", "none", optional=True),
    "actions": Options(*SHELL_ACTIONS, max=2, optional=True),
    "back": Choice("history", "parent", optional=True),
    "bottom_bar": Choice("tabs", "buy", "total", "submit", "none", optional=True),
    "tab": Pattern(ITEM_ID, "i_home", optional=True),  # the lit item of the tab bar's `tabs`
    "whatsapp": Bool(optional=True),
})
MENU = Fields({
    "name": Text(40, optional=True),
    "items": List({**_menu_link(), "children": List(_menu_link(), max=24, label={"ar": "تحتها", "en": "Below it"})}, max=12,
                  label={"ar": "اللينكات", "en": "Links"}),
})
DOCUMENT_KEYS = ("schema", "theme", "identity", "languages", "search_engines", "analytics", "shell", "menus")


def describe() -> dict:
    """What the editor's forms for the whole site offer: the themes and typefaces there are, and the fields of the identity
    and of a menu."""
    return {
        "themes": [{"id": key, "name": {"ar": theme["name"], "en": theme["name_en"]},
                    "says": {"ar": theme["description"], "en": theme["description_en"]},
                    "colors": {seed: theme["colors"].get(seed) for seed in tokens.SEEDS}}
                   for key, theme in themes.themes().items()],
        "typefaces": [{"id": key, "name": face.family, "scripts": list(face.scripts)} for key, face in typefaces.TYPEFACES.items()],
        "identity": IDENTITY.schema(), "menu": MENU.fields["items"].schema()}


def default_site_document(name: str | None = None, languages: tuple[str, ...] = ("ar", "en")) -> dict:
    """A new site: the first theme, the workspace's name in the default language, Arabic and
    English, hidden from search engines, no analytics, empty menus, the platform's shell."""
    return {
        "schema": SCHEMA,
        "theme": {"id": themes.FIRST, "overrides": {}},
        "identity": {"name": {languages[0]: name.strip()[:60]}} if name and name.strip() else {},
        "languages": {"list": list(languages), "default": languages[0]},
        "search_engines": False,
        "analytics": {},
        "shell": {},
        "menus": {"main": {"items": []}, "footer": {"items": []}},
    }


def languages_of(doc: Any) -> tuple[str, ...] | None:
    """The site's languages, the default first; None when the document has no valid list."""
    value = doc.get("languages") if isinstance(doc, dict) else None
    if _languages_problems(value, "languages"):
        return None
    rest = [x for x in value["list"] if x != value["default"]]
    return (value["default"], *rest)


def _languages_problems(value: Any, path: str) -> list[Problem]:
    if not isinstance(value, dict):
        return [Problem(path, 'must be {"list": [...], "default": ...}')]
    out = _exact_keys(value, path, {"list", "default"}, {"list", "default"})
    if out:
        return out
    codes = value["list"]
    if not (isinstance(codes, list) and codes and len(set(codes)) == len(codes)
            and all(isinstance(x, str) and LANGUAGE.match(x) for x in codes)):
        return [Problem(_join(path, "list"), "must list language codes like ar and en, each once")]
    if len(codes) > MAX_LANGUAGES:
        return [Problem(_join(path, "list"), f"holds at most {MAX_LANGUAGES} languages")]
    if value["default"] not in codes:
        return [Problem(_join(path, "default"), "must be one of the site's languages")]
    return []


def _shell_problems(value: Any, check: Check) -> list[Problem]:
    if not isinstance(value, dict):
        return [Problem("shell", "must be an object")]
    out: list[Problem] = []
    for place, settings in value.items():
        if place not in SHELL_PLACES:
            out.append(Problem(_join("shell", place), "isn't a kind of page: home, page or a template name"))
        else:
            out += SHELL.problems(settings if settings is not None else {}, _join("shell", place), check)
    return out


def _menus_problems(value: Any, check: Check) -> list[Problem]:
    if not isinstance(value, dict):
        return [Problem("menus", "must be an object")]
    out = [Problem("menus", f"holds at most {MAX_MENUS} menus")] if len(value) > MAX_MENUS else []
    for key, menu in value.items():
        if not MENU_KEY.match(key):
            out.append(Problem(_join("menus", key), "isn't a menu name (lower-case letters, digits and _)"))
        elif not isinstance(menu, dict):
            out.append(Problem(_join("menus", key), "must be an object"))
        else:
            out += MENU.problems(menu, _join("menus", key), check)
    return out


def site_document_problems(doc: Any, *, publish: bool = False) -> list[Problem]:
    """What is wrong with a site document; [] when it is fine. As for pages, `error` refuses a
    save, `must` refuses publishing and `can_wait` is listed. Copy is checked in the document's
    own languages."""
    if not isinstance(doc, dict):
        return [Problem("", "the site document must be a JSON object")]
    out = [Problem(k, "isn't a field of the site document") for k in doc if k not in DOCUMENT_KEYS]
    if doc.get("schema") != SCHEMA:
        return [*out, Problem("schema", f"must be {SCHEMA}")]
    if len(json.dumps(doc, ensure_ascii=False).encode()) > MAX_DOCUMENT_BYTES:
        return [*out, Problem("", f"the site document holds at most {MAX_DOCUMENT_BYTES // 1000} KB")]
    out += _languages_problems(doc.get("languages"), "languages")
    languages = languages_of(doc)
    check = Check(languages=languages, publish=publish)
    out += THEME.problems(doc.get("theme"), "theme", check)
    if publish and doc.get("theme") is None:
        out.append(Problem("theme", "is required", MUST))
    out += IDENTITY.problems(doc.get("identity"), "identity", check)
    out += ANALYTICS.problems(doc.get("analytics"), "analytics", check)
    if doc.get("search_engines") is not None:
        out += Bool().problems(doc["search_engines"], "search_engines", check)
    if doc.get("shell") is not None:
        out += _shell_problems(doc["shell"], check)
    if doc.get("menus") is not None:
        out += _menus_problems(doc["menus"], check)
    if publish and languages:
        name = (doc.get("identity") or {}).get("name") if isinstance(doc.get("identity"), dict) else None
        name = name if isinstance(name, dict) else {}
        for n, lang in enumerate(languages):
            if not (isinstance(name.get(lang), str) and name[lang].strip()):
                out.append(Problem(_join("identity.name", lang), "is empty in the site's main language", MUST) if n == 0
                           else Problem(_join("identity.name", lang), "is empty; the main language's name is shown", CAN_WAIT))
    return out


def site_document_schema() -> dict:
    """The site document as JSON Schema with the editor hints the section types carry."""
    languages = {"type": "object", "additionalProperties": False, "required": ["list", "default"], "properties": {
        "list": {"type": "array", "items": {"type": "string", "pattern": LANGUAGE.pattern},
                 "minItems": 1, "maxItems": MAX_LANGUAGES, "uniqueItems": True},
        "default": {"type": "string", "pattern": LANGUAGE.pattern}}}
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema", "$id": f"mizan:site-document/v{SCHEMA}",
        "type": "object", "additionalProperties": False, "required": ["schema"], "x-order": list(DOCUMENT_KEYS),
        "properties": {
            "schema": {"const": SCHEMA},
            "theme": THEME.schema(),
            "identity": IDENTITY.schema(),
            "languages": languages,
            "search_engines": {"type": "boolean", "default": False},
            "analytics": ANALYTICS.schema(),
            "shell": {"type": "object", "propertyNames": {"enum": list(SHELL_PLACES)},
                      "additionalProperties": SHELL.schema()},
            "menus": {"type": "object", "maxProperties": MAX_MENUS, "propertyNames": {"pattern": MENU_KEY.pattern},
                      "additionalProperties": MENU.schema()},
        },
    }
