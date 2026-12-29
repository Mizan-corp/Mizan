"""The registry as JSON Schema plus editor hints: the one description the editor builds its forms
from (ADR-021 D3). There is no TypeScript copy of the schema.

Kinds carry `x-` keywords for the editor (labels, field order, limits, marks, tokens). Required
fields are marked `x-required`, not JSON Schema `required`, because a draft may be unfinished:
completeness is a publish check.
"""
from __future__ import annotations

from collections.abc import Iterable

from app.framework.manifest import PAGE_ICONS

from .declare import SectionType, Variant

# What the editor calls each motion slot and each preset of it (declare.MOTION_SLOTS).
MOTION_NAMES: dict[str, dict[str, str]] = {key: {"ar": ar, "en": en} for key, ar, en in (
    ("entrance", "لما القسم يظهر", "As the section comes in"), ("stagger", "العناصر ورا بعض", "Items one after another"),
    ("hover", "لما الماوس يقف عليه", "Under the mouse"), ("scroll", "مع نزول الصفحة", "As the page scrolls"),
    ("pointer", "مع حركة الماوس", "Following the mouse"), ("chrome", "الشريط مع النزول", "The bar as the page scrolls"),
    ("signature", "حركة القسم", "The section's own motion"),
    ("fade", "يظهر بهدوء", "Fades in"), ("rise", "يطلع من تحت", "Rises"), ("scale", "يكبر", "Grows"), ("clip-reveal", "يتكشف", "Is uncovered"),
    ("line-reveal", "سطر سطر", "Line by line"), ("items", "العناصر", "The items"), ("menu", "القايمة", "The menu"), ("lift", "يترفع", "Lifts"),
    ("zoom", "الصورة تقرّب", "The photo zooms"), ("arrow-nudge", "السهم يتحرك", "The arrow moves"), ("underline-grow", "خط يتمد تحته", "A line grows below"),
    ("photo-settle", "الصورة تستقر", "The photo settles"), ("parallax-soft", "الصورة أبطأ من الصفحة", "The photo moves slower than the page"),
    ("progress", "مع التقدّم", "With the reading"), ("tilt", "يميل", "Tilts"), ("spotlight", "نور تحت الماوس", "A light under the mouse"),
    ("magnetic", "ينجذب للماوس", "Drawn to the mouse"), ("glass-on-scroll", "زجاجي بعد النزول", "Glass after scrolling"),
    ("hide-on-scroll", "يختفي مع النزول", "Hides while scrolling down"), ("marquee", "شريط ماشي", "A running strip"), ("autoplay", "بيقلب لوحده", "Turns by itself"),
    ("sticky-stack", "كروت فوق بعض", "Cards that stack"), ("book-3d", "كتاب بيلف", "A turning book"), ("counter", "أرقام بتعد", "Numbers that count"))}

JSON_SCHEMA = "https://json-schema.org/draft/2020-12/schema"


def _object(fields: dict, schema_id: str | None = None) -> dict:
    out = {"$schema": JSON_SCHEMA, "type": "object", "additionalProperties": False,
           "properties": {k: kind.schema() for k, kind in fields.items()}, "x-order": list(fields)}
    if schema_id:
        out["$id"] = schema_id
    return out


def _variant(v: Variant) -> dict:
    return {
        "id": v.id, "name": v.name, "renders": list(v.renders),
        "items_max": v.items_max, "motion": {k: list(p) for k, p in v.motion.slots.items()},
        "runtime": list(v.runtime), "phone_alternative": v.phone_alternative, "above_fold": v.above_fold,
    }


def type_schema(t: SectionType) -> dict:
    return {
        "id": t.id, "version": t.version, "name": dict(t.name), "group": t.group, "module": t.module,
        "content": _object(t.content, f"mizan:site-section/{t.id}/v{t.version}/content"),
        "settings": _object(t.settings, f"mizan:site-section/{t.id}/v{t.version}/settings"),
        "data": {slot: {"sources": list(d.sources), "modes": list(d.modes), "limit": d.limit, "by_hand": d.by_hand}
                 for slot, d in t.data.items()},
        "variants": [_variant(v) for v in t.live_variants],
        "motion_slots": {k: list(v) for k, v in t.motion_slots().items()},
        "states": list(t.states), "seo": list(t.seo), "allowed_in": list(t.allowed_in),
        "headings": dict(t.headings), "presets": [dict(p) for p in t.presets],
    }


def registry_schema(types: Iterable[SectionType]) -> dict:
    """`icons`: the drawings of the icons an owner picks from, by id."""
    from ..icons import icon

    return {"schema": 2, "types": [type_schema(t) for t in sorted(types, key=lambda t: (t.group, t.id))],
            "motion": MOTION_NAMES, "icons": {name: str(icon(name)) for name in PAGE_ICONS}}
