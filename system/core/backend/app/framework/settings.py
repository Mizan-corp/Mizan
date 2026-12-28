"""The settings pages (ADR-022): each is declared by its owner, a module or a part of the platform, in
the owner's own folder. This file collects what is declared and names none of it.

  <owner>/settings.json   the declaration: "pages", "sections" and their "settings"
                          (docs/MODULE_STANDARD.md, "Settings pages")
  <owner>/settings.py     only when values are kept elsewhere than the module's own store:
                            async values(db) -> {key: value}, the keys it keeps; a "link" may have
                            one too, shown beside it
                            async save(db, changes, user), those of them that changed, already the
                            right type; it doesn't commit, and raises Refused for one it won't take

A setting's full name is `<owner>.<key>`. An owner that is a module is there only while the module is
on: its pages, sections and settings are then absent from the answer, so the app has nothing to show,
find or open. Sections of several owners meet on one page by its id, and none imports another.
"""
from __future__ import annotations

import importlib
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import ModuleType
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings as deployment
from app.framework.loader import (
    APP_DIR,
    PLATFORM_DIR,
    SETTING_TEXT_MAX,
    STORED_TYPES,
    declared_settings,
    manifest_index,
    registry,
)
from app.framework.screens import allowed, installed

ORDER = 100  # where something that states no order goes: after what does
NOT_SENT = ("read_by", "permission", "only", "optional")  # the declaration's own, of no use to the app
SHOWN_TYPES = (*STORED_TYPES, "fact")  # they have a value; a "link" opens another screen


class Refused(ValueError):
    """Values an owner won't take: {key: (why in Arabic, why in English)}."""

    def __init__(self, problems: dict[str, tuple[str, str]]):
        super().__init__("; ".join(ar for ar, _ in problems.values()))
        self.problems = problems


@dataclass(frozen=True)
class Owner:
    id: str
    folder: Path
    module: bool  # a part of the platform has no manifest, and no store of its own for settings
    always: bool  # a module can be off; a core one and the platform's parts can't
    declared: dict[str, Any]

    def code(self) -> ModuleType | None:
        """Its settings.py, when it keeps values of its own."""
        if not (self.folder / "settings.py").is_file():
            return None
        return importlib.import_module(".".join(("app", *self.folder.relative_to(APP_DIR).parts, "settings")))


@lru_cache(maxsize=1)
def owners() -> tuple[Owner, ...]:
    """Everyone who declares settings: modules, then the parts of the platform that are no module."""
    found = [Owner(mid, Path(m["_dir"]), True, bool(m.get("is_core")), declared) for mid, m in manifest_index().items()
             if (declared := declared_settings(Path(m["_dir"])))]
    parts = [Owner(f.parent.name, f.parent, False, True, declared_settings(f.parent))
             for f in sorted(PLATFORM_DIR.glob("*/settings.json")) if not (f.parent / "manifest.json").exists()]
    return (*found, *parts)


def _here(entry: dict) -> bool:
    """`"only": "on_premise"`: an install in the shop itself, not the cloud."""
    return entry.get("only") != "on_premise" or deployment.MIZAN_MODE != "cloud"


def _sent(entry: dict, **more) -> dict:
    return {**{k: v for k, v in entry.items() if k not in NOT_SENT and k != "settings"},
            "order": entry.get("order", ORDER), **more}


def layout(active: list[str], granted: frozenset) -> dict:
    """The groups, pages and sections for someone holding `granted` in a workspace with `active`
    modules. A page with nothing on it for them isn't there."""
    present = [o for o in owners() if o.always or installed(o.id, active)]
    pages = {p["id"]: p for o in present for p in o.declared.get("pages", []) if _here(p)}
    panels: dict[tuple[str, str], dict] = {}
    for owner in present:
        for section in owner.declared.get("sections", []):
            if section["page"] not in pages or not _here(section) or not allowed(section["permission"], granted):
                continue
            rows = [_sent(s, name=f"{owner.id}.{s['key']}") for s in section.get("settings", [])
                    if allowed(s.get("permission"), granted)]
            if not rows and not section.get("view") and not section.get("note"):
                continue
            # Several owners may share one panel; the one that gives its "order" gives its title too.
            panel = panels.setdefault((section["page"], section["id"]), {"settings": []})
            rows = sorted(panel["settings"] + rows, key=lambda s: s["order"])
            panel.update({**(_sent(section) if "order" in section or "order" not in panel else {}), "settings": rows})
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
    code = owner.code()
    return {**values, **await code.values(db)} if code else values


def _by_owner(names) -> dict[str, dict[str, str]]:
    """{owner id: {key: full name}}"""
    out: dict[str, dict[str, str]] = {}
    for name in names:
        owner, _, key = name.partition(".")
        out.setdefault(owner, {})[key] = name
    return out


async def pages(db: AsyncSession, user) -> dict:
    """What `user` may see of the settings, with the present values."""
    from app.framework.activation import get_active_modules

    out = layout(await get_active_modules(db), user.effective_permissions)
    shown = {s["name"]: s for panel in out["sections"] for s in panel["settings"]}
    named = _by_owner(shown)
    values: dict[str, Any] = {}
    for owner in owners():
        if keys := named.get(owner.id):
            kept = await _values(db, owner)
            for key, name in keys.items():
                if shown[name]["type"] in STORED_TYPES or key in kept:
                    values[name] = kept[key]
                elif shown[name]["type"] == "fact":
                    values[name] = shown[name]["default"]
    return {**out, "values": values}


def problem(setting: dict, value: Any) -> tuple[str, str] | None:
    """What is wrong with `value` for the declared `setting`, in both languages. null is always
    right: it puts the setting back to its default."""
    if value is None:
        return None
    kind = setting["type"]
    if kind == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return "اكتب رقم.", "Write a number."
        low, high = setting.get("min"), setting.get("max")
        if low is not None and value < low:
            return f"أقل حاجة {low}.", f"{low} at least."
        if high is not None and value > high:
            return f"أكتر حاجة {high}.", f"{high} at most."
        return None
    if kind in ("text", "long_text"):
        if isinstance(value, str) and len(value) > SETTING_TEXT_MAX:
            return f"طويل: لحد {SETTING_TEXT_MAX} حرف.", f"Too long: {SETTING_TEXT_MAX} characters at most."
        right = isinstance(value, str)
    elif kind == "boolean":
        right = isinstance(value, bool)
    else:
        right = value in [o["value"] for o in setting["options"]]
    return None if right else ("القيمة دي مش من الاختيارات.", "This isn't one of the choices.")


async def save(db: AsyncSession, user, changes: dict[str, Any]) -> dict[str, Any]:
    """Save `changes` ({full name: value}), each by its owner, and return the values as they are now.
    All or none: a wrong value is Refused with its full name, and the caller rolls back; else it
    commits. A setting the person can't see is a KeyError, and so is anything from one who sees none."""
    from app.platform.audit.service import log

    before = await pages(db, user)
    open_to_them = {s["name"]: s for panel in before["sections"] for s in panel["settings"] if s["type"] in STORED_TYPES}
    unknown = [name for name in changes if name not in open_to_them]
    if unknown or not open_to_them:
        raise KeyError(*unknown[:1])
    if problems := {name: why for name, value in changes.items() if (why := problem(open_to_them[name], value))}:
        raise Refused(problems)
    named = _by_owner(changes)
    for owner in owners():
        if not (keys := named.get(owner.id)):
            continue
        mine = {key: changes[name] for key, name in keys.items()}
        code = owner.code()
        kept_there = set(await code.values(db)) if code else set()
        if there := {k: open_to_them[keys[k]].get("default") if v is None else v for k, v in mine.items() if k in kept_there}:
            try:
                await code.save(db, there, user)
            except Refused as e:
                raise Refused({f"{owner.id}.{k}": why for k, why in e.problems.items()}) from None
        if rest := {k: v for k, v in mine.items() if k not in kept_there}:
            await registry.write_settings(db, owner.id, rest)
    await db.flush()
    now = (await pages(db, user))["values"]
    if changed := {n: {"from": before["values"][n], "to": now[n]} for n in changes if before["values"][n] != now[n]}:
        await log(db, "settings", "change", user.id, user.full_name, changes=changed)
    return now
