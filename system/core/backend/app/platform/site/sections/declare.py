"""How a section type is declared, once, in code (ADR-021 D3).

A type folder's `section.py` defines `SECTION = SectionType(...)`. The registry loads it, reads
its presets and fixtures, and refuses a declaration that `declaration_problems` finds fault with.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .kinds import Bool, Choice, Kind, List, Number, Text

TYPE_ID = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")
VARIANT_ID = TYPE_ID
FIELD = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
GROUP = re.compile(r"^[a-z][a-z-]{1,23}$")
ALLOWED_IN = re.compile(r"^(page|template:(\*|[a-z][a-z0-9-]{1,31})|group:(\*|[a-z][a-z0-9-]{1,31}))$")
SEO = re.compile(r"^[A-Z][A-Za-z]{2,40}$")

# Motion slots and their presets (D9). `theme` and `off` are stored values, not presets.
MOTION_SLOTS: dict[str, tuple[str, ...]] = {
    "entrance": ("none", "fade", "rise", "scale", "clip-reveal", "line-reveal"),
    "stagger": ("off", "items", "menu"),
    "hover": ("none", "lift", "zoom", "arrow-nudge", "underline-grow"),
    "scroll": ("none", "photo-settle", "parallax-soft", "progress"),
    "pointer": ("none", "tilt", "spotlight", "magnetic"),
    "chrome": ("none", "glass-on-scroll", "hide-on-scroll"),  # the header's and the app bar's (D9)
    "signature": ("marquee", "autoplay", "sticky-stack", "book-3d", "counter"),
}
# The public runtime's modules a variant may need (D10).
RUNTIME_MODULES = ("core", "nav", "motion", "smooth-scroll", "overlay", "carousel", "gallery", "cart",
                   "search", "listing", "saved", "forms", "consent", "analytics", "pwa", "share", "editor-bridge")
STATES = ("ready", "empty", "unavailable", "loading", "refused", "sent")  # the last two: a form after a post
BINDING_MODES = ("query", "pick", "route", "context")
SETTING_KINDS = (Choice, Bool, Number)


class Slots:
    """The motion slots a variant supports, each with the presets it allows."""

    def __init__(self, **slots: tuple[str, ...]):
        self.slots = {name: tuple(presets) for name, presets in slots.items()}

    def __repr__(self) -> str:
        return f"Slots({self.slots!r})"


@dataclass
class Variant:
    """One designed layout of a type. Every variant reads the type's content; `renders` names the
    fields it draws, `items_max` how many items of a list it shows (one number for every list, or
    per list)."""
    id: str
    renders: tuple[str, ...]
    name: dict[str, str] | None = None
    items_max: int | dict[str, int] | None = None
    motion: Slots = field(default_factory=Slots)
    runtime: tuple[str, ...] = ()
    phone_alternative: bool = False
    replaced_by: str | None = None
    above_fold: bool = False

    def capacity(self, list_field: str) -> int | None:
        if isinstance(self.items_max, dict):
            return self.items_max.get(list_field)
        return self.items_max


@dataclass
class DataSlot:
    """A content slot that may be bound to ERP records through a provider (D19)."""
    sources: tuple[str, ...]
    modes: tuple[str, ...] = ("query", "pick")
    limit: int = 24
    # False: only records fill it (products have a price and a stock nobody types into a page).
    by_hand: bool = True


@dataclass
class SectionType:
    id: str
    version: int
    name: dict[str, str]
    group: str
    content: dict[str, Kind]
    variants: list[Variant]
    settings: dict[str, Kind] = field(default_factory=dict)
    data: dict[str, DataSlot] = field(default_factory=dict)
    states: tuple[str, ...] = ("ready",)
    seo: tuple[str, ...] = ()
    allowed_in: tuple[str, ...] = ("page", "template:*")
    headings: dict[str, str] = field(default_factory=dict)
    migrations: dict[int, Callable[[dict], dict]] = field(default_factory=dict)
    # The phone shell's setting that picks the variant on each page (site/shell.py), over the stored one.
    variant_from: str | None = None
    # Its empty `title` is the page's own (or its record's).
    title_from_page: bool = False
    # Filled by the registry: the module that ships the type (None: the platform), its presets,
    # its fixtures (one per schema version) and the folder its variant templates are read from.
    module: str | None = None
    presets: list[dict] = field(default_factory=list)
    fixtures: dict[int, dict] = field(default_factory=dict)
    folder: Path | None = None

    def variant(self, variant_id: str) -> Variant | None:
        return next((v for v in self.variants if v.id == variant_id), None)

    @property
    def live_variants(self) -> list[Variant]:
        return [v for v in self.variants if not v.replaced_by]

    def motion_slots(self) -> dict[str, tuple[str, ...]]:
        """Every slot some variant declares, with every preset some variant allows in it. A
        section keeps its motion choices across a variant switch; the renderer uses a choice
        only when the current variant allows it, and the theme's otherwise."""
        out: dict[str, list[str]] = {}
        for v in self.variants:
            for slot, presets in v.motion.slots.items():
                out.setdefault(slot, [])
                out[slot] += [p for p in presets if p not in out[slot]]
        return {k: tuple(v) for k, v in out.items()}

    def settings_defaults(self) -> dict:
        return {k: kind.default for k, kind in self.settings.items() if getattr(kind, "default", None) is not None}


def _bilingual(value) -> bool:
    return isinstance(value, dict) and all(isinstance(value.get(k), str) and value[k] for k in ("ar", "en"))


def _fields_problems(fields: dict, where: str, depth: int) -> list[str]:
    out: list[str] = []
    if not isinstance(fields, dict) or not fields:
        return [f"{where}: needs at least one field"]
    for key, kind in fields.items():
        if not isinstance(key, str) or not FIELD.match(key) or key == "id":
            out.append(f"{where}.{key}: isn't a field name (a-z, digits, _; not 'id')")
        if not isinstance(kind, Kind):
            out.append(f"{where}.{key}: isn't a content kind")
            continue
        if isinstance(kind, List):
            if depth >= 2:
                out.append(f"{where}.{key}: lists nest at most two levels")
                continue
            if not 0 <= kind.min <= kind.max:
                out.append(f"{where}.{key}: min must be from 0 to max")
            out += _fields_problems(kind.item, f"{where}.{key}[]", depth + 1)
    return out


def _field_at(t: SectionType, path: str) -> Kind | None:
    head, _, rest = path.partition(".")
    kind = t.content.get(head)
    if rest:
        return kind.item.get(rest) if isinstance(kind, List) else None
    return kind


def declaration_problems(t: SectionType, folder: str | None = None) -> list[str]:
    """What is wrong with a type's declaration; [] when it can be registered."""
    if not isinstance(t, SectionType):
        return ["SECTION must be a SectionType"]
    where = f"section type {t.id!r}"
    out: list[str] = []
    if not isinstance(t.id, str) or not TYPE_ID.match(t.id) or len(t.id) > 40:
        out.append(f"{where}: the id must be lower-case words joined by '-'")
    elif folder is not None and folder != t.id.replace("-", "_"):
        out.append(f"{where}: its folder must be named {t.id.replace('-', '_')!r}")
    if not isinstance(t.version, int) or isinstance(t.version, bool) or t.version < 1:
        out.append(f"{where}: version must be a whole number from 1")
    elif set(t.migrations) != set(range(1, t.version)) or not all(callable(f) for f in t.migrations.values()):
        out.append(f"{where}: migrations must chain every version to {t.version} ({{1: up_1_to_2, …}})")
    if not _bilingual(t.name):
        out.append(f"{where}: name needs Arabic and English")
    if not isinstance(t.group, str) or not GROUP.match(t.group):
        out.append(f"{where}: group must be a short lower-case word")
    out += _fields_problems(t.content, f"{where} content", 0)

    for key, kind in t.settings.items():
        if not FIELD.match(key):
            out.append(f"{where} settings.{key}: isn't a setting name")
        if not isinstance(kind, SETTING_KINDS):
            out.append(f"{where} settings.{key}: settings are bounded choices, true/false or numbers")
        elif getattr(kind, "default", None) is None and not kind.optional:
            out.append(f"{where} settings.{key}: needs a default")

    lists = {k for k, v in t.content.items() if isinstance(v, List)}
    ids: set[str] = set()
    for v in t.variants:
        vw = f"{where} variant {v.id!r}"
        if not isinstance(v, Variant) or not isinstance(v.id, str) or not VARIANT_ID.match(v.id):
            out.append(f"{vw}: the id must be lower-case words joined by '-'")
            continue
        if v.id in ids:
            out.append(f"{vw}: declared twice")
        ids.add(v.id)
        if v.name is not None and not _bilingual(v.name):
            out.append(f"{vw}: name needs Arabic and English")
        out += [f"{vw}: renders {f!r}, which isn't a content field" for f in v.renders if f not in t.content]
        caps = v.items_max if isinstance(v.items_max, dict) else {}
        out += [f"{vw}: items_max names {f!r}, which isn't a list" for f in caps if f not in lists]
        for slot, presets in v.motion.slots.items():
            if slot not in MOTION_SLOTS:
                out.append(f"{vw}: {slot!r} isn't a motion slot")
            else:
                out += [f"{vw}: {p!r} isn't a {slot} preset" for p in presets if p not in MOTION_SLOTS[slot]]
        out += [f"{vw}: {m!r} isn't a runtime module" for m in v.runtime if m not in RUNTIME_MODULES]
    live = {v.id for v in t.live_variants}
    if not live:
        out.append(f"{where}: needs at least one variant")
    for v in t.variants:
        if v.replaced_by is not None and v.replaced_by not in live:
            out.append(f"{where} variant {v.id!r}: replaced_by must name a current variant")

    out += [f"{where}: {s!r} isn't a state" for s in t.states if s not in STATES]
    if "ready" not in t.states:
        out.append(f"{where}: every type renders the 'ready' state")
    out += [f"{where}: allowed_in {a!r} isn't page, template:<kind> or group:<name>"
            for a in t.allowed_in if not ALLOWED_IN.match(a)]
    out += [f"{where}: {s!r} isn't a JSON-LD type name" for s in t.seo if not SEO.match(s)]
    for path, level in t.headings.items():
        if not isinstance(_field_at(t, path), Text):
            out.append(f"{where}: heading {path!r} isn't a text field")
        elif level != ("h3" if "." in path else "h2"):
            out.append(f"{where}: heading {path!r} is {'h3 (an item title)' if '.' in path else 'h2 (the section title)'}")
    for path, slot in t.data.items():
        if slot.by_hand and _field_at(t, path.replace(".*", "")) is None:
            out.append(f"{where}: data slot {path!r} isn't a content field")
        out += [f"{where}: data slot {path!r} mode {m!r} isn't a binding mode" for m in slot.modes if m not in BINDING_MODES]
    return out
