"""«شكل الشغل»: the parts of the work a shop turns on and off, and what pressing one does (ADR-024 D8).

An activity names its areas in its activity.json, and has general's for the modules it doesn't name:

    "areas": [{"id": "stock", "about": "…", "about_en": "…", "icon": "Boxes",
               "modules": ["inventory"], "along": ["operations", "purchases"]}]

An area is on while the first of its modules is. The others have a switch of their own inside it, as its features do. `along`
are those that come and go with the first, since they need it, and have no switch. `name`, `about` and `icon` may be left out:
they are then the first module's. `intro` is said over what is inside it. A module that no area names has one of its own.

What a person pressed is a list, in its order. `play` goes through it over what the shop has now, and the `Draft` it answers
is both what the page shows before saving and what `save` does: nothing else works out what follows from what.

A module may have a switching.py:

    async def says(db, part, on) -> (Arabic, English) | None    what turning it on or off will do, said before it is saved.
                                                                `part`: one of its features, or "" for all of it
    def area_line(on) -> (Arabic, English)                      how the area works now: on("attendance") is true or not
    RECORDS = (("clinic_patients", "المرضى", "Patients"), …)    its tables by the name a shop calls their records, for whoever
                                                                deletes them once it is off
    FILES = ("clinic_image", …)                                 the kinds of its private files (framework/files.py), deleted with them
    NOT_IN_THE_COPY = (Arabic, English)                         said before that, when there are any: the copy has no files
"""
from __future__ import annotations

import importlib
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from functools import lru_cache

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import GENERAL, activities
from app.core.exceptions import Refusal
from app.framework import features, variants
from app.framework.composition import (
    always_on,
    coming_back,
    going_with,
    installable,
    listed,
    module_tables,
    open_work,
    restore_on_install,
    stopped,
    turn_off,
    used_by_variants,
)
from app.framework.loader import code_in, manifest_index, module_dirs
from app.framework.screens import ALWAYS_ON

AREA_KEYS = {"id", "name", "name_en", "about", "about_en", "intro", "intro_en", "icon", "modules", "along"}
Words = tuple[str, str]  # Arabic, English


@dataclass(frozen=True)
class Area:
    id: str
    name: Words
    about: Words
    icon: str
    first: str  # the module it is on with
    others: tuple[str, ...] = ()
    along: tuple[str, ...] = ()
    intro: Words = ("", "")


def _words(of: dict, key: str) -> Words:
    ar = of.get(key) or ""
    return ar, of.get(f"{key}_en") or ar


def _own_area(module: str) -> Area:
    m = manifest_index()[module]
    return Area(module, _words(m, "name"), _words(m, "description"), m.get("icon") or "", module)


def areas(activity_id: str | None) -> list[Area]:
    """The activity's, then general's that name none of the same modules."""
    index, found, named = manifest_index(), [], set()
    for one in [*(variants.activity(activity_id).get("areas") or []), *(activities()[GENERAL].get("areas") or [])]:
        modules = [m for m in one["modules"] if m in index]  # an activity may name one this version hasn't got
        if not modules or named & {*modules, *one.get("along", ())}:
            continue
        own = _own_area(modules[0])
        name, about = _words(one, "name"), _words(one, "about")
        found.append(Area(one["id"], name if name[0] else own.name, about if about[0] else own.about, one.get("icon") or own.icon,
                          modules[0], tuple(modules[1:]), tuple(m for m in one.get("along", ()) if m in index), _words(one, "intro")))
        named |= {*modules, *one.get("along", ())}
    return found


def called(module: str, activity_id: str | None = None) -> Words:
    """A module as the page calls it: by the name of the area it is first in, else by its own."""
    return next((a.name for a in areas(activity_id) if a.first == module), None) or _own_area(module).name


def part_of(module: str) -> Words:
    """The part of the work a module belongs to, for whoever is told that it is off."""
    if module not in manifest_index():
        return module, module
    return next((a.name for a in areas(None) if module == a.first or module in a.along), None) or _own_area(module).name


@lru_cache(maxsize=1)
def switching() -> dict[str, str]:
    """The switching.py of each module that has one."""
    return {mid: dotted for mid, path in sorted(module_dirs().items()) if (dotted := code_in(path, "switching"))}


def _told(module: str, what: str):
    return getattr(importlib.import_module(switching()[module]), what, None) if module in switching() else None


OTHERS = ("إعدادات وسجلات تانية", "Settings and other records")


def kinds_of(module: str) -> dict[str, Words]:
    """What a shop calls the records in a module's tables, for those it names."""
    return {table: (ar, en) for table, ar, en in _told(module, "RECORDS") or ()}


def kind_named(key: str) -> Words | None:
    """What a kind of records is called, by its key in `records`, whichever module's it is."""
    return OTHERS if key == "others" else next((named for module in switching() if (named := kinds_of(module).get(key))), None)


async def records(db: AsyncSession, module: str, tenant_id) -> dict[str, int]:
    """How many of each kind a module recorded: those it names (`RECORDS`) by their table, then the rest together ("others")."""
    kinds = kinds_of(module)
    tables = [t.name for t in module_tables(module) if "tenant_id" in t.c]
    found: dict[str, int] = {}
    for table in [*(t for t in kinds if t in tables), *(t for t in tables if t not in kinds)]:
        many = await db.scalar(text(f"SELECT count(*) FROM {table} WHERE tenant_id = :t"), {"t": tenant_id})
        key = table if table in kinds else "others"
        found[key] = found.get(key, 0) + (many or 0)
    return {key: many for key, many in found.items() if many}


def files_of(module: str) -> tuple[str, ...]:
    return tuple(_told(module, "FILES") or ())


async def not_in_the_copy(db: AsyncSession, module: str, tenant_id) -> Words | None:
    """What to say of a module's files before they are deleted with its records. Nothing when the shop has none."""
    kinds = files_of(module)
    there = kinds and await db.scalar(text("SELECT EXISTS (SELECT 1 FROM workspace_files WHERE tenant_id = :t AND kind = ANY(:k))"),
                                      {"t": tenant_id, "k": list(kinds)})
    return _told(module, "NOT_IN_THE_COPY") if there else None


# ── What was pressed ────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Press:
    name: str  # a module (pos) or a feature (hr.attendance)
    on: bool


@dataclass(frozen=True)
class Because:
    """Why something changes that nobody pressed: `needed` by `name`, `back` with it, or `gone` since it needs it."""
    kind: str
    name: str


@dataclass(frozen=True)
class Unfinished:
    """What stops a press: the work to finish, and `module` when it is that of one that would go along."""
    name: str
    module: str | None
    work: list[dict]


@dataclass
class Draft:
    """What the shop has, with what was pressed so far."""
    activity: str | None
    had: tuple[str, ...]
    before: features.Choices
    kept: dict[str, set[str]]  # the modules that are off (composition.stopped)
    modules: list[str]
    rows: dict[tuple[str, uuid.UUID], str]
    presses: list[Press] = field(default_factory=list)
    why: dict[str, tuple[int, Because | None]] = field(default_factory=dict)  # which press changed it last; None: it itself
    unfinished: Unfinished | None = None

    @property
    def now(self) -> features.Choices:
        return features.Choices(self.before.workspace, frozenset([*ALWAYS_ON, *self.modules]), self.rows)

    def because(self, name: str) -> Because | None:
        return self.why.get(name, (0, None))[1]

    def listed(self, module: str) -> bool:
        """The page has a place for it: the shop has or had it, or may add it. Never a planned one, one of an activity that
        isn't open yet, or one that only comes with another ("offered": false)."""
        m = manifest_index().get(module)
        if m is None or m.get("system") or m.get("kind") == "platform" or not m.get("offered", True):
            return False
        return module in self.had or listed(module, self.activity) or (installable(module, self.activity)[0] and module in self.kept)

    def may_close(self, module: str) -> bool:
        """What every shop has, and what its activity is built on, stay on."""
        return not (manifest_index()[module].get("is_core") or module in always_on() or used_by_variants(module, self.activity))

    def changed(self) -> list[tuple[str, bool]]:
        """(name, on) of all that would be different: the modules, then the features of those that were on and stay."""
        out = [(m, m in self.modules) for m in [*self.had, *(m for m in self.modules if m not in self.had)]
               if (m in self.modules) != (m in self.had)]
        stay, now = {*self.had} & {*self.modules}, self.now
        new = {*self.modules} - {*self.had}
        for name, feature in features.declared().features.items():
            on, was = now.has(name, None), self.before.has(name, None)
            # One of a module that has just come on is said only when its own switch was moved.
            if on != was and (feature.module in stay or (feature.module in new and not on and self.rows.get((name, now.workspace)) == "off")):
                out.append((name, on))
        return out

    # ── One press ──

    def _add(self, module: str, at: int, because: Because | None) -> None:
        if module not in self.modules:
            self.modules.append(module)
            self.why[module] = (at, because)

    def _module_on(self, name: str, at: int, because: Because | None = None) -> None:
        from app.framework.activation import with_dependencies

        if name in self.modules:
            return
        needed = [m for m in with_dependencies([*self.modules, name]) if m not in self.modules and m != name]
        if closed := [m for m in needed if not installable(m, self.activity)[0]]:
            names = [called(m, self.activity) for m in closed]
            raise Refusal(409, f"محتاج {'، '.join(n[0] for n in names)}، ومش متاح لمحلك.", f"It needs {', '.join(n[1] for n in names)}, which isn't available to your shop.")
        back = coming_back([name, *needed], self.modules, self.kept, self.activity)
        self._add(name, at, because)
        for module in needed:
            self._add(module, at, Because("needed", name))
        for module in back:
            self._add(module, at, Because("back", name))
        for area in areas(self.activity):
            if area.first in {name, *needed, *back}:
                for module in area.along:
                    # Pressed off and on again: the shop has what it had, and no more.
                    if module in self.had or area.first not in self.had:
                        self._add(module, at, Because("back", area.first))

    def _feature_on(self, name: str, at: int, because: Because | None = None) -> None:
        feature = features.declared().feature(name)
        for need in (feature.module, *feature.needs):
            if "." in need:
                if not self.now.has(need, None):
                    self._feature_on(need, at, Because("needed", name))
            else:
                self._module_on(need, at, Because("needed", name))
        self.rows[(name, self.before.workspace)] = "on"
        self.why[name] = (at, because)

    async def press(self, db: AsyncSession, press: Press) -> None:
        at, name, was = len(self.presses), press.name, dict(self.changed())
        if "." in name:
            if press.on:
                self._feature_on(name, at)
            else:
                if work := await features.left_by(db, name):
                    self.unfinished = Unfinished(name, None, work)
                    return
                self.rows[(name, self.before.workspace)] = "off"
                self.why[name] = (at, None)
        elif press.on:
            self._module_on(name, at)
        elif name in self.modules:
            going = going_with(name, self.modules)
            if work := await self._left(db, [m for m in going if m in self.had]):
                first = work[0]["module"]
                self.unfinished = Unfinished(name, first if first != name else None, [w for w in work if w["module"] == first])
                return
            self.modules = [m for m in self.modules if m not in going]
            for module in going:
                self.why[module] = (at, Because("gone", name) if module != name else None)
        # A feature that goes or comes with the one that was pressed, though its own switch wasn't touched.
        for other, _ in self.changed():
            if "." in other and other != name and other not in was and self.because(other) is None and self.why.get(other, (-1,))[0] != at:
                self.why[other] = (at, Because("needed" if press.on else "gone", name))
        self.presses.append(press)

    async def _left(self, db: AsyncSession, going: list[str]) -> list[dict]:
        found = await open_work(db, going)
        for name, feature in features.declared().features.items():
            if feature.module in going and feature.open_work and self.before.anywhere(name):
                found += [{**w, "module": feature.module} for w in await features.left_by(db, name)]
        return sorted(found, key=lambda w: going.index(w["module"]))


async def play(db: AsyncSession, presses: Iterable[Press] = ()) -> Draft:
    """What the shop would have after these. One that can't be done yet is left out, and the last of those is `unfinished`."""
    from app.framework.activation import get_active_modules
    from app.framework.hooks import workspace_activity

    had, before = tuple(await get_active_modules(db)), await features.of_workspace(db)
    draft = Draft(await workspace_activity(db), had, before, await stopped(db), list(had), dict(before.rows))
    for press in presses:
        module, _, feature = press.name.partition(".")
        known = press.name in features.declared().features if feature else module in manifest_index()
        if not known or not draft.listed(module):
            raise Refusal(409, "الجزء ده مش متاح لمحلك.", "This part isn't available to your shop.")
        if not feature and not press.on and module in draft.had and not draft.may_close(module):
            raise Refusal(409, "الجزء ده مابيتقفلش: المحل محتاجه.", "This part can't be closed: the shop needs it.")
        draft.unfinished = None
        await draft.press(db, press)
    if not draft.changed():
        draft.presses = []
    return draft


async def save(db: AsyncSession, user, presses: list[Press], expects: set[str]) -> Draft:
    """Do what was pressed. `expects`: what the page said would change; when somebody else has changed the shop since, the
    page shows it again first. The caller commits."""
    from app.platform.audit.service import log
    from app.platform.tenancy.models import Tenant

    # Two who save at once: the second waits here, and plays over what the first left.
    tenant = (await db.execute(select(Tenant).where(Tenant.id == user.tenant_id).with_for_update()
                               .execution_options(populate_existing=True))).scalar_one()
    features.forget(db)
    draft = await play(db, presses)
    if draft.unfinished:
        raise Refusal(409, *finish(draft.unfinished.work))
    changed = draft.changed()
    if {name for name, _ in changed} != expects:
        raise Refusal(409, "فيه حاجة اتغيّرت من عند حد تاني. بص على اللي هيتغيّر واحفظ تاني.",
                      "Someone else changed something. Look at what will change, then save again.")
    modules = {name: on for name, on in changed if "." not in name}
    tenant.active_modules = [m for m in draft.had]
    now = datetime.now(UTC)
    for at, press in enumerate(draft.presses):  # what one press closed has one time: it comes back together
        if not press.on and press.name in tenant.active_modules and modules.get(press.name) is False:
            await turn_off(db, tenant, press.name, user.id, now + timedelta(microseconds=at))
    for module, on in modules.items():
        if not on and module in tenant.active_modules:
            await turn_off(db, tenant, module, user.id, now)
        elif on:
            await restore_on_install(db, module)
    tenant.active_modules = list(draft.modules)
    await db.flush()
    features.forget(db)
    for name, on in changed:
        if "." in name and draft.rows.get((name, draft.before.workspace)) == ("on" if on else "off"):
            await features.turn(db, name, on, user, logged=True)
    if changed:
        shown = {a.first for a in areas(draft.activity)} | {m for m in modules if draft.listed(m) and not _goes_along(m, draft.activity)}
        await log(db, "settings", "change", user.id, user.full_name,
                  changes={name: {"from": not on, "to": on} for name, on in changed if "." in name or name in shown})
    return draft


def _goes_along(module: str, activity_id: str | None) -> bool:
    return any(module in a.along for a in areas(activity_id))


TOLD = 3


def finish(work: list[dict]) -> Words:
    """What has to be finished first, in one sentence, for where no screen lists it."""
    from app.platform.tenancy.clock import TZ

    def line(w: dict, key: str) -> str:
        at = datetime.fromisoformat(w["at"]).astimezone(TZ).strftime("%Y-%m-%d %H:%M") if w.get("at") else ""
        return " · ".join([*(f"\u2068{name}\u2069" for name in w.get("names", ())), w[key].replace("{at}", at)])  # a name keeps its own direction

    more = len(work) - TOLD
    ar, en = ([line(w, key) for w in work[:TOLD]] for key in ("text", "text_en"))
    return (f"خلّص ده الأول: {'، '.join(ar)}{f'، و{more} كمان' if more > 0 else ''}.",
            f"Finish this first: {'; '.join(en)}{f'; and {more} more' if more > 0 else ''}.")


# ── What the page shows ─────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Switch:
    """A line with a switch: an area, or something inside one."""
    name: str  # what pressing it sends
    label: Words
    about: Words
    on: bool
    was: bool
    because: tuple[str, Words] | None  # kind, and the name of what brought it
    says: Words | None
    icon: str = ""
    may_close: bool = True
    intro: Words = ("", "")
    inside: tuple[Switch, ...] = ()


async def drawn(db: AsyncSession, draft: Draft) -> tuple[list[Switch], list[Switch]]:
    """The areas that open or have a button, then those every shop has with nothing to choose in them."""
    now, index, activity = draft.now, manifest_index(), draft.activity
    known = areas(activity)
    places = {m for a in known for m in (a.first, *a.others, *a.along)}
    changes = dict(draft.changed())

    def label(name: str) -> Words:
        if "." in name:
            feature = features.declared().feature(name)
            return feature.label, feature.label_en
        return called(name, activity)

    async def switch(name: str, about: Words, on: bool, was: bool, **more) -> Switch:
        module, _, part = name.partition(".")
        why, says = draft.because(name) if on != was else None, None
        if on != was and (say := _told(module, "says")):
            says = await say(db, part, on)
        if on != was and not on and part and not says:
            says = _stays(name)
        return Switch(name, more.pop("label", None) or label(name), about, on, was, (why.kind, label(why.name)) if why else None, says, **more)

    async def inside(area: Area) -> list[Switch]:
        out = [await switch(m, _own_area(m).about, m in now.modules, m in draft.before.modules, may_close=draft.may_close(m) or m not in draft.had)
               for m in area.others if draft.listed(m)]
        for module in (area.first, *area.along, *area.others):
            for name, feature in features.declared().features.items():
                if feature.module == module and module in now.modules:
                    out.append(await switch(name, _opens(name), now.has(name, None),
                                            now.has(name, None) if name not in changes else not changes[name]))
        return out

    async def row(area: Area) -> Switch:
        on, was = area.first in now.modules, area.first in draft.before.modules
        within, about = await inside(area) if on else [], area.about
        if on and (line := _told(area.first, "area_line")):
            about = line(lambda part: now.has(f"{area.first}.{part}", None))
        elif names := [s.label for s in within if s.on][:2]:
            about = tuple("، ".join(n[0] for n in names) if lang == 0 else ", ".join(n[1] for n in names) for lang in (0, 1))
        return await switch(area.first, about, on, was, label=area.name, icon=area.icon, intro=area.intro, inside=tuple(within),
                            may_close=draft.may_close(area.first) or not was)

    lines = [await row(a) for a in known if draft.listed(a.first)]
    # What no area holds, and what an area should hold but doesn't: one of `along` that is off beside its area, or one of its
    # others that is on without it.
    alone = [m for m in index if m not in places and draft.listed(m)]
    for area in known:
        first = area.first in draft.had
        alone += [m for m in area.along if draft.listed(m) and (m in draft.had) != first and (first or m in draft.had)]
        alone += [m for m in area.others if draft.listed(m) and area.first not in now.modules and m in draft.had]
    lines += [await row(_own_area(m)) for m in alone]
    fixed = [s for s in lines if s.on and s.was and not s.may_close and not s.inside]
    return [s for s in lines if s not in fixed], fixed


def _of(name: str) -> dict:
    module, _, part = name.partition(".")
    return next(f for f in manifest_index()[module].get("features", ()) if f["id"] == part)


def _opens(name: str) -> Words:
    return _words(_of(name), "opens")


def _stays(name: str) -> Words | None:
    return _words(_of(name), "stays") if _of(name).get("stays") else None


# ── The rules, for the tests ────────────────────────────────────────────────────────────────────

def problems() -> list[str]:
    """What is wrong with the areas the activities declare."""
    index, found = manifest_index(), []
    for activity, data in sorted(activities().items()):
        held: dict[str, str] = {}
        for one in data.get("areas") or []:
            name = f"{activity}: area {one.get('id')!r}"
            found += [f"{name}: unknown key {key!r}" for key in sorted(set(one) - AREA_KEYS)]
            found += [f"{name}: {key!r} is missing" for key in ("id", "modules") if not one.get(key)]
            found += [f"{name}: {key!r} is in one language" for key in ("name", "about", "intro") if bool(one.get(key)) != bool(one.get(f"{key}_en"))]
            for module in [*one.get("modules", ()), *one.get("along", ())]:
                if module not in index:
                    found.append(f"{name}: no module {module!r}")
                elif module == one["modules"][0] and one.get("name") == index[module]["name"]:
                    found.append(f"{name}: {module!r} has this name already: leave it out")
                elif module in held:
                    found.append(f"{name}: {module!r} is in {held[module]!r} too")
                held[module] = one.get("id")
            for module in one.get("along", ()):
                if module in index and module not in going_with(one["modules"][0], list(index)):
                    found.append(f"{name}: {module!r} goes along with {one['modules'][0]!r}, and doesn't need it")
    return found
