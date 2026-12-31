"""Sizes: a ready-made pick of what an activity's modules can do, asked when a shop is set up (ADR-024 D8).

In activity.json, the first one being what a shop gets when nobody picked:
    "sizes": [{"id": "tables", "name": "…", "name_en": "…", "on": ["restaurant", "restaurant.tables"]}]

`on` names modules and features. A size answers for every feature of the modules it names: on when it is in the list, off when it isn't.
It has no power of its own: `start` writes the rows a person's switches would, and `tenants.size` is only for showing what was picked.
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog import activities
from app.framework import features
from app.framework.loader import manifest_index
from app.platform.tenancy.models import Tenant

KEYS = {"id", "name", "name_en", "on"}


def of(activity: str | None) -> list[dict]:
    """The activity's sizes, as declared; none for most."""
    return list(activities().get(activity or "", {}).get("sizes", ()))


def offered(activity: str | None) -> list[dict]:
    """What to ask whoever sets a shop up: id and names. Nothing where there is no choice."""
    return [{key: s[key] for key in ("id", "name", "name_en")} for s in found] if len(found := of(activity)) > 1 else []


def asked(ids: list[str]) -> dict[str, list[dict]]:
    """The activities among these that ask, and what to ask."""
    return {activity: found for activity in ids if (found := offered(activity))}


def pick(activity: str | None, size: str | None) -> str | None:
    """The size a new shop gets: the one asked for, or the first. LookupError when the activity has no such size."""
    ids = [s["id"] for s in of(activity)]
    if size and size not in ids:
        raise LookupError(f"{activity} has no size {size!r}")
    return size or next(iter(ids), None)


def effect(activity: str | None, size: str | None) -> list[tuple[str, bool]]:
    """What the size turns on and off: its modules, then each of their features. It writes nothing. [] for a size this version doesn't know."""
    on = next((s["on"] for s in of(activity) if s["id"] == size), [])
    modules = [name for name in on if "." not in name]
    return [(name, True) for name in modules] + [(name, name in on) for name, f in features.declared().features.items() if f.module in modules]


async def start(db: AsyncSession, tenant: Tenant, size: str | None) -> None:
    """A new shop's size: remembered, and its features written for the whole company. A size this version doesn't know is skipped, so an older
    installation still sets up. The caller has turned its modules on, and commits."""
    if not (found := effect(tenant.sector, size)):
        return
    tenant.size = size
    db.add_all(features.WorkspaceChoice(tenant_id=tenant.id, name=name, place_id=tenant.id, value="on" if on else "off", source="size")
               for name, on in found if "." in name)
    await db.flush()
    features.forget(db)


# ── The rules, for the tests and CI ─────────────────────────────────────────────────────────────

def problems() -> list[str]:
    """What is wrong with the sizes the activities declare."""
    from app.framework.composition import base_modules, installable

    index, declared, found = manifest_index(), features.declared().features, []
    for activity in activities():
        seen: set[str] = set()
        for one in of(activity):
            size, on = f"{activity}/{one.get('id')}", one.get("on") or []
            found += [f"{size}: unknown key {key!r}" for key in sorted(set(one) - KEYS)]
            found += [f"{size}: {key!r} is missing" for key in ("name", "name_en") if not str(one.get(key) or "").strip()]
            if not features.ID.match(str(one.get("id") or "")):
                found.append(f"{size}: the id must be up to 32 small letters, digits and underscores")
            if one.get("id") in seen:
                found.append(f"{size}: the id is used twice")
            seen.add(one.get("id"))
            if not on:
                found.append(f"{size}: 'on' names the modules it answers for")
            for name in on:
                if name not in (declared if "." in name else index):
                    found.append(f"{size}: turns on {name!r}, which nothing declares")
                elif "." not in name and not installable(name, activity)[0]:
                    found.append(f"{size}: turns on {name!r}, which this activity can't have")
                elif "." in name:
                    if name.split(".")[0] not in on:
                        found.append(f"{size}: turns on {name!r} and doesn't name its module")
                    found += [f"{size}: turns on {name!r} without {need!r}, which it needs" for need in declared[name].needs
                              if need not in on and ("." in need or need not in base_modules(activity))]
    return found


def broken_since(before: dict[str, list[dict]], now: dict[str, list[dict]]) -> list[str]:
    """Sizes that are merged and gone (activity → its sizes): shops and licence keys name them. An activity that is gone takes its own with it."""
    return [f"{activity}/{one['id']}: a size's id is for good" for activity, sizes in sorted(before.items()) if activity in now
            for one in sizes if one["id"] not in {s["id"] for s in now[activity]}]
