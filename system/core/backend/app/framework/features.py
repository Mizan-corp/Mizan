"""What a module can also do, on or off (features), and what it does in one of several ways (variations): ADR-024.

A module declares them in its manifest and holds their code. What belongs to a feature points to it: `"feature": "attendance"`
on a screen, a widget, a permission or a settings section, and it is there while the feature is on. A workspace's picks are rows of `workspace_choices`,
and no row means what the manifest says, so an update turns nothing on or off in any shop.

    "features":   [{"id": "attendance", "name": "…", "name_en": "…", "opens": "…", "opens_en": "…", "default": "on",
                    "open_work": true, "stays": "…", "stays_en": "…",      # or "stays": false
                    "per": "branch", "needs": ["finance", "hr.advances"],       # these two may be left out
                    "why_on": "…"}],                       # for something new that starts on: why no live shop's work changes
    "variations": [{"id": "visit", "name": "…", "name_en": "…", "for": "person", "default": "general"}],
    "retired":    ["old_id"]                     # merged once, removed since, never used again

An option of a variation is a folder with an option.json ({"name", "name_en", "needs", "suggests"}) and its own code:
options/<variation>/<option>/ in the variation's module, options/<module>.<variation>/<option>/ in another one.

    on = await features.of_workspace(db)
    on.has("hr.attendance")                             # one per branch: on.has("clinic.waiting", visit.branch_id)
    on.option("clinic.visit", visit.doctor_id)
    dependencies=[Depends(require_feature("hr.attendance"))]            # 404 with "code": "feature_off"
    LISTENERS = {"visit.closed": of_feature("lab", on_visit_closed)}    # a feature of the listener's own module
    await features.turn(db, "hr.attendance", False, user)               # the one way to turn one on or off
"""
from __future__ import annotations

import functools
import importlib
import json
import re
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import Depends, HTTPException
from sqlalchemy import DateTime, ForeignKey, String, func, select, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.core.exceptions import Refusal
from app.db.base import Base, get_db
from app.framework.loader import code_in, declared_settings, manifest_index, module_dirs
from app.platform.permissions.branches import called, readable
from app.platform.tenancy.context import TenantScoped, bound_tenant_id, current_tenant_id

ID = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
PLACES = ("company", "branch", "person", "device")
FEATURE_KEYS = {"id", "name", "name_en", "opens", "opens_en", "per", "default", "needs", "open_work", "stays", "stays_en", "why_on"}
VARIATION_KEYS = {"id", "name", "name_en", "for", "default", "otherwise"}
OPTION_KEYS = {"name", "name_en", "needs", "suggests"}
# What undoes or corrects must run after the feature is off too, so it is never part of one (D6).
UNDOES = re.compile(r"(\.(cancelled|reversed|reopened|returned)|^import\.undoing)$")
_UNSAID: Any = object()
_HELD = "features"


class WorkspaceChoice(TenantScoped, Base):
    """One pick of a workspace: a feature on or off, or the option of a variation."""
    __tablename__ = "workspace_choices"

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), primary_key=True)  # hr.attendance
    # The workspace's own id for the company, else a branch's or a user's.
    place_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    value: Mapped[str] = mapped_column(String(32), nullable=False)  # on, off, or an option's id
    source: Mapped[str] = mapped_column(String(8), nullable=False, default="hand", server_default=text("'hand'"))  # hand | size
    changed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


# ── What the modules declare ────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Feature:
    name: str  # hr.attendance
    label: str
    label_en: str
    module: str
    per: str
    default: bool
    needs: tuple[str, ...]
    open_work: bool = False


@dataclass(frozen=True)
class Option:
    id: str
    module: str  # whose folder it is in: it is there while that module is on
    needs: tuple[str, ...]


@dataclass(frozen=True)
class Variation:
    name: str  # clinic.visit
    module: str
    per: str
    default: str
    otherwise: str | None
    options: dict[str, Option] = field(hash=False)


@dataclass(frozen=True)
class Declared:
    features: dict[str, Feature]
    variations: dict[str, Variation]

    def feature(self, name: str) -> Feature:
        if name not in self.features:
            raise LookupError(f"no manifest declares the feature {name!r}")
        return self.features[name]

    def variation(self, name: str) -> Variation:
        if name not in self.variations:
            raise LookupError(f"no manifest declares the variation {name!r}")
        return self.variations[name]


def _option_files(index: dict[str, dict]) -> Iterable[tuple[str, str, Path]]:
    """(the variation's name, the module whose folder it is in, the option.json) of every option."""
    for module, manifest in sorted(index.items()):
        for file in sorted(Path(manifest["_dir"]).glob("options/*/*/option.json")):
            of = file.parts[-3]
            yield (of if "." in of else f"{module}.{of}"), module, file


@lru_cache(maxsize=1)
def declared() -> Declared:
    """Every feature and variation of the modules in this version, by name. `problems()` checks them."""
    index = manifest_index()
    options: dict[str, dict[str, Option]] = {}
    for variation, module, file in _option_files(index):
        needs = tuple(json.loads(file.read_text(encoding="utf-8")).get("needs", ()))
        options.setdefault(variation, {}).setdefault(file.parent.name, Option(file.parent.name, module, needs))
    features, variations = {}, {}
    for module, manifest in index.items():
        for f in manifest.get("features", ()):
            name = f"{module}.{f['id']}"
            features[name] = Feature(name, f["name"], f["name_en"], module, f.get("per", "company"), f["default"] == "on", tuple(f.get("needs", ())),
                                     bool(f.get("open_work")))
        for v in manifest.get("variations", ()):
            name = f"{module}.{v['id']}"
            variations[name] = Variation(name, module, v["for"], v["default"], v.get("otherwise"), options.get(name, {}))
    return Declared(features, variations)


# ── What one workspace has ──────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Choices:
    """What a workspace has on, worked out from its modules and its rows. Removing a module writes nothing, so what
    needed it stops, and comes back as it was with it."""
    workspace: uuid.UUID | None
    modules: frozenset[str]
    rows: dict[tuple[str, uuid.UUID], str] = field(hash=False)

    def has(self, name: str, branch: uuid.UUID | None = _UNSAID) -> bool:
        """The feature is on. For one that is per branch, pass the branch of the record (None: it has none, so the
        company's answer)."""
        feature = declared().feature(name)
        if feature.per == "branch" and branch is _UNSAID:
            raise TypeError(f"{name} is on or off per branch: pass the record's branch")
        return feature.module in self.modules and self._met(feature.needs, branch) \
            and self._picked(name, branch, "on" if feature.default else "off") == "on"

    def answered(self, name: str, place: uuid.UUID | None = None) -> bool | None:
        """What the shop itself said: its own row, or this branch's. None: it never did, whatever the default is."""
        said = self.rows.get((name, place or self.workspace))
        return None if said is None else said == "on"

    def anywhere(self, name: str, branches: Iterable[uuid.UUID] | None = None) -> bool:
        """On for the company, or in one of `branches` (None: in any)."""
        if declared().feature(name).per != "branch":
            return self.has(name)
        if branches is None:
            branches = (None, *(place for (row, place) in self.rows if row == name))
        return any(self.has(name, branch) for branch in branches)

    def option(self, name: str, place: uuid.UUID | None = _UNSAID) -> str:
        """The option in use. `place` is the branch or the user the record belongs to (None: it has none). One whose
        module or need is off isn't used: the default is, or what the manifest names for when that can't be either."""
        variation = declared().variation(name)
        if variation.per in ("branch", "person") and place is _UNSAID:
            raise TypeError(f"{name} is picked per {variation.per}: pass the record's")
        branch = place if variation.per == "branch" else _UNSAID
        for pick in (self._picked(name, place, variation.default), variation.default):
            option = variation.options.get(pick)
            if option and option.module in self.modules and self._met(option.needs, branch):
                return pick
        return variation.otherwise or variation.default

    def _picked(self, name: str, place: uuid.UUID | None, default: str) -> str:
        return self.rows.get((name, place)) or self.rows.get((name, self.workspace)) or default

    def _met(self, needs: Iterable[str], branch: uuid.UUID | None) -> bool:
        return all(self.has(need, branch) if "." in need else need in self.modules for need in needs)


async def of_workspace(db: AsyncSession) -> Choices:
    """The bound workspace's, read once a transaction. With none bound: the modules `get_active_modules` answers then,
    as their manifests say."""
    from app.framework.activation import get_active_modules
    from app.framework.screens import ALWAYS_ON

    workspace, now = current_tenant_id.get(), db.sync_session.get_transaction()
    held = db.info.get(_HELD)
    if held and now is not None and held[0] is now and held[1].workspace == workspace:
        return held[1]
    modules = frozenset([*ALWAYS_ON, *await get_active_modules(db)])
    rows = (await db.execute(select(WorkspaceChoice.name, WorkspaceChoice.place_id, WorkspaceChoice.value)
                             .where(WorkspaceChoice.tenant_id == workspace))).all() if workspace else ()
    choices = Choices(workspace, modules, {(name, place): value for name, place, value in rows})
    db.info[_HELD] = (db.sync_session.get_transaction(), choices)
    return choices


def forget(db: AsyncSession) -> None:
    """What was read of the workspace's choices in this transaction: rows were just written."""
    db.info.pop(_HELD, None)


async def left_by(db: AsyncSession, name: str, place: uuid.UUID | None = None) -> list[dict]:
    """The work turning the feature off would leave unfinished, each {"text", "text_en"}: `open_work_of(db, feature, branch)`
    in its module's open_work.py. Only for one that declares it can."""
    feature = declared().feature(name)
    if not feature.open_work:
        return []
    return await importlib.import_module(code_in(module_dirs()[feature.module], "open_work")).open_work_of(db, name.partition(".")[2], place)


async def turn(db: AsyncSession, name: str, on: bool, user, place: uuid.UUID | None = None, *, logged: bool = False) -> bool:
    """Turn a feature on or off for the shop, or for `place`, one of its branches. True when its answer changed: saying
    "on" for the first time does, even when that is the default. Refused while it would leave work unfinished. `logged`: the
    caller writes it in the audit trail itself. Then `feature.turned` (name, on, was, place, user) is announced in the same
    transaction: its module may put right what follows, or refuse. The caller commits."""
    from app.framework.events import ModuleOff, notify
    from app.platform.audit.service import log

    feature, tenant = declared().feature(name), bound_tenant_id()
    if feature.module not in (await of_workspace(db)).modules:
        raise ModuleOff(feature.module, f"«{feature.label}» جزء منها", f"“{feature.label_en}” is part of it")
    if place is not None:
        if feature.per != "branch":
            raise TypeError(f"{name} is the company's, not a branch's")
        if not await db.scalar(text("SELECT 1 FROM warehouses WHERE tenant_id = :t AND id = :b"), {"t": tenant, "b": place}):
            raise Refusal(404, "الفرع ده مابقاش موجود", "This branch is no longer there")
    if not on and (left := await left_by(db, name, place)):
        raise Refusal(409, f"خلّص ده الأول: {'، '.join(w['text'] for w in left)}", f"Finish this first: {', '.join(w['text_en'] for w in left)}")

    # Of two who switch it at once the second waits here for the first, so `was` and `changed_at` are what happened.
    row = {"t": tenant, "n": name, "p": place or tenant, "v": "on" if on else "off", "by": user.id}
    was = None
    if not await db.scalar(text("""
            INSERT INTO workspace_choices (tenant_id, name, place_id, value, changed_by) VALUES (:t, :n, :p, :v, :by)
            ON CONFLICT DO NOTHING RETURNING value"""), row):
        was = await db.scalar(text("SELECT value FROM workspace_choices WHERE tenant_id = :t AND name = :n AND place_id = :p FOR UPDATE"), row) == "on"
        if was == on:
            return False
        await db.execute(text("UPDATE workspace_choices SET value = :v, source = 'hand', changed_by = :by, changed_at = now() "
                              "WHERE tenant_id = :t AND name = :n AND place_id = :p"), row)
    forget(db)  # what follows sees the new answer
    if not logged:
        await log(db, "settings", "change", user.id, user.full_name, changes={name: {"from": was, "to": on}}, branch_id=place)
    await notify("feature.turned", db, name=name, on=on, was=was, place=place, user=user)
    return True


async def open_to(db: AsyncSession, user=None) -> tuple[list[str], dict[str, bool | list[str]]]:
    """The modules that are on, and the features: {name: True}, or for one that is per branch the ids of the branches
    where it is on. `user`: only the branches they read."""
    on = await of_workspace(db)
    found: dict[str, bool | list[str]] = {name: True for name, f in declared().features.items() if f.per != "branch" and on.has(name)}
    if per_branch := [name for name, f in declared().features.items() if f.per == "branch" and on.anywhere(name)]:
        theirs = (await readable(db, user)).warehouses if user is not None else None
        if theirs is None:
            theirs = (await db.execute(text("SELECT id FROM warehouses WHERE tenant_id = :t"), {"t": on.workspace})).scalars().all()
        found |= {name: places for name in per_branch if (places := [str(b) for b in theirs if on.has(name, b)])}
    return sorted(on.modules), found


# ── What "off" closes ───────────────────────────────────────────────────────────────────────────

class FeatureOff(HTTPException):
    """404 with `code: "feature_off"` and the feature's name; `en` is for a screen in English (`detail_en`, app/factory.py).
    `place`: the name of the branch where it is off."""

    def __init__(self, name: str, place: str = "") -> None:
        self.name, feature = name, declared().feature(name)
        self.en = f"“{feature.label_en}” is turned off{f' in {place}' if place else ''} at the moment."
        super().__init__(404, f"«{feature.label}» مقفولة {f'في {called(place)}' if place else 'عندك'} دلوقتي.")


def require_feature(name: str) -> Callable:
    """FastAPI dependency: the feature is on. One that is per branch lets in who reaches a branch where it is on; the
    service then asks `must_have` about the record's own. Never on a route a device queues for: a 404 there would turn
    each waiting sale into one to settle by hand (D7)."""
    from app.dependencies import get_current_user

    feature = declared().feature(name)

    async def _checker(db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
        on = await of_workspace(db)
        theirs = (await readable(db, user)).warehouses if feature.per == "branch" else None
        if not on.anywhere(name, theirs):
            raise FeatureOff(name)
        return True

    return _checker


async def must_have(db: AsyncSession, name: str, branch: uuid.UUID | None) -> None:
    """The feature is on in the record's branch; the refusal names it."""
    if (await of_workspace(db)).has(name, branch):
        return
    known = branch and await db.scalar(text("SELECT name FROM warehouses WHERE tenant_id = :t AND id = :b"),
                                       {"t": bound_tenant_id(), "b": branch})
    raise FeatureOff(name, known or "")


def of_feature(feature: str, listener: Callable) -> Callable:
    """A listener that is part of a feature of its own module: `events.notify` skips it while that is off. Not for one
    that undoes, or keeps the books, stock or a balance right: what it misses is never caught up."""
    part = functools.update_wrapper(functools.partial(listener), listener)  # with what else it is marked with
    part.feature = feature  # type: ignore[attr-defined]
    return part


# ── The rules, for the tests and CI ─────────────────────────────────────────────────────────────

def problems() -> list[str]:
    """What is wrong with what the manifests, the options and the listeners declare."""
    from app.framework.events import parts

    index, found = manifest_index(), []
    features: dict[str, dict] = {}
    variations: dict[str, dict] = {}
    for module, manifest in sorted(index.items()):
        seen: set[str] = set(manifest.get("retired", ()))
        for kind, keys, into in (("features", FEATURE_KEYS, features), ("variations", VARIATION_KEYS, variations)):
            for one in manifest.get(kind, ()):
                name = f"{module}.{one.get('id')}"
                found += [f"{name}: {p}" for p in _shape(kind, one, keys)]
                if one.get("id") in seen:
                    found.append(f"{name}: the id is used twice, or was retired")
                seen.add(one.get("id"))
                into[name] = one

    def needs(name: str, wanted: Iterable[str], branch: bool) -> None:
        for need in wanted:
            if need not in (features if "." in need else index):
                found.append(f"{name}: needs {need!r}, which nothing declares")
            elif not branch and features.get(need, {}).get("per") == "branch":
                found.append(f"{name}: is the company's and needs {need!r}, which is per branch: on where?")

    for name, one in features.items():
        needs(name, one.get("needs", ()), one.get("per") == "branch")
        if one.get("open_work") is True and not _lists_open_work(name.partition(".")[0]):
            found.append(f"{name}: can leave work unfinished, and its module's open_work.py has no open_work_of(db, feature, branch)")
        if _circle(name, features):
            found.append(f"{name}: needs itself, through what it needs")

    options: dict[str, dict[str, dict]] = {name: {} for name in variations}
    for variation, module, file in _option_files(index):
        name, one = f"{variation}/{file.parent.name}", json.loads(file.read_text(encoding="utf-8"))
        if variation not in variations:
            found.append(f"{name}: no manifest declares the variation (in {module})")
            continue
        if file.parent.name in options[variation]:
            found.append(f"{name}: two modules give it")
        options[variation][file.parent.name] = one
        found += [f"{name}: {p}" for p in _shape("options", {"id": file.parent.name, **one}, OPTION_KEYS | {"id"})]
        needs(name, one.get("needs", ()), variations[variation].get("for") == "branch")
        found += [f"{name}: suggests {s!r}, which nothing declares" for s in one.get("suggests", ()) if s not in features and s not in index]
    for name, one in variations.items():
        for key in ("default", "otherwise"):
            if one.get(key) and one[key] not in options[name]:
                found.append(f"{name}: its {key!r} isn't one of its options")
        if options[name].get(one.get("default"), {}).get("needs") and not one.get("otherwise"):
            found.append(f"{name}: its default needs something, so 'otherwise' names the option for when that is off")
        if options[name].get(one.get("otherwise"), {}).get("needs"):
            found.append(f"{name}: 'otherwise' can't need anything")

    for module, manifest in sorted(index.items()):
        settings = declared_settings(Path(manifest["_dir"])).get("sections", ())
        for one in (*manifest.get("screens", ()), *manifest.get("widgets", ()), *manifest.get("permissions", ()), *settings):
            if isinstance(one, dict) and "feature" in one and f"{module}.{one['feature']}" not in features:
                found.append(f"{module}: {one['id']} is part of {one['feature']!r}, which its manifest doesn't declare")

    for event, module, feature in parts():
        if f"{module}.{feature}" not in features:
            found.append(f"{module}: its listener of {event} is part of {feature!r}, which its manifest doesn't declare")
        if event == "feature.turned":
            found.append(f"{module}: its listener of {event} is part of {feature!r}, so it would never hear that it was turned off")
        if UNDOES.search(event):
            found.append(f"{module}: its listener of {event} undoes something, so it can't be part of a feature")
    return found


def _shape(kind: str, one: dict, keys: set[str]) -> list[str]:
    wrong = [f"unknown key {key!r}" for key in sorted(set(one) - keys)]
    said = lambda key: isinstance(one.get(key), str) and one[key].strip()  # noqa: E731
    texts = ["name", "name_en"]
    if not ID.match(str(one.get("id") or "")):
        wrong.append("the id must be up to 32 small letters, digits and underscores")
    if kind == "features":
        texts += ["opens", "opens_en"] + (["stays", "stays_en"] if one.get("stays") is not False else [])
        if one.get("default") not in ("on", "off"):
            wrong.append("'default' is \"on\" (cut out of what the module already did, or new with its 'why_on') or \"off\" (new)")
        if "why_on" in one and (one.get("default") != "on" or not said("why_on")):
            wrong.append("'why_on' says why something new starts on: only with 'default' \"on\", and never empty")
        if one.get("per", "company") not in ("company", "branch"):
            wrong.append("'per' is company or branch")
        if not isinstance(one.get("open_work"), bool):
            wrong.append("'open_work' says whether it can leave work unfinished: true or false")
    if kind == "variations":
        if one.get("for") not in PLACES:
            wrong.append(f"'for' is one of {PLACES}")
        if not said("default"):
            wrong.append("'default' names the option a shop starts with")
    return wrong + [f"{key!r} is missing" + (": what can still be read when it is off, or false" if key == "stays" else "")
                    for key in texts if not said(key)]


def _lists_open_work(module: str) -> bool:
    dotted = module in module_dirs() and code_in(module_dirs()[module], "open_work")
    return bool(dotted) and hasattr(importlib.import_module(dotted), "open_work_of")


def _circle(start: str, features: dict[str, dict]) -> bool:
    todo, seen = list(features[start].get("needs", ())), set()
    while todo:
        if (name := todo.pop()) == start:
            return True
        if name not in seen:
            seen.add(name)
            todo += features.get(name, {}).get("needs", ())
    return False


def broken_since(before: dict[str, dict], now: dict[str, dict]) -> list[str]:
    """What a change may not do to ids that are merged (module id → manifest, then and now): shops' rows, sizes and
    packages name them. A module that is gone takes its own with it."""
    found = []
    for module, was in sorted(before.items()):
        if module not in now:
            continue
        retired = set(now[module].get("retired", ()))
        found += [f"{module}.{i}: it was retired, and leaves that list" for i in was.get("retired", ()) if i not in retired]
        for kind in ("features", "variations"):
            left = {one["id"]: one for one in now[module].get(kind, ())}
            for one in was.get(kind, ()):
                name = f"{module}.{one['id']}"
                if one["id"] not in left:
                    if one["id"] not in retired:
                        found.append(f"{name}: removed; add its id to the manifest's 'retired'")
                elif left[one["id"]]["default"] != one["default"]:
                    found.append(f"{name}: its default changed, which would change every shop that didn't pick")
    return found
