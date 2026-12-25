"""Section versions ahead of time (ADR-021 D5, PLAN M1-07): `manage.py site upgrade-documents` and
`manage.py site census`, which manage.py runs as `python -m app.platform.site.versions` with the
shared backend on the path, on a checkout and in the server image alike.

- `upgrade_document()` is one stored schema-2 document with every section at its type's current
  version and in a current variant (a replaced variant becomes its replacement). Pure; the stored
  document is never changed. A section it cannot read (an unknown type, a version newer than this
  code or no version) is left as stored and listed. A chain that raises, or an upgraded section
  that fails the save checks, is an `UpgradeFailure`.
- `upgrade_documents()` runs it over every workspace that has site documents, each in one
  transaction with the workspace bound: each changed draft is snapshotted first (as a save does),
  drafts and published documents are written and every changed page is audited. Revisions and
  draft snapshots stay as stored (they are upgraded when restored, `restored()`), but their
  chains run too, so a restore cannot meet one that fails. `dry_run` writes nothing.
- `census()` reads every workspace's documents, revisions and snapshots and counts types, versions
  and variants, so nothing is removed from a type while a stored section still uses it.

The release (deploy/server/deploy.sh) runs `upgrade-documents --dry-run` and `census` right after
`db migrate`: a failure stops it there, like a failed migration. It writes the upgrade once the new
release serves, since the one still serving until then cannot read a newer version and would drop
those sections; meanwhile the new code upgrades older sections in memory (`assemble`).
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import sys
import uuid
from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field

from .documents import is_schema2
from .sections.declare import SectionType
from .sections.kinds import ERROR
from .sections.validate import live_variant, section_problems, upgrade_section

PLACES = ("draft", "published", "revision", "snapshot")


class UpgradeFailure(Exception):
    """A section whose chain raised or whose upgraded form fails the save checks."""


@dataclass
class Upgrade:
    document: object                                  # the stored document itself when nothing changed
    changes: list[dict] = field(default_factory=list)  # {section, type, from, to, variant?: [old, new]}
    left: list[dict] = field(default_factory=list)     # {section, type, why}: left as stored


def _types() -> Mapping[str, SectionType]:
    from .sections import registry

    return registry().types


def _left(section, why: str) -> dict:
    sid = section.get("id") if isinstance(section, dict) else None
    kind = section.get("type") if isinstance(section, dict) else None
    return {"section": sid if isinstance(sid, str) else None, "type": kind if isinstance(kind, str) else None,
            "why": why}


def _upgrade_section(section, types: Mapping[str, SectionType], path: str) -> tuple[object, dict | None, dict | None]:
    """(the section to store, what changed or None, why it was left or None)."""
    if not isinstance(section, dict):
        return section, None, _left(section, "not a section")
    t = types.get(section.get("type")) if isinstance(section.get("type"), str) else None
    if t is None:
        return section, None, _left(section, "a type this code does not declare")
    version = section.get("type_version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        return section, None, _left(section, "no readable type_version")
    if version > t.version:
        return section, None, _left(section, f"v{version}, newer than this code's v{t.version}")
    where = f"{path} ({section.get('id')}, {t.id} v{version})"
    out = section
    if version < t.version:
        try:
            out = upgrade_section(t, section)
        except Exception as err:  # the type's own migration: any error is the chain's
            raise UpgradeFailure(f"{where}: the chain to v{t.version} failed: {type(err).__name__}: {err}") from err
    change: dict = {"section": section.get("id"), "type": t.id, "from": version, "to": t.version}
    v = live_variant(t, out.get("variant"))
    if v is not None and v.id != out.get("variant"):
        out = copy.deepcopy(out) if out is section else out
        change["variant"] = [out["variant"], v.id]
        out["variant"] = v.id
    phone = out.get("variant_phone")
    p = live_variant(t, phone) if isinstance(phone, str) else None
    if p is not None and p.id != phone:  # replaced; dropped when it is now the variant itself
        out = copy.deepcopy(out) if out is section else out
        out["variant_phone"] = None if p.id == out.get("variant") else p.id
        change["variant_phone"] = [phone, out["variant_phone"]]
    elif p is not None and "variant" in change and p.id == out.get("variant"):
        out["variant_phone"] = None
        change["variant_phone"] = [phone, None]
    if out is section:
        return section, None, None
    problems = [str(pr) for pr in section_problems(out, types) if pr.level == ERROR]
    if problems:
        raise UpgradeFailure(f"{where}: the upgraded section fails the save checks: {'; '.join(problems[:3])}")
    return out, change, None


def upgrade_document(tree, types: Mapping[str, SectionType] | None = None, *, strict: bool = True) -> Upgrade:
    """`tree` with every section it can read at its type's current version and variant. Anything
    but a schema-2 document with sections (schema 1, the site document) comes back as it is.
    `strict=False` leaves a section whose upgrade fails as stored instead of raising."""
    if not is_schema2(tree) or not isinstance(tree.get("sections"), list):
        return Upgrade(tree)
    types = _types() if types is None else types
    result = Upgrade(tree)
    sections = []
    for n, section in enumerate(tree["sections"]):
        try:
            new, change, left = _upgrade_section(section, types, f"sections.{n}")
        except UpgradeFailure as err:
            if strict:
                raise
            new, change, left = section, None, _left(section, str(err))
        sections.append(new)
        if change:
            result.changes.append(change)
        if left:
            result.left.append(left)
    if result.changes:
        result.document = {**tree, "sections": sections}
    return result


def restored(tree):
    """A revision or draft snapshot as it goes back into the draft (D5): upgraded, with any section
    that cannot be upgraded left as stored, as the renderer reads it."""
    return upgrade_document(tree, strict=False).document


# ─── the database ────────────────────────────────────────────────────────────


async def _workspaces(db, tenant: str | None) -> list[tuple[uuid.UUID, str]]:
    from sqlalchemy import select

    from app.platform.tenancy.models import Tenant

    from .models import SitePage

    q = select(Tenant.id, Tenant.slug).order_by(Tenant.slug)
    if tenant is None:
        return [tuple(r) for r in (await db.execute(q.where(Tenant.id.in_(select(SitePage.tenant_id))))).all()]
    try:
        q = q.where(Tenant.id == uuid.UUID(tenant))
    except ValueError:
        q = q.where(Tenant.slug == tenant)
    rows = [tuple(r) for r in (await db.execute(q)).all()]
    if not rows:
        raise LookupError(f"no workspace {tenant!r}")
    return rows


def _checked(tree, types, where: str) -> Upgrade:
    try:
        return upgrade_document(tree, types)
    except UpgradeFailure as err:
        raise UpgradeFailure(f"{where}, {err}") from None


async def _upgrade_workspace(db, tid: uuid.UUID, slug: str, types, *, dry_run: bool) -> dict:
    from sqlalchemy import select

    from app.platform.audit.service import log as audit_log
    from app.platform.tenancy.context import bind_tenant

    from .models import SitePage, SitePageDraftSnapshot, SitePageRevision
    from .service import _snapshot_draft

    done = {"workspace": slug, "pages": 0, "sections": Counter(), "checked": 0, "left": []}
    await bind_tenant(db, tid)
    q = select(SitePage).order_by(SitePage.created_at, SitePage.id)
    for page in (await db.scalars(q if dry_run else q.with_for_update())).all():
        where = f"{slug}, page {page.id}"
        draft = _checked(page.draft_tree, types, f"{where} (draft)")
        published = _checked(page.published_tree, types, f"{where} (published)")
        for place, up in (("draft", draft), ("published", published)):
            done["left"] += [{**x, "page": str(page.id), "place": place} for x in up.left]
            done["sections"][place] += len(up.changes)
        if not (draft.changes or published.changes):
            continue
        done["pages"] += 1
        if dry_run:
            continue
        if draft.changes:
            await _snapshot_draft(db, page)
            page.draft_tree = draft.document
        if published.changes:
            page.published_tree = published.document
        await audit_log(db, "site_documents", "upgrade", None, "release", page.id,
                        changes={"draft": draft.changes, "published": published.changes})
    for model, place in ((SitePageRevision, "revision"), (SitePageDraftSnapshot, "snapshot")):
        for pid, rid, tree in (await db.execute(select(model.page_id, model.id, model.tree))).all():
            up = _checked(tree, types, f"{slug}, page {pid} ({place} {rid})")
            done["left"] += [{**x, "page": str(pid), "place": place} for x in up.left]
            done["checked"] += 1
    await db.flush()
    return done


async def upgrade_documents(sessionmaker, types=None, *, tenant: str | None = None, dry_run: bool = False,
                            say=print) -> list[dict]:
    """Every workspace's documents (or `tenant`'s, a slug or an id) at the current versions, one
    transaction per workspace, in slug order. Stops at the first `UpgradeFailure`: that workspace
    is left as it was and later ones are not reached."""
    from sqlalchemy import text

    from app.platform.tenancy.context import current_tenant_id

    types = _types() if types is None else types
    async with sessionmaker() as db:
        async with db.begin():
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            workspaces = await _workspaces(db, tenant)
    out = []
    for tid, slug in workspaces:
        try:
            async with sessionmaker() as db:
                async with db.begin():
                    done = await _upgrade_workspace(db, tid, slug, types, dry_run=dry_run)
        finally:
            current_tenant_id.set(None)
        n = sum(done["sections"].values())
        if n:
            say(f"  {slug}: {n} section(s) on {done['pages']} page(s) "
                f"(drafts {done['sections']['draft']}, published {done['sections']['published']})"
                + (" would be upgraded" if dry_run else " upgraded"))
        for x in done["left"]:
            say(f"  {slug}: left as stored: page {x['page']} ({x['place']}), {x['section']} {x['type']}: {x['why']}")
        out.append(done)
    return out


async def census(sessionmaker, types=None) -> dict:
    """Read-only: per type, how many stored sections use it, at which versions, in which variants,
    where (draft, published, revision, snapshot) and in how many workspaces."""
    from sqlalchemy import select, text

    from .models import SitePage, SitePageDraftSnapshot, SitePageRevision

    types = _types() if types is None else types
    documents, schema1 = Counter(), Counter()
    seen = defaultdict(lambda: {"sections": 0, "workspaces": set(), "versions": Counter(), "variants": Counter(),
                                "where": Counter()})
    async with sessionmaker() as db:
        async with db.begin():
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            rows = [(t, "draft", d) for t, d in (await db.execute(select(SitePage.tenant_id, SitePage.draft_tree))).all()]
            rows += [(t, "published", p) for t, p in
                     (await db.execute(select(SitePage.tenant_id, SitePage.published_tree))).all()]
            for model, place in ((SitePageRevision, "revision"), (SitePageDraftSnapshot, "snapshot")):
                rows += [(t, place, tree) for t, tree in (await db.execute(select(model.tenant_id, model.tree))).all()]
    for tid, place, tree in rows:
        if tree is None:
            continue
        if not is_schema2(tree):
            schema1[place] += 1
            continue
        documents[place] += 1
        for s in tree.get("sections") if isinstance(tree.get("sections"), list) else ():
            if not isinstance(s, dict):
                continue
            entry = seen[s.get("type") if isinstance(s.get("type"), str) else "?"]
            entry["sections"] += 1
            entry["workspaces"].add(tid)
            entry["versions"][str(s.get("type_version"))] += 1
            entry["variants"][str(s.get("variant"))] += 1
            entry["where"][place] += 1
    out_types = {}
    for type_id in sorted(set(seen) | set(types)):
        t, entry = types.get(type_id), seen.get(type_id)
        out_types[type_id] = {
            "current": t.version if t else None,
            "sections": entry["sections"] if entry else 0,
            "workspaces": len(entry["workspaces"]) if entry else 0,
            "versions": dict(sorted(entry["versions"].items())) if entry else {},
            "variants": dict(sorted(entry["variants"].items())) if entry else {},
            "where": {p: entry["where"][p] for p in PLACES if entry["where"][p]} if entry else {},
            "replaced": {v.id: v.replaced_by for v in t.variants if v.replaced_by} if t else {},
        }
    return {"workspaces": len({tid for tid, _, tree in rows if is_schema2(tree)}),
            "documents": {p: documents[p] for p in PLACES}, "schema1": {p: schema1[p] for p in PLACES if schema1[p]},
            "types": out_types}


def census_text(c: dict) -> list[str]:
    def counts(d: Mapping) -> str:
        return ", ".join(f"{k} {v}" for k, v in d.items()) or "none"

    lines = [f"Site census: schema-2 documents in {c['workspaces']} workspace(s): {counts(c['documents'])}"
             + (f"; still schema 1: {counts(c['schema1'])}" if c["schema1"] else "")]
    for type_id, t in c["types"].items():
        name = f"{type_id} (v{t['current']})" if t["current"] else f"{type_id} (not declared by this code)"
        if not t["sections"]:
            lines.append(f"  {name}: unused")
            continue
        notes = []
        if t["current"]:
            older = sum(n for v, n in t["versions"].items() if v.isdigit() and int(v) < t["current"])
            newer = sum(n for v, n in t["versions"].items() if v.isdigit() and int(v) > t["current"])
            notes += [f"{older} older than v{t['current']}"] * bool(older) + [f"{newer} newer"] * bool(newer)
            notes += [f"{t['variants'][v]} in replaced variant {v} (→ {r})" for v, r in t["replaced"].items()
                      if t["variants"].get(v)]
        lines.append(f"  {name}: {t['sections']} section(s) in {t['workspaces']} workspace(s); "
                     f"versions {counts({'v' + k: n for k, n in t['versions'].items()})}; "
                     f"variants {counts(t['variants'])}; {counts(t['where'])}"
                     + (f" [{'; '.join(notes)}]" if notes else ""))
    return lines


# ─── python -m app.platform.site.versions ────────────────────────────────────


async def _main(args: argparse.Namespace) -> int:
    from app.db.base import AsyncSessionLocal, engine
    from app.models.registry import load_all_models
    from app.platform.tenancy.context import install_tenancy_events

    load_all_models()
    install_tenancy_events()
    try:
        if args.command == "census":
            c = await census(AsyncSessionLocal)
            print(json.dumps(c, ensure_ascii=False) if args.json else "\n".join(census_text(c)))
            return 0
        print(f"Site documents: {'checking (dry run, nothing is written)' if args.dry_run else 'upgrading'}")
        try:
            done = await upgrade_documents(AsyncSessionLocal, tenant=args.tenant, dry_run=args.dry_run)
        except UpgradeFailure as err:
            print(f"✘ {err}\n  Nothing in that workspace was changed, and the ones after it were not reached.",
                  file=sys.stderr)
            return 1
        except LookupError as err:
            print(f"✘ {err}", file=sys.stderr)
            return 1
        sections = sum(sum(d["sections"].values()) for d in done)
        pages = sum(d["pages"] for d in done)
        changed = sum(1 for d in done if d["pages"])
        print(f"{sections} section(s) on {pages} page(s) in {changed} of {len(done)} workspace(s) "
              f"{'would be upgraded' if args.dry_run else 'upgraded'}; "
              f"{sum(d['checked'] for d in done)} revision(s) and snapshot(s) checked, left as stored.")
        return 0
    finally:
        await engine.dispose()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m app.platform.site.versions", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="command", required=True)
    up = sub.add_parser("upgrade-documents", help="every stored section at its type's current version")
    up.add_argument("--tenant", help="one workspace, by slug or id")
    up.add_argument("--dry-run", action="store_true", help="run every chain and check the result; write nothing")
    cen = sub.add_parser("census", help="read-only: types, versions and variants in use")
    cen.add_argument("--json", action="store_true")
    return asyncio.run(_main(p.parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
