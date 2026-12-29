"""One section of a schema-2 document, checked against its type (ADR-021 D2, D5).

`section_problems` checks a stored section; `clean_section` sanitizes what the owner typed before
a save; `switch_variant` changes the layout and nothing else; `upgrade_section` runs a type's
migrations in memory; `hidden_fields` lists what the current variant does not draw («مش ظاهر في
الشكل ده»).
"""
from __future__ import annotations

import copy
import re
from collections.abc import Iterator, Mapping

from .declare import BINDING_MODES, SectionType, Variant
from .kinds import CAN_WAIT, ERROR, ITEM_ID, LANGUAGE, SECTION_ID, SOURCE, Check, List, Problem, _exact_keys, _join

SECTION_KEYS = ("id", "type", "type_version", "variant", "variant_phone", "content", "data", "settings",
                "show_on", "languages", "motion", "origin", "retired")
DEVICES = ("phone", "computer")


class UpgradeError(ValueError):
    pass


def upgrade_section(t: SectionType, section: dict) -> dict:
    """The section at its type's current version: each migration from its stored version on, as
    pure functions over a copy. The stored section is never changed (D5: never written on read)."""
    out = copy.deepcopy(section)
    version = out.get("type_version")
    if not isinstance(version, int) or isinstance(version, bool) or not 1 <= version <= t.version:
        raise UpgradeError(f"{t.id} has no version {version!r}")
    while version < t.version:
        out = t.migrations[version](copy.deepcopy(out))
        if not isinstance(out, dict):
            raise UpgradeError(f"{t.id} migration {version} did not return a section")
        version += 1
        out["type_version"] = version
    return out


def live_variant(t: SectionType, variant_id) -> Variant | None:
    """The variant a stored id draws with: itself, or what replaced it."""
    v = t.variant(variant_id) if isinstance(variant_id, str) else None
    seen = set()
    while v is not None and v.replaced_by and v.id not in seen:
        seen.add(v.id)
        v = t.variant(v.replaced_by)
    return v


def switch_variant(t: SectionType, section: dict, variant_id: str) -> dict:
    """The same section in another layout. Content, items, data and settings stay exactly as they
    are; what the new variant does not draw is kept and listed by `hidden_fields`."""
    v = t.variant(variant_id)
    if v is None or v.replaced_by:
        raise ValueError(f"{variant_id!r} isn't a current variant of {t.id}")
    out = copy.deepcopy(section)
    out["variant"] = v.id
    if out.get("variant_phone") == v.id:
        out["variant_phone"] = None
    return out


def hidden_fields(t: SectionType, section: dict) -> dict:
    """What the section holds that its variant does not show: fields with a value it does not
    render, and per list the number of items beyond what it shows."""
    v = live_variant(t, section.get("variant"))
    content = section.get("content") or {}
    if v is None:
        return {"fields": [], "items": {}}
    drawn = set(v.renders)
    phone = live_variant(t, section.get("variant_phone"))
    if phone is not None:
        drawn |= set(phone.renders)
    fields = [k for k, kind in t.content.items() if k not in drawn and not kind.is_empty(content.get(k))]
    items = {}
    for k, kind in t.content.items():
        cap = v.capacity(k)
        if isinstance(kind, List) and k in drawn and cap is not None and isinstance(content.get(k), list):
            if len(content[k]) > cap:
                items[k] = len(content[k]) - cap
    return {"fields": fields, "items": items}


def clean_section(t: SectionType, section: dict) -> dict:
    """A copy with every rich text sanitized, as a save stores it."""
    out = copy.deepcopy(section)
    content = out.get("content")
    if isinstance(content, dict):
        out["content"] = {k: (t.content[k].clean(v) if k in t.content else v) for k, v in content.items()}
    return out


def _slot_pattern(slot: str) -> re.Pattern:
    return re.compile("^" + re.escape(slot).replace(r"\*", ITEM_ID.pattern.strip("^$")) + "$")


def _data_problems(t: SectionType, data, path: str) -> list[Problem]:
    if not isinstance(data, dict):
        return [Problem(path, "must map content slots to bindings")]
    out: list[Problem] = []
    for key, binding in data.items():
        where = _join(path, key)
        slot = next((s for p, s in t.data.items() if _slot_pattern(p).match(key)), None)
        if slot is None:
            out.append(Problem(where, "isn't a slot this type can bind to records"))
            continue
        if not isinstance(binding, dict):
            out.append(Problem(where, "must be a binding {source, mode, …}"))
            continue
        bad = _exact_keys(binding, where, {"source", "mode", "query", "ids", "limit"}, {"source", "mode"})
        if bad:
            out += bad
            continue
        if not (isinstance(binding["source"], str) and SOURCE.match(binding["source"])) or binding["source"] not in slot.sources:
            out.append(Problem(_join(where, "source"), f"must be one of {', '.join(slot.sources)}"))
        if binding["mode"] not in slot.modes or binding["mode"] not in BINDING_MODES:
            out.append(Problem(_join(where, "mode"), f"must be one of {', '.join(slot.modes)}"))
        if "query" in binding and not isinstance(binding["query"], dict):
            out.append(Problem(_join(where, "query"), "must be an object"))
        ids = binding.get("ids")
        if ids is not None and not (isinstance(ids, list) and len(ids) <= slot.limit
                                    and all(isinstance(i, str) and 0 < len(i) <= 64 for i in ids)):
            out.append(Problem(_join(where, "ids"), f"must be at most {slot.limit} record ids"))
        limit = binding.get("limit")
        if limit is not None and not (isinstance(limit, int) and not isinstance(limit, bool) and 1 <= limit <= slot.limit):
            out.append(Problem(_join(where, "limit"), f"must be from 1 to {slot.limit}"))
    return out


def _languages(section: dict, site_languages, path: str) -> tuple[tuple[str, ...] | None, list[Problem]]:
    value = section.get("languages")
    if value is None:
        return (tuple(site_languages) if site_languages is not None else None), []
    if not (isinstance(value, list) and value and len(set(value)) == len(value)
            and all(isinstance(x, str) and LANGUAGE.match(x) for x in value)):
        return None, [Problem(path, "must list the languages the section appears in, at least one")]
    if site_languages is not None:
        # A language the site no longer offers is kept, as copy is: switching it back on restores
        # the section there. Only the site's languages are checked for copy.
        shown = tuple(x for x in value if x in site_languages)
        if not shown:
            return (), [Problem(path, "the section appears in none of the site's languages", CAN_WAIT)]
        return shown, []
    return tuple(value), []


def _words(value, languages=None) -> Iterator[str]:
    """Every text a visitor reads in this value, in these languages (None: any), without its tags."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if not isinstance(inner, str):
                yield from _words(inner, languages)
            elif LANGUAGE.match(key) and (languages is None or key in languages):
                yield " ".join(re.sub(r"<[^>]+>", " ", inner).split())
    elif isinstance(value, list):
        for inner in value:
            yield from _words(inner, languages)


def _at(value, steps: list[str]):
    """What is at `steps` in a preset's content; `*` is every item of a list."""
    if not steps:
        return [value]
    inner = value if steps[0] == "*" else [value.get(steps[0])] if isinstance(value, dict) else []
    return [found for one in inner or [] for found in _at(one, steps[1:])]


def example_words(t: SectionType) -> set[str]:
    """What this type's ready-made sections say only to show where the shop's own words go: a preset names those fields
    in `example`. The rest of its words are ones a shop can keep."""
    return {words for preset in t.presets for path in preset.get("example") or []
            for value in _at(preset.get("content") or {}, path.split(".")) for words in _words(value)}


def section_problems(section, types: Mapping[str, SectionType], *, site_languages=None,
                     publish: bool = False, path: str = "") -> list[Problem]:
    """What is wrong with one stored section; [] when it is fine. `types`: the types this site may
    use. `site_languages`: None accepts any language code. `publish`: also report what stops
    publishing (`must`) or is listed in the checklist (`can_wait`), for the fields the variant draws."""
    if not isinstance(section, dict):
        return [Problem(path, "must be an object")]
    out = [Problem(_join(path, k), "isn't a section field") for k in section if k not in SECTION_KEYS]
    if not (isinstance(section.get("id"), str) and SECTION_ID.match(section["id"])):
        out.append(Problem(_join(path, "id"), "must look like s_7f3a9c2e1b (s_ plus 8–16 lower-case letters or digits)"))
    t = types.get(section.get("type")) if isinstance(section.get("type"), str) else None
    if t is None:
        return [*out, Problem(_join(path, "type"), "isn't a section type this site offers")]
    try:
        section = upgrade_section(t, section)
    except UpgradeError as err:
        return [*out, Problem(_join(path, "type_version"), str(err))]
    except Exception as err:  # a broken migration is reported, not raised into a save
        return [*out, Problem(_join(path, "type_version"), f"could not be upgraded: {type(err).__name__}")]

    v = live_variant(t, section.get("variant"))
    if v is None:
        out.append(Problem(_join(path, "variant"), f"isn't a variant of {t.id}"))
    phone = section.get("variant_phone")
    phone_v = None
    if phone is not None:
        phone_v = live_variant(t, phone)
        if phone_v is None or not phone_v.phone_alternative:
            out.append(Problem(_join(path, "variant_phone"), "must be a variant of this type made for phones"))
        elif v is not None and phone_v.id == v.id:
            out.append(Problem(_join(path, "variant_phone"), "is the same as the variant"))

    languages, bad = _languages(section, site_languages, _join(path, "languages"))
    out += [p for p in bad if publish or p.level == ERROR]
    drawn = set(v.renders if v else ()) | set(phone_v.renders if phone_v else ())
    content = section.get("content", {})
    if not isinstance(content, dict):
        out.append(Problem(_join(path, "content"), "must be an object"))
    else:
        cpath = _join(path, "content")
        out += [Problem(_join(cpath, k), f"isn't a field of {t.id}") for k in content if k not in t.content]
        for key, kind in t.content.items():
            check = Check(languages=languages, publish=publish and key in drawn)
            out += kind.problems(content.get(key), _join(cpath, key), check)
        if publish and not example_words(t).isdisjoint(_words({k: v for k, v in content.items() if k in drawn}, languages)):
            out.append(Problem(path, "still has our example words", CAN_WAIT))

    settings = section.get("settings", {})
    if not isinstance(settings, dict):
        out.append(Problem(_join(path, "settings"), "must be an object"))
    else:
        spath = _join(path, "settings")
        out += [Problem(_join(spath, k), f"isn't a setting of {t.id}") for k in settings if k not in t.settings]
        for key, kind in t.settings.items():
            if settings.get(key) is not None:
                out += kind.problems(settings[key], _join(spath, key), Check())

    out += _data_problems(t, section.get("data", {}), _join(path, "data"))

    show_on = section.get("show_on", list(DEVICES))
    if not isinstance(show_on, list) or len(set(show_on)) != len(show_on) or any(d not in DEVICES for d in show_on):
        out.append(Problem(_join(path, "show_on"), "must list phone, computer or both"))
    elif not show_on:
        out.append(Problem(_join(path, "show_on"), "a section hidden everywhere can't be saved; delete it instead"))

    motion = section.get("motion", {})
    slots = t.motion_slots()
    if not isinstance(motion, dict):
        out.append(Problem(_join(path, "motion"), "must be an object"))
    else:
        for slot, value in motion.items():
            where = _join(_join(path, "motion"), slot)
            if slot not in slots:
                out.append(Problem(where, f"isn't a motion slot of {t.id}"))
            elif value not in ("theme", "off", *slots[slot]):
                out.append(Problem(where, f"must be theme, off or one of {', '.join(slots[slot])}"))

    origin = section.get("origin")
    if origin is not None and not (isinstance(origin, dict) and set(origin) <= {"kit", "role", "hash"} and all(
            isinstance(x, str) and 0 < len(x) <= 128 for x in origin.values())):
        out.append(Problem(_join(path, "origin"), "must be {kit, role, hash}"))
    if not isinstance(section.get("retired", {}), dict):
        out.append(Problem(_join(path, "retired"), "must be an object"))
    return out
