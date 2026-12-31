"""The settings pages (ADR-022): each is declared by its owner, a module or a part of the platform, in
the owner's own folder. This file collects what is declared and names none of it.

  <owner>/settings.json   the declaration: "pages", "sections" and their "settings"
                          (docs/MODULE_STANDARD.md, "Settings pages")
  <owner>/settings.py     only when values are kept elsewhere than the module's own store:
                            async values(db) -> {key: value}, the keys it keeps; a "link" may have
                            one too, shown beside it
                            async save(db, changes, user), those of them that changed, already the
                            right type; it doesn't commit, and raises Refused for one it won't take.
                            An "image" comes as a new picture (picture() opens it) or "", and is kept
                            as its address
  and for the first page (home), either of
                            async now(db) -> {page id: (Arabic, English)}, how a page is set when its
                            settings aren't declared here; what is declared says so itself ("now")
                            async checks(db) -> [Check], what a shop has to finish before it works well
                            async none(db, has_none), the answer to a Check that offers one, remembered
  for all of it            here(active modules) -> bool, whether there is anything to set with these on
  for a section with a "preview" that names no "view" to draw it in the app
                            async preview(db, section id, values, lang, user) -> Preview, what these values
                            would make, saved or not; `values` holds all the person may see, by full name

A setting's full name is `<owner>.<key>`; in a section that is `each` (one value for each of the things its
page lists, as a role), `<owner>.<key>@<which>`, and its owner's values() and save() say `<key>@<which>`. An owner that is a module is there only while the module is
on: its pages, sections and settings are then absent from the answer, so the app has nothing to show,
find or open. Sections of several owners meet on one page by its id, and none imports another.
"""
from __future__ import annotations

import base64
import binascii
import importlib
import math
import re
from dataclasses import asdict, dataclass, replace
from functools import lru_cache
from pathlib import Path
from types import ModuleType
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings as deployment
from app.framework.loader import (
    PLATFORM_DIR,
    SETTING_TEXT_MAX,
    STORED_TYPES,
    code_in,
    declared_settings,
    manifest_index,
    registry,
)
from app.framework.screens import allowed, installed
from app.platform.permissions.branches import lacking

ORDER = 100  # where something that states no order goes: after what does
NOT_SENT = ("read_by", "permission", "feature", "only", "optional", "now", "now_en")  # the declaration's own, of no use to the app
SHOWN_TYPES = (*STORED_TYPES, "fact")  # they have a value; a "link" opens another screen
IMAGE_MAX = 5 * 1024 * 1024
_CLOCK = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")
_PICTURE = re.compile(r"data:(image/(?:png|jpeg|webp));base64,([A-Za-z0-9+/]+={0,2})")


class Refused(ValueError):
    """Values an owner won't take: {key: (why in Arabic, why in English)}."""

    def __init__(self, problems: dict[str, tuple[str, str]]):
        super().__init__("; ".join(ar for ar, _ in problems.values()))
        self.problems = problems


@dataclass(frozen=True)
class Check:
    """Something a shop has to finish, looked up in its data and never ticked by hand."""
    page: str
    done: bool
    name: str  # what it is called once it's done
    name_en: str
    title: str = ""  # what to do, while it isn't
    title_en: str = ""
    help: str = ""  # and what goes wrong until then
    help_en: str = ""
    none: str = ""  # what a shop taps that has none and never will ("The shop has no address")
    none_en: str = ""
    missing: tuple[str, ...] = ()  # the owner's settings on that page that are still to write, by key


@dataclass(frozen=True)
class Preview:
    """What a section's settings make, as a page to look at. In millimetres; a roll has no height."""
    html: str
    width: int
    height: int | None = None


def picture(value: str) -> tuple[bytes, str] | None:
    """What an "image" setting was given: the picture and its type; None for anything else."""
    if not (m := _PICTURE.fullmatch(value)):
        return None
    try:
        return base64.b64decode(m[2], validate=True), m[1]
    except binascii.Error:
        return None


def counted(n: int, one: str, two: str, few: str, many: str) -> str:
    """`n` of something in Arabic: خانة واحدة، خانتين، 3 خانات، 11 خانة، 103 خانات. The screens': lib/countForm.ts."""
    return one if n == 1 else two if n == 2 else f"{n} {few if 3 <= n % 100 <= 10 else many}"


@dataclass(frozen=True)
class Owner:
    id: str
    folder: Path
    module: bool  # a part of the platform has no manifest, and no store of its own for settings
    always: bool  # a module can be off; a core one and the platform's, which no shop's list names, can't
    declared: dict[str, Any]

    def code(self) -> ModuleType | None:
        """Its settings.py, when it keeps values of its own."""
        dotted = code_in(self.folder, "settings")
        return importlib.import_module(dotted) if dotted else None


@lru_cache(maxsize=1)
def owners() -> tuple[Owner, ...]:
    """Everyone who declares settings: modules, then the parts of the platform that are no module."""
    found = [Owner(mid, Path(m["_dir"]), True, bool(m.get("is_core")) or m["kind"] == "platform", declared) for mid, m in manifest_index().items()
             if (declared := declared_settings(Path(m["_dir"])))]
    parts = [Owner(f.parent.name, f.parent, False, True, declared_settings(f.parent))
             for f in sorted(PLATFORM_DIR.glob("*/settings.json")) if not (f.parent / "manifest.json").exists()]
    return (*found, *parts)


def _has_a_use(owner: Owner, active: list[str]) -> bool:
    """Its settings.py may say `here(active)`: whether what it sets is there at all with these modules on."""
    here = getattr(owner.code(), "here", None)
    return here is None or here(active)


def _here(entry: dict) -> bool:
    """`"only": "on_premise"`: an install in the shop itself; `"cloud"`: a shop on Mizan's own servers."""
    return "only" not in entry or (entry["only"] == "cloud") == (deployment.MIZAN_MODE == "cloud")


def _sent(entry: dict, **more) -> dict:
    # A need of the shop itself, one word, is answered in layout(); the one sent names a setting ("<owner>.<key>").
    return {**{k: v for k, v in entry.items() if k not in NOT_SENT and k != "settings" and not (k == "needs" and "." not in v)},
            "order": entry.get("order", ORDER), **more}


def layout(active: list[str], granted: frozenset, without: frozenset = frozenset()) -> dict:
    """The groups, pages and sections for someone holding `granted` in a workspace with `active` modules and
    features (a section may say it is part of one). A page with nothing on it for them isn't there. `without`: what
    this workspace doesn't have of what a section can need (screens.py)."""
    present = [o for o in owners() if (o.always or installed(o.id, active)) and _has_a_use(o, active)]
    pages = {p["id"]: p for o in present for p in o.declared.get("pages", []) if _here(p)}
    # A panel may hold nothing of its own but links to settings of other pages.
    linked = {at for o in present for section in o.declared.get("sections", []) if section["page"] in pages and allowed(section["permission"], granted)
              for s in section.get("settings", []) if allowed(s.get("permission"), granted) for at in s.get("also_on", [])}
    panels: dict[tuple[str, str], dict] = {}
    placed: dict[tuple[str, str], dict] = {}
    for owner in present:
        for section in owner.declared.get("sections", []):
            if section["page"] not in pages or not _here(section) or not allowed(section["permission"], granted):
                continue
            if section.get("feature") and f"{owner.id}.{section['feature']}" not in active or section.get("needs") in without:
                continue
            # Several owners may share one panel; the one that gives its "order" gives its title too, whether or not it has a row in it.
            at = (section["page"], section["id"])
            if "order" in section:
                placed[at] = _sent(section)
            rows = [_sent(s, name=f"{owner.id}.{s['key']}") for s in section.get("settings", [])
                    if _here(s) and allowed(s.get("permission"), granted)]
            if not rows and not section.get("view") and not section.get("note") and "/".join(at) not in linked:
                continue
            panel = panels.setdefault(at, {**_sent(section), "settings": []})
            panel["settings"] = sorted(panel["settings"] + rows, key=lambda s: s["order"])
            if "beside" in section:
                panel["beside"] = section["beside"]
    for at in placed.keys() & panels.keys():
        panels[at].update(placed[at])
    with_sections = {page for page, _ in panels}
    shown = [_sent(p) for p in pages.values()
             if p["id"] in with_sections or ((p.get("view") or p.get("to")) and allowed(p["permission"], granted))]
    used = {p.get("group") for p in shown}
    groups = [_sent(g) for o in present for g in o.declared.get("groups", []) if g["id"] in used]

    def in_order(entries) -> list[dict]:
        return sorted(entries, key=lambda e: e["order"])

    return {"groups": in_order(groups), "pages": in_order(shown), "sections": in_order(panels.values())}


async def _values(db: AsyncSession, owner: Owner) -> dict[str, Any]:
    values = (await registry.get_settings(db, owner.id))["values"] if owner.module else {}
    return {**values, **await _kept_there(db, owner)}


async def _kept_there(db: AsyncSession, owner: Owner) -> dict[str, Any]:
    """The values its own settings.py keeps."""
    kept = getattr(owner.code(), "values", None)
    return await kept(db) if kept else {}


def _by_owner(names) -> dict[str, dict[str, str]]:
    """{owner id: {key: full name}}"""
    out: dict[str, dict[str, str]] = {}
    for name in names:
        owner, _, key = name.partition(".")
        out.setdefault(owner, {})[key] = name
    return out


async def pages(db: AsyncSession, user) -> dict:
    """What `user` may see of the settings, with the present values."""
    from app.framework.features import open_to

    modules, features = await open_to(db, user)
    out = layout([*modules, *features], user.effective_permissions, await lacking(db))
    shown = {s["name"]: s for panel in out["sections"] for s in panel["settings"]}
    each = {s["name"] for panel in out["sections"] if panel.get("each") for s in panel["settings"]}
    named = _by_owner(shown)
    values: dict[str, Any] = {}
    for owner in owners():
        if keys := named.get(owner.id):
            kept = await _values(db, owner)
            for key, name in keys.items():
                if name in each:
                    values |= {f"{owner.id}.{k}": v for k, v in kept.items() if k.startswith(f"{key}@")}
                elif shown[name]["type"] in STORED_TYPES or key in kept:
                    values[name] = kept[key]
                elif shown[name]["type"] == "fact":
                    values[name] = shown[name]["default"]
    if tellers := [s for s in shown.values() if "told" in s]:
        from app.platform.notifications.write import names_told

        names = await names_told(db, user.tenant_id, {s["told"] for s in tellers})
        for s in tellers:
            s["told"] = names[s["told"]]
    return {**out, "values": values}


def _said(setting: dict, value: Any) -> tuple[str, str]:
    """A value in the words of its `now`: [when on, when off], or a text with {value} in it."""
    now, now_en = setting["now"], setting["now_en"]
    if setting["type"] == "boolean":
        return now[0 if value else 1], now_en[0 if value else 1]
    shown = next((o for o in setting.get("options", []) if o["value"] == value), None) or {"label": value, "label_en": value}
    return now.replace("{value}", str(shown["label"])), now_en.replace("{value}", str(shown["label_en"]))


async def home(db: AsyncSession, seen: dict) -> dict:
    """For the first page, from what `pages` answered: how each page is set now, in one line, and what
    the shop still has to finish."""
    from app.framework.activation import get_active_modules

    if not seen["pages"]:
        return {"now": {}, "checks": []}
    active = await get_active_modules(db)
    lines: dict[str, list[tuple[str, str]]] = {}
    checks: list[Check] = []
    said = {f"{o.id}.{s['key']}": s for o in owners() for panel in o.declared.get("sections", [])
            for s in panel.get("settings", []) if "now" in s}
    for owner in owners():
        if not (code := owner.code()) or not (owner.always or installed(owner.id, active)):
            continue
        if hasattr(code, "now"):
            for page, line in (await code.now(db)).items():
                lines.setdefault(page, []).append(line)
        if hasattr(code, "checks"):
            checks += [replace(c, missing=tuple(f"{owner.id}.{key}" for key in c.missing)) for c in await code.checks(db)]
    for panel in seen["sections"]:
        for s in panel["settings"]:
            if s["name"] in said:
                lines.setdefault(panel["page"], []).append(_said(said[s["name"]], seen["values"][s["name"]]))
    group = {g["id"]: g["order"] for g in seen["groups"]}
    place = {p["id"]: (group.get(p.get("group"), ORDER), p["order"]) for p in seen["pages"]}
    return {"now": {page: {"ar": " · ".join(ar for ar, _ in line if ar), "en": " · ".join(en for _, en in line if en)}
                    for page, line in lines.items() if page in place},
            "checks": [asdict(c) for c in sorted((c for c in checks if c.page in place), key=lambda c: place[c.page])]}


def problem(setting: dict, value: Any) -> tuple[str, str] | None:
    """What is wrong with `value` for the declared `setting`, in both languages. null is always
    right: it puts the setting back to its default."""
    if value is None:
        return None
    kind = setting["type"]
    if kind == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return "اكتب رقم.", "Write a number."
        if setting.get("whole") and value != int(value):
            return "اكتب رقم من غير كسور.", "Write a whole number."
        low, high = setting.get("min"), setting.get("max")
        if low is not None and value < low:
            return f"أقل حاجة {low}.", f"{low} at least."
        if high is not None and value > high:
            return f"أكتر حاجة {high}.", f"{high} at most."
        return None
    if kind in ("text", "long_text"):
        longest = setting.get("max", SETTING_TEXT_MAX)
        if isinstance(value, str) and len(value) > longest:
            return f"طويل: لحد {longest} حرف.", f"Too long: {longest} characters at most."
        right = isinstance(value, str)
    elif kind == "image":
        if value != "" and not (isinstance(value, str) and (new := picture(value)) and len(new[0]) <= IMAGE_MAX):
            return "الصورة لازم تكون PNG أو JPG أو WebP، لحد 5 ميجا.", "The picture must be a PNG, JPG or WebP, up to 5 MB."
        return None
    elif kind == "boolean":
        right = isinstance(value, bool)
    elif kind == "hours":  # "10:00-18:00", past midnight too, or ""
        ends = value.split("-") if isinstance(value, str) else []
        if value != "" and (len(ends) != 2 or not all(_CLOCK.fullmatch(end) for end in ends) or ends[0] == ends[1]):
            return "اكتب من الساعة كام لحد الساعة كام.", "Write when it starts and when it ends."
        return None
    elif kind == "many":  # "fri,sat": each once, in the order they are declared
        picked = value.split(",") if isinstance(value, str) and value else []
        if len(picked) > setting.get("max", len(setting["options"])):
            return f"أكتر حاجة {setting['max']}.", f"{setting['max']} at most."
        right = isinstance(value, str) and picked == [o["value"] for o in setting["options"] if o["value"] in picked]
    else:
        right = value in [o["value"] for o in setting["options"]]
    return None if right else ("القيمة دي مش من الاختيارات.", "This isn't one of the choices.")


def _refuse_wrong(changes: dict[str, Any], declared: dict[str, dict]) -> None:
    """A setting that isn't among the `declared` ones is a KeyError; a wrong value is Refused."""
    if unknown := [name for name in changes if name not in declared]:
        raise KeyError(unknown[0])
    if problems := {name: why for name, value in changes.items() if (why := problem(declared[name], value))}:
        raise Refused(problems)


async def preview(db: AsyncSession, user, section: str, typed: dict[str, Any], lang: str) -> Preview:
    """What the settings of `section` ("<page>/<section>") would make with what is `typed` on its page.
    Saves nothing. A section the person can't see, or one without a preview, is a KeyError."""
    seen = await pages(db, user)
    page, _, sid = section.partition("/")
    if not any(s["page"] == page and s["id"] == sid and s.get("preview") and "view" not in s["preview"] for s in seen["sections"]):
        raise KeyError(section)
    declared = {s["name"]: s for panel in seen["sections"] if panel["page"] == page for s in panel["settings"] if s["type"] in STORED_TYPES}
    typed = {n: v for n, v in typed.items() if n not in declared or v != seen["values"].get(n)}
    _refuse_wrong(typed, declared)
    values = {**seen["values"], **{n: declared[n]["default"] if v is None else v for n, v in typed.items()}}
    owner = next(o for o in owners() for s in o.declared.get("sections", []) if (s["page"], s["id"]) == (page, sid) and s.get("preview"))
    return await owner.code().preview(db, sid, values, lang, user)


async def none(db: AsyncSession, user, page: str, has_none: bool) -> None:
    """The shop's answer to a Check of `page` that offers one: it has none, or it has after all. The
    caller commits. A KeyError when nothing there asks, or the person can't see the page."""
    from app.platform.audit.service import log

    if any(p["id"] == page for p in (await pages(db, user))["pages"]):
        for owner in owners():
            code = owner.code()
            if hasattr(code, "none") and any(c.page == page and (c.none or not has_none) for c in await code.checks(db)):
                await code.none(db, has_none)
                await log(db, "settings", "change", user.id, user.full_name, changes={f"{owner.id}.none": {"from": not has_none, "to": has_none}})
                return
    raise KeyError(page)


async def save(db: AsyncSession, user, changes: dict[str, Any]) -> dict[str, Any]:
    """Save `changes` ({full name: value}), each by its owner, and return the values as they are now.
    All or none: a wrong value is Refused with its full name, and the caller rolls back; else it
    commits. A setting the person can't see is a KeyError, and so is anything from one who sees none."""
    from app.platform.audit.service import changed, log

    before = await pages(db, user)
    declared = {s["name"]: s for panel in before["sections"] for s in panel["settings"] if s["type"] in STORED_TYPES}
    open_to_them = {name: declared[of] for name in before["values"] if (of := name.partition("@")[0]) in declared}
    if not open_to_them:
        raise KeyError
    _refuse_wrong(changes, open_to_them)
    named = _by_owner(changes)
    # The platform's own first: a module's setting may be about one of them (a "beside").
    for owner in sorted(owners(), key=lambda o: o.module):
        if not (keys := named.get(owner.id)):
            continue
        mine = {key: changes[name] for key, name in keys.items()}
        code = owner.code()
        kept_there = set(await _kept_there(db, owner))
        if there := {k: open_to_them[keys[k]].get("default") if v is None else v for k, v in mine.items() if k in kept_there}:
            try:
                await code.save(db, there, user)
            except Refused as e:
                raise Refused({f"{owner.id}.{k}": why for k, why in e.problems.items()}) from None
        if rest := {k: v for k, v in mine.items() if k not in kept_there}:
            await registry.write_settings(db, owner.id, rest)
    await db.flush()
    now = (await pages(db, user))["values"]
    pictures = {name for name in changes if open_to_them[name]["type"] == "image"}
    if what := changed(before["values"], {name: now[name] for name in changes}, private=pictures):
        await log(db, "settings", "change", user.id, user.full_name, changes=what)
    return now
