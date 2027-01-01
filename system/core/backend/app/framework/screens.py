"""Screens, widgets and each role's home, menu and dashboard (ADR-006 D4, phase 5).

Modules declare what they offer in their manifest:
  "screens": [{"id": "inventory.products", "path": "/products", "label", "icon", "permission"}]
  "widgets": [{"id": "reporting.sales_today", "label", "permission", "size": "s|m|l"}]
One that is part of a feature of its module says so ("feature": "attendance"), and is there while that is on. So does a
permission: while its feature is off it opens no screen ("permission": "payroll|attendance").
An activity arranges them in activity.json: "menu" (groups of {"screen", "label"?, "icon"?}),
"dashboard" (widget ids, or {"id", "size"}) and "home" (a path), and per standard role in
"roles": {"cashier": {"home": <screen id>, "menu", "dashboard"}}. `general`'s are the defaults.
A workspace can give any role its own layout in the builder (workspace_layouts, kind 'role').

What a user sees, for the role they act as: the workspace's layout for the role, else the
activity's for that role, else the activity's, else general's; then only screens and widgets of
installed modules that the role's permissions allow. A screen's permission is its own: a menu
arranges and renames screens, it never changes who may see them. A variant can relabel a screen
("screens" with a dict value in variant.json). A platform screen for what modules bring to a
contribution point names the point, not the modules ("serves": "messages", SERVED): it is there while
an installed module brings something the role may use. A screen that means nothing in a small shop says
what it waits for ("needs": "branches": more than one), and joins the menu by itself then.
A screen that is being replaced lists the tables it writes ("kept": [...]): it is there only where they hold something.
A variant's screen may give way to another ("instead": a screen id): it isn't offered to a role that has that one. Both
still open by their address.

Every label has its English beside it where it is declared ("label_en", E1-06b): a screen's, a
group's and a menu entry's. An entry that renames a screen says its own English; without one it
has none, rather than the English of the name it replaced. The app shows label_en in English.

A menu arranges; it never hides an installed module. Whatever the resolved menu came from, any
screen of an installed module the role may open that no group placed is appended to it: into the
group the screen declares ("group": {"id", "label"} on its manifest entry), else into one shared
fallback group. A platform screen that belongs next to a module's names a place, not the module ("beside":
"customers"), and the module's screen says it is that place ("place": "customers"): it follows it in the
menu, or follows a screen of a module it serves when the role has no such place. A screen that is a tab of
another names it ("within": "inventory.inventory") and is appended only for a role without that one. The role's home and the index screen are exempt, because the shell already reaches both.
So a workspace whose layout predates a module, and an activity whose menu was written before one,
both still reach the screen.
"""
from __future__ import annotations

import re
from functools import lru_cache

from fastapi import HTTPException

from app.catalog import canonical_name
from app.framework import messages, variants
from app.framework.layout_schema import SHELL_IDS

# Available to every workspace whatever its active modules (their routes have no module guard).
ALWAYS_ON = ("core", "reporting")
# The contribution points a platform screen can serve: (module id, permission) of each module there.
SERVED = {"messages": messages.senders}
SIZES = ("s", "m", "l")
GROUP_ID = re.compile(r"^[a-z0-9_]{1,40}$")
# Where a screen goes when no menu group placed it and it declares no group of its own: one group
# for every module, so a forgotten screen never invents a section of its own.
FALLBACK_GROUP = ("extra", "وحدات إضافية", "More modules")
ICON = re.compile(r"^[A-Z][A-Za-z0-9]{1,40}$")  # a lucide icon name; unknown ones render a circle


@lru_cache(maxsize=1)
def catalogue() -> tuple[dict[str, dict], dict[str, dict]]:
    """(screens by id, widgets by id), each with its module."""
    from app.framework.loader import manifest_index

    screens, widgets = {}, {}
    for module_id, m in manifest_index().items():
        if m.get("status") == "planned":
            continue
        for s in m.get("screens") or []:
            if isinstance(s, dict) and s.get("id"):
                screens[s["id"]] = {**s, "module": module_id}
        for w in m.get("widgets") or []:
            if isinstance(w, dict) and w.get("id"):
                widgets[w["id"]] = {**w, "module": module_id}
    return screens, widgets


def allowed(permission: str | None, granted: frozenset | set) -> bool:
    return not permission or any(p in granted for p in permission.split("|"))


def installed(module_id: str, active, feature: str | None = None) -> bool:
    """The module is on, and so is the feature of it that the entry says it is part of ("feature"). `active`: from
    `features.open_to`, the modules and the features that are on."""
    return (module_id in ALWAYS_ON or module_id in active) and (not feature or f"{module_id}.{feature}" in active)


def screen(screen_id: str, activity_id: str | None) -> dict | None:
    s = catalogue()[0].get(screen_id)
    if s is None:
        return None
    override = (variants.variant(s["module"], activity_id).get("screens") or {}).get(screen_id)
    return {**s, **override} if isinstance(override, dict) else s


def _screen_at(path: str | None) -> str | None:
    return next((sid for sid, s in catalogue()[0].items() if s["path"] == path), None) if path else None


def _item(s: dict, entry: dict | None = None) -> dict:
    """A menu item for screen `s`, named as the menu entry renames it (in both languages) or as the
    screen is named."""
    entry = entry or {}
    renamed = bool(entry.get("label"))
    return {"id": s["id"], "path": s["path"], "label": entry.get("label") or s.get("label"),
            "label_en": entry.get("label_en") if renamed else s.get("label_en"),
            "icon": entry.get("icon") or s.get("icon")}


def _put_beside(menu: list[dict], s: dict) -> bool:
    """Put `s` after the screen that is the place it names, else after one of a module it serves. False: neither is there."""
    screens = catalogue()[0]
    serving = {m for m, _ in SERVED[s["serves"]]()} if s.get("serves") else set()
    for near in (lambda other: other.get("place") == s["beside"], lambda other: other.get("module") in serving):
        for group in menu:
            for i, item in enumerate(group["items"]):
                if near(screens.get(item["id"], {})):
                    group["items"].insert(i + 1, _item(s))
                    return True
    return False


def _dashboard_entry(entry) -> dict:
    return {"id": entry, "size": None} if isinstance(entry, str) else {"id": entry.get("id"), "size": entry.get("size")}


def current(layout: dict) -> dict:
    """A saved layout with its screens and widgets under their modules' current ids: one saved before a module
    was renamed (catalog/legacy_ids.json) still opens them. Read this way, never rewritten."""
    out = dict(layout)
    if isinstance(out.get("home"), str):
        out["home"] = canonical_name(out["home"])
    if isinstance(out.get("menu"), list):
        out["menu"] = [{**g, "items": [{**i, "screen": canonical_name(i["screen"])} if isinstance(i.get("screen"), str) else i
                                       for i in g.get("items") or []]} for g in out["menu"]]
    if isinstance(out.get("dashboard"), list):
        out["dashboard"] = [canonical_name(w) if isinstance(w, str) else {**w, "id": canonical_name(w["id"])} if w.get("id") else w
                            for w in out["dashboard"]]
    return out


@lru_cache(maxsize=1)
def _role_homes() -> dict[str, str]:
    """Where the roles modules make themselves start (`home` in the manifest's `brings_roles`)."""
    from app.framework.loader import manifest_index

    return {r["code"]: r["home"] for m in manifest_index().values() for r in m.get("brings_roles", [])
            if isinstance(r, dict) and r.get("home")}


def defaults(activity_id: str | None, role_code: str | None) -> dict:
    """The activity's layout for this standard role, else the activity's, else general's, in
    the builder's form: {"home": screen id, "menu": [...], "dashboard": [{"id", "size"}]}."""
    act = variants.activity(activity_id)
    general = variants.activity("general")
    per_role = (act.get("roles") or {}).get(role_code or "", {}) or {}
    return {
        "home": per_role.get("home") or _role_homes().get(role_code or "") or _screen_at(act.get("home")) or "core.home",
        "menu": per_role.get("menu") or act.get("menu") or general.get("menu") or [],
        "dashboard": [_dashboard_entry(e) for e in
                      (per_role.get("dashboard") or act.get("dashboard") or general.get("dashboard") or [])],
    }


async def empty(db, active) -> set[str]:
    """The screens that are being replaced and hold nothing in this workspace ("kept")."""
    from sqlalchemy import text

    from app.platform.tenancy.context import bound_tenant_id

    found = set()
    for sid, s in catalogue()[0].items():
        if s.get("kept") and installed(s["module"], active, s.get("feature")):
            rows = " OR ".join(f"EXISTS (SELECT 1 FROM {table} WHERE tenant_id = :t)" for table in s["kept"])
            if not await db.scalar(text(f"SELECT {rows}"), {"t": bound_tenant_id()}):
                found.add(sid)
    return found


def offers(activity_id: str | None, granted: frozenset | set, active_modules: list[str]) -> list[dict]:
    """Menu groups for screens of modules this workspace could switch on (manifest `"offer": true`),
    for whoever may switch them on: the screen itself then asks (ModuleRoute.off in the ERP). The menu
    says what the shop can have, without a trip through the module centre."""
    from app.framework.composition import installable

    if "settings" not in granted:
        return []
    active, out = set(active_modules), []
    for sid, raw in catalogue()[0].items():
        s = screen(sid, activity_id) if raw.get("offer") else None
        if s and not installed(s["module"], active) and installable(s["module"], activity_id)[0]:
            group = s.get("group") or {}
            out.append({"id": group.get("id") or s["module"], "label": group.get("label") or s.get("label"),
                        "label_en": group.get("label_en") or s.get("label_en"), "items": [_item(s)]})
    return out


def resolve(layout: dict | None, activity_id: str | None, role_code: str | None,
            granted: frozenset, active_modules: list[str], extra: dict[str, dict] | None = None,
            activity_override: dict | None = None, without: frozenset = frozenset(),
            finishing: frozenset = frozenset()) -> dict:
    """The home, menu, dashboard and every available screen for a role. `extra`: community modules'
    screens this user may open, by the id an activity's menu uses ("acme.orders/order", ADR-012).
    `without`: what this workspace doesn't have yet of what a screen can need, and the screens that kept nothing. `finishing`: the modules that are off and
    still bring something to a contribution point (messages.finishing)."""
    from app.platform.permissions.access import of_a_feature_off

    base = defaults(activity_id, role_code)
    # A published layout-studio override replaces the activity's defaults for this role, key by
    # key; the workspace's own layout still wins over both (step 7).
    if activity_override:
        for key in ("home", "menu", "dashboard"):
            if key in activity_override:
                base[key] = activity_override[key]
    layout = layout or {}
    active = set(active_modules)
    granted = frozenset(granted) - of_a_feature_off(active)
    extra = extra or {}

    def visible(screen_id: str) -> dict | None:
        if screen_id in extra:
            return extra[screen_id]
        s = screen(screen_id, activity_id)
        if not s or not installed(s["module"], active, s.get("feature")) or not allowed(s.get("permission"), granted):
            return None
        if s.get("needs") in without or s["id"] in without or (s.get("instead") and visible(s["instead"])):
            return None
        if s.get("serves") and not any(
                (m in finishing or installed(m, active)) and allowed(p, granted) for m, p in SERVED[s["serves"]]()):
            return None
        return s

    menu = []
    for group in layout.get("menu") or base["menu"]:
        items = []
        for entry in group.get("items") or []:
            s = visible(entry["screen"])
            if s:
                items.append(_item(s, entry))
        if items:
            menu.append({"id": group.get("id"), "label": group.get("label"), "label_en": group.get("label_en"),
                         "items": items})

    available = [{"id": s["id"], "path": s["path"], "label": s.get("label"), "label_en": s.get("label_en"),
                  "icon": s.get("icon"), "module": s["module"]}
                 for sid in catalogue()[0] if (s := visible(sid))]

    home = visible(layout.get("home") or base["home"])
    # A menu arranges, it never hides: a screen of an installed module the role may open that no
    # group placed is appended once, where the screen says it belongs. The home is exempt (the
    # shell features it on its own) and a path already in the menu is left alone.
    placed = {item["path"] for group in menu for item in group["items"]}
    placed.add("/")  # the index screen: the shell's brand link and the index route reach it
    if home:
        placed.add(home["path"])
    fallback: list[dict] = []
    beside: list[dict] = []
    for sid in catalogue()[0]:
        s = visible(sid)
        if not s or s["path"] in placed:
            continue
        if s.get("within") and catalogue()[0][s["within"]]["path"] in placed:
            continue
        placed.add(s["path"])
        if s.get("beside"):
            beside.append(s)
            continue
        item = _item(s)
        declared = s.get("group")
        gid = str(declared.get("id") or "") if isinstance(declared, dict) else ""
        if not GROUP_ID.match(gid):
            fallback.append(item)
            continue
        for group in menu:
            if group.get("id") == gid:
                group["items"].append(item)
                break
        else:
            label = str(declared.get("label") or s.get("label") or gid)[:64]
            label_en = declared.get("label_en") if declared.get("label") else s.get("label_en")
            menu.append({"id": gid, "label": label, "label_en": label_en, "items": [item]})
    for s in beside:
        if not _put_beside(menu, s):
            fallback.append(_item(s))
    if fallback:
        existing = next((g for g in menu if g.get("id") == FALLBACK_GROUP[0]), None)
        if existing is not None:
            existing["items"].extend(fallback)
        else:
            menu.append({"id": FALLBACK_GROUP[0], "label": FALLBACK_GROUP[1], "label_en": FALLBACK_GROUP[2],
                         "items": fallback})

    widgets = catalogue()[1]
    dashboard = []
    for entry in layout.get("dashboard") or base["dashboard"]:
        e = _dashboard_entry(entry)
        w = widgets.get(e["id"])
        if w and installed(w["module"], active, w.get("feature")) and allowed(w.get("permission"), granted):
            dashboard.append({"id": w["id"], "label": w.get("label"), "module": w["module"], "size": e["size"] or w.get("size")})

    # `shell`: the activity's default navigation placement (framework/layout_schema.SHELL_IDS), or
    # None for the classic look. A person's own choice in Appearance always wins over it.
    shell = variants.activity(activity_id).get("shell")
    return {"home": home["path"] if home else "/", "menu": menu, "dashboard": dashboard, "screens": available,
            "custom": bool(layout), "shell": shell if shell in SHELL_IDS else None}


def check_layout(layout: dict) -> dict:
    """A role layout from the builder, cleaned: known screens and widgets, sane sizes."""
    layout = current(layout)
    screens, widgets = catalogue()
    out: dict = {}
    home = layout.get("home")
    if home:
        if home not in screens:
            raise HTTPException(422, f"شاشة غير معروفة: {home}")
        out["home"] = home

    menu, seen_groups, seen_screens = [], set(), set()
    for group in (layout.get("menu") or [])[:12]:
        gid = str(group.get("id") or "").strip()
        label = str(group.get("label") or "").strip()[:64]
        if not GROUP_ID.match(gid) or gid in seen_groups:
            raise HTTPException(422, f"معرّف مجموعة غير صالح: {gid or '—'}")
        if not label:
            raise HTTPException(422, "اسم المجموعة مطلوب")
        seen_groups.add(gid)
        items = []
        for entry in (group.get("items") or [])[:60]:
            sid = entry.get("screen")
            if sid not in screens:
                raise HTTPException(422, f"شاشة غير معروفة: {sid}")
            if sid in seen_screens:
                raise HTTPException(422, f"الشاشة مكررة في القائمة: {screens[sid].get('label')}")
            seen_screens.add(sid)
            item = {"screen": sid}
            if (entry.get("label") or "").strip() and entry["label"].strip() != screens[sid].get("label"):
                item["label"] = entry["label"].strip()[:64]
                if (entry.get("label_en") or "").strip():
                    item["label_en"] = entry["label_en"].strip()[:64]
            if ICON.match(str(entry.get("icon") or "")) and entry["icon"] != screens[sid].get("icon"):
                item["icon"] = entry["icon"]
            items.append(item)
        label_en = str(group.get("label_en") or "").strip()[:64]
        menu.append({"id": gid, "label": label, **({"label_en": label_en} if label_en else {}), "items": items})
    if not any(g["items"] for g in menu):
        raise HTTPException(422, "القائمة تحتاج شاشة واحدة على الأقل")
    out["menu"] = menu

    dashboard, seen_widgets = [], set()
    for entry in (layout.get("dashboard") or [])[:24]:
        e = _dashboard_entry(entry)
        if e["id"] not in widgets:
            raise HTTPException(422, f"عنصر لوحة غير معروف: {e['id']}")
        if e["id"] in seen_widgets:
            continue
        seen_widgets.add(e["id"])
        if e["size"] not in (None, *SIZES):
            raise HTTPException(422, f"مقاس غير صالح: {e['size']}")
        dashboard.append({"id": e["id"], **({"size": e["size"]} if e["size"] and e["size"] != widgets[e["id"]].get("size") else {})})
    out["dashboard"] = dashboard
    return out
