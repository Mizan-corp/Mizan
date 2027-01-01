"""Site pages: drafts, publish, revisions and rollback (ADR-015 step S2).

The studio autosaves drafts; only publish changes what the public renderer serves
(page-engine.md: "Autosave writes the draft only; nothing reaches the public site until
publish"). Every tree is validated by the one validator shared with the SDK
(app/framework/manifest.page_problems, ADR-016 D4) before it is stored.

Functions take the database session and plain values, do one business operation in one
transaction, and raise HTTPException with an Arabic message for the user
(docs/MODULE_STANDARD.md).
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.framework.manifest import page_problems, page_url
from app.platform.site import stand_ins
from app.platform.site.data_reads import data_read_sources, has_data_reads
from app.platform.site.addresses import RESERVED, Addresses
from app.platform.site.assemble import has_data_bindings
from app.platform.site.documents import clean_document, document_problems, is_schema2, place_problems
from app.platform.site.models import SitePage, SitePageDraftSnapshot, SitePageRevision, SiteSettings
from app.platform.site.outside_links import allowed_embed, allowed_outside, markup_images_off_site
from app.platform.site.sections.kinds import CAN_WAIT, MUST, Problem
from app.platform.site.site_document import SITE_KIND, default_site_document, languages_of, site_document_problems
from app.platform.site.versions import restored
from app.platform.tenancy.context import current_tenant_id
from app.platform.tenancy.models import Tenant

SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_HOST_RE = re.compile(r"[a-z0-9][a-z0-9.-]{0,252}")
LANGUAGES = ("ar", "en")  # ADR-015 D7: Arabic and English first.
MAX_TREE_BYTES = 200_000  # the bound the studio's preview bridge enforces
MAX_DRAFT_SNAPSHOTS = 30  # per page; the oldest are pruned on write (a draft is not history)
# The section editor saves at every pause in the typing. Its drafts are all kept for this long; of the older ones, the last in every ten minutes.
EDITOR_DRAFTS_WHOLE = timedelta(minutes=5)


def check_tree(tree) -> None:
    if not isinstance(tree, dict):
        raise HTTPException(422, "شجرة الصفحة غير صالحة")
    if len(json.dumps(tree, ensure_ascii=False).encode()) > MAX_TREE_BYTES:
        raise HTTPException(422, "الصفحة أكبر من الحد المسموح")
    problems = page_problems(tree, LANGUAGES)
    if problems:
        raise HTTPException(422, "شجرة الصفحة غير صالحة: " + problems[0])


async def check_bound_tree(db: AsyncSession, tree: dict) -> None:
    """Shape plus active trusted provider compatibility, before any page write."""
    check_tree(tree)
    from app.framework.activation import get_active_modules
    from app.framework.storefront_runtime import SourceContext, SourceUnavailable
    from .storefront.registry import scalar_registry, collection_registry, item_resolver
    from .storefront.bindings import validate_tree_bindings
    try:
        context=SourceContext(current_tenant_id.get(), 'en', frozenset(await get_active_modules(db)))
        from .storefront.repeats import has_repeat
        from .storefront.card_runtime import has_card, card_plan
        if has_card(tree):
            card_plan(tree, scalar_registry(db), context, item_resolver(db))
        elif has_repeat(tree):
            from .storefront.composition import validate_composition
            validate_composition(tree,scalar_registry(db),collection_registry(db),context,item_resolver(db))
        else:
            validate_tree_bindings(tree,scalar_registry(db),context,lambda t:page_problems(t,LANGUAGES),item_resolver(db))
    except SourceUnavailable:
        raise HTTPException(422,"Page binding source is unavailable or incompatible.") from None


def _problem_detail(message: str, problems) -> dict:
    """A 422 body the editor can act on: every problem with the field path it jumps to."""
    return {"message": message,
            "problems": [{"path": p.path, "message": p.message, "level": p.level} for p in problems[:50]]}


async def _other_section_ids(db: AsyncSession, page_id: uuid.UUID | None) -> set[str]:
    """Section ids held by the site's other documents, drafts and published (ids are unique in
    the site, ADR-021 D2). Only the ids travel, not the trees."""
    path = text("'$.sections[*].id'::jsonpath")
    q = select(func.jsonb_path_query_array(SitePage.draft_tree, path),
               func.jsonb_path_query_array(SitePage.published_tree, path))
    if page_id is not None:
        q = q.where(SitePage.id != page_id)
    tid = current_tenant_id.get()
    if tid is not None:
        q = q.where(SitePage.tenant_id == tid)
    out: set[str] = set()
    for row in (await db.execute(q)).all():
        for ids in row:
            out.update(i for i in ids or () if isinstance(i, str))
    return out


async def _section_types(db: AsyncSession) -> dict:
    """The section types this workspace may use: the platform's and its active modules'."""
    from app.framework.activation import get_active_modules

    from .sections import registry

    return registry().available(await get_active_modules(db))


async def document_check(db: AsyncSession, tree, *, kind: str, template: str | None,
                         page_id: uuid.UUID | None = None, languages=None, publish: bool = False,
                         types: dict | None = None, live=None) -> tuple:
    """A schema-2 document (ADR-021 D2, D6) or the site document (D7) as a save or a publish
    would store it (rich text cleaned), with every problem found. `live`: what is published of it now."""
    if kind == SITE_KIND:
        return tree, site_document_problems(tree, publish=publish)
    types = types if types is not None else await _section_types(db)
    if is_schema2(tree) and isinstance(tree.get("sections"), list) and not publish:
        tree = clean_document(tree, types)
    problems = document_problems(tree, kind=kind, template=template, types=types, site_languages=languages,
                                 publish=publish, other_ids=await _other_section_ids(db, page_id))
    if publish:
        ours = {f"sections.{place}" for _, place in stand_ins.added(tree, live, languages)}
        problems = [p for p in problems if p.path not in ours or p.level != CAN_WAIT] + [
            Problem(path, "has our words in a customer's place", MUST) for path in sorted(ours)]
    return tree, problems


async def check_document(db: AsyncSession, tree, *, kind: str, template: str | None,
                         page_id: uuid.UUID | None = None, languages=None, publish: bool = False, live=None) -> dict:
    """The document checked for a save or a publish; returns it as stored. A save is refused on
    a wrong shape, a publish also on what is missing in the site's languages (`must`). Run here,
    never when a visitor opens the page."""
    tree, problems = await document_check(db, tree, kind=kind, template=template, page_id=page_id,
                                          languages=languages, publish=publish, live=live)
    blocking = [p for p in problems if p.level != "can_wait"]
    if blocking:
        what = "إعدادات الموقع" if kind == SITE_KIND else "الصفحة"
        raise HTTPException(422, _problem_detail(
            f"{what} ناقصة ومش ممكن تتنشر كده" if publish else f"محتوى {what} غير صالح", blocking))
    return tree


async def site_languages(db: AsyncSession, *, draft: bool = False) -> tuple[str, ...] | None:
    """The site's languages from its site document (ADR-021 D11), the default first: the draft's
    for the «انشر» press, which publishes it too, the live one otherwise. None without one."""
    q = select(SitePage.draft_tree if draft else SitePage.published_tree).where(SitePage.kind == SITE_KIND)
    tid = current_tenant_id.get()
    if tid is not None:
        q = q.where(SitePage.tenant_id == tid)
    return languages_of(await db.scalar(q))


async def check_page_tree(db: AsyncSession, page: SitePage | None, tree, *, kind: str = "page",
                          template: str | None = None) -> dict:
    """The save check for either schema: schema-2 documents (and every template and group) by
    the section registry, schema-1 page trees as before."""
    kind = page.kind if page is not None else kind
    template = page.template if page is not None else template
    if kind != "page" or is_schema2(tree):
        return await check_document(db, tree, kind=kind, template=template,
                                    page_id=page.id if page is not None else None)
    await check_bound_tree(db, tree)
    return tree


def check_titles(titles) -> dict:
    if not isinstance(titles, dict):
        raise HTTPException(422, "عناوين الصفحة غير صالحة")
    out = {}
    for lang, title in titles.items():
        if lang not in LANGUAGES or not isinstance(title, str) or not title.strip() or len(title) > 120:
            raise HTTPException(422, "عنوان الصفحة غير صالح")
        out[lang] = title.strip()
    if not out:
        raise HTTPException(422, "الصفحة تحتاج عنوانًا واحدًا على الأقل")
    return out


def check_slug(slug) -> str:
    if not isinstance(slug, str) or not SLUG.match(slug) or len(slug) > 80:
        raise HTTPException(422, "رابط الصفحة غير صالح (حروف وأرقام لاتينية صغيرة وشرطات فقط)")
    if slug in RESERVED:  # /en is the site in English (site/addresses.py)
        raise HTTPException(422, "الرابط ده محجوز، اختار رابط تاني للصفحة")
    return slug


def page_token(page: SitePage) -> str:
    """Opaque snapshot token. Equality is checked only after a fresh locked read."""
    snapshot = {"id": str(page.id), "status": page.status, "titles": page.titles,
                "draft": page.draft_tree, "published": page.published_tree,
                "updated_at": page.updated_at.isoformat() if page.updated_at else None}
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


async def get_page(db: AsyncSession, page_id: uuid.UUID, *, locked: bool = False) -> SitePage:
    if locked:
        result = await db.execute(select(SitePage).where(SitePage.id == page_id)
                                  .with_for_update().execution_options(populate_existing=True))
        page = result.scalar_one_or_none()
    else:
        page = await db.get(SitePage, page_id)
    if page is None:
        raise HTTPException(404, "الصفحة غير موجودة")
    return page


async def list_pages(db: AsyncSession, kind: str = "page") -> list[SitePage]:
    res = await db.execute(select(SitePage).where(SitePage.kind == kind).order_by(SitePage.created_at))
    return list(res.scalars())


async def create_page(db: AsyncSession, *, slug: str | None, titles: dict, tree: dict | None = None,
                      kind: str = "page", template: str | None = None) -> SitePage:
    """A page (with its address), a site's template or group (ADR-021 D6: one of each name), or
    its site document (D7: one per site, started from the workspace's name when no tree is given)."""
    if kind == SITE_KIND:
        if slug is not None or template is not None:
            raise HTTPException(422, "إعدادات الموقع ليس لها رابط ولا اسم قالب")
        titles = check_titles(titles) if titles else {}
        if tree is None:
            tid = current_tenant_id.get()
            tree = default_site_document(await db.scalar(select(Tenant.name).where(Tenant.id == tid))
                                         if tid is not None else None)
    else:
        problems = place_problems(kind, template)
        if problems:
            raise HTTPException(422, _problem_detail("نوع الصفحة غير صالح", problems))
        if kind == "page":
            slug = check_slug(slug)
        elif slug is not None:
            raise HTTPException(422, "القوالب والأجزاء المشتركة ليس لها رابط")
        titles = check_titles(titles)
    page = SitePage(slug=slug, titles=titles, kind=kind, template=template)
    if tree is not None:
        page.draft_tree = await check_page_tree(db, None, tree, kind=kind, template=template)
    db.add(page)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, {"page": "يوجد صفحة بهذا الرابط بالفعل", SITE_KIND: "الموقع له إعدادات بالفعل"}
                            .get(kind, "الموقع فيه القالب ده بالفعل")) from None
    return page


async def save_draft(db: AsyncSession, page_id: uuid.UUID, *, tree: dict, titles: dict | None = None, expected_token: str | None = None) -> SitePage:
    """Autosave and explicit save: the draft only, never the published tree."""
    page = await get_page(db, page_id, locked=True)
    if expected_token is not None and expected_token != page_token(page):
        await db.rollback()
        raise HTTPException(409, "The page changed in another session. Your local edits were not saved.")
    if page.status == "archived":
        raise HTTPException(409, "الصفحة مؤرشفة؛ أعد فتحها قبل التعديل")
    tree = await check_page_tree(db, page, tree)
    # The state being replaced stays recoverable: a wrong delete or a bad bulk edit
    # is undoable tomorrow and from another machine, not only in this session.
    await _snapshot_draft(db, page)
    page.draft_tree = tree
    if titles is not None:
        page.titles = check_titles(titles)
    await db.commit()
    # func.now() onupdate leaves updated_at expired; refresh it inside the session,
    # an expired-attribute read after commit is implicit IO and breaks under async.
    await db.refresh(page)
    return page


async def publish(db: AsyncSession, page_id: uuid.UUID, user_id: uuid.UUID | None = None, *,
                  commit: bool = True) -> SitePage:
    """Copy the draft to the published tree and write an immutable revision.

    Edge-cache purge (Cloudflare, ADR-015 D6) lands with the site service that serves the
    public pages; it is not part of this storage step.

    commit=False flushes instead of committing, so a caller (the Simple Studio's site-wide
    publish) can run several pages in its own transaction and roll all of them back together.
    """
    page = await get_page(db, page_id, locked=True)
    if page.draft_tree is None:
        raise HTTPException(409, "لا توجد مسودة للنشر")
    if page.kind != "page" or is_schema2(page.draft_tree):
        languages = await site_languages(db) or tuple(page.titles or {})
        await check_document(db, page.draft_tree, kind=page.kind, template=page.template, page_id=page.id,
                             languages=languages, publish=True, live=page.published_tree)
        return await _write_publish(db, page, user_id, commit=commit)
    await check_bound_tree(db, page.draft_tree)
    ours = stand_ins.added(page.draft_tree, page.published_tree, tuple(page.titles or {}) or None)
    if ours:
        raise HTTPException(422, stand_ins.refusal(ours[0][0]))
    # Bound (dynamic) trees: the visitor runtime resolves them per request under
    # an activation with allow_connected_data=True, which no current flow can
    # create (set_public_access pins False, and enabling it is a separate,
    # explicitly approved operation). A bound page therefore publishes freely
    # for authenticated preview, EXCEPT when an enabled activation already
    # covers it: the synthetic request-time boundary refuses bound trees, so
    # publishing would silently break a live public URL. Refuse that one case
    # with a readable error BEFORE any mutation, keeping the previous snapshot.
    _slug = await _site_slug(db)
    _host = _public_host_for(_slug)
    if _host and _has_bound_node(page.draft_tree):
        row = (await db.execute(text(
            "SELECT allow_connected_data, approved_sources FROM site_activation"
            " WHERE host = :h AND slug = :s AND page_path = :p AND enabled IS TRUE"
        ), {"h": _host, "s": _slug, "p": page.slug})).first()
        if row is not None and not row.allow_connected_data:
            raise HTTPException(409, "This page is public in synthetic scope, which cannot serve connected data. "
                                "Approve connected data for this page - that replaces the synthetic activation - "
                                "then publish again; the previously published page is unchanged.")
        if row is not None and row.allow_connected_data:
            # Managed connected activation: republishing is fine while the new
            # tree stays inside the owner-approved source set. Widening what
            # anonymous visitors can read needs a fresh explicit approval, so
            # the publish is refused BEFORE any mutation.
            approved = set(row.approved_sources or [])
            widened = sorted(set(bound_sources(page.draft_tree)) - approved)
            if widened:
                raise HTTPException(409, "The edited page reads data sources beyond the approved public set ("
                                + ", ".join(widened) + "). Approve connected data for this page to widen it, "
                                "then publish again; the previously published page is unchanged.")
    # Synthetic-scope preflight: what publish would make publicly servable must pass
    # the visitor contract on this deployment's host. Refuses with a readable error
    # BEFORE any mutation, so a failed publish keeps the previous published snapshot.
    # Bound nodes are covered by the activation-aware check above, not here.
    if _host:
        problems = synthetic_scope_violations(page.draft_tree, _host, include_bound=False)
        if problems:
            raise HTTPException(422, "This page cannot be published for the public test host: it references "
                                + ", ".join(problems) + f". Public pages in synthetic scope only allow addresses on {_host} "
                                "or relative links, plus WhatsApp, Google Maps, Facebook and Instagram links over https, tel:/mailto: links "
                                "and YouTube or Google Maps embeds; images must be the site's own. "
                                "Replace or remove them and publish again; the previously published page is unchanged.")
    return await _write_publish(db, page, user_id, commit=commit)


async def _write_publish(db: AsyncSession, page: SitePage, user_id: uuid.UUID | None, *, commit: bool) -> SitePage:
    number = await db.scalar(
        select(func.coalesce(func.max(SitePageRevision.number), 0) + 1).where(SitePageRevision.page_id == page.id)
    )
    db.add(SitePageRevision(page_id=page.id, number=number, tree=page.draft_tree, titles=page.titles,
                            created_by=user_id))
    page.published_tree = page.draft_tree
    page.published_titles = dict(page.titles or {})
    page.status = "published"
    if not commit:
        await db.flush()
        await _refresh_activation_theme(db, page, commit=False)
        return page
    await db.commit()
    # If this page is publicly activated, its activation theme is a snapshot of
    # the workspace settings; refresh it on publish so the ordinary
    # Save -> Publish flow updates content and chrome together. Enabled state,
    # the host/slug pinning and allow_connected_data=false are never touched.
    await _refresh_activation_theme(db, page)
    # func.now() onupdate leaves updated_at expired; refresh it inside the session,
    # an expired-attribute read after commit is implicit IO and breaks under async.
    await db.refresh(page)
    return page


def _document_ref(page: SitePage) -> dict:
    return {"id": str(page.id), "kind": page.kind, "template": page.template, "slug": page.slug}


async def _site_changes(db: AsyncSession, *, locked: bool = False) -> tuple[list[SitePage], list[SitePage], list[dict]]:
    """(every document of the site, those «انشر» would publish, what is missing in them), each problem with its document,
    in the languages of the site document as it will be published. A page the owner hid and hasn't finished stays a draft:
    it stops nothing, and what it misses can wait."""
    from app.platform.site import page_access

    query = select(SitePage).where(SitePage.status != "archived").order_by(SitePage.created_at, SitePage.id)
    if locked:
        query = query.with_for_update().execution_options(populate_existing=True)
    rows = list((await db.execute(query)).scalars().all())
    changed = [p for p in rows if (p.kind != "page" or is_schema2(p.draft_tree)) and p.draft_tree is not None
               and (p.draft_tree != p.published_tree or (p.titles or {}) != (p.published_titles or {}))]
    site = next((p for p in rows if p.kind == SITE_KIND), None)
    languages = languages_of(site.draft_tree) if site is not None else None
    types = await _section_types(db) if changed else {}
    hidden = {path for path, on in (await page_access.shown(db)).items() if not on} if changed else set()
    found: list[dict] = []
    for page in list(changed):
        _, problems = await document_check(db, page.draft_tree, kind=page.kind, template=page.template,
                                           page_id=page.id, publish=True, types=types, live=page.published_tree,
                                           languages=languages or tuple(page.titles or {}))
        waits = page.kind == "page" and page.slug in hidden and any(p.level != "can_wait" for p in problems)
        if waits:
            changed.remove(page)
        found += [{"document": _document_ref(page), "path": p.path, "message": p.message, "level": "can_wait" if waits else p.level}
                  for p in problems]
    return rows, changed, found


async def publish_check(db: AsyncSession, user=None) -> dict:
    """What «انشر» would do now, with nothing written: the documents it would publish, the pages visitors could open for
    the first time, what stops it and what can wait, whether search engines may show the site, and records its sections could
    show that the owner hasn't put there."""
    from app.platform.site import page_access, records

    rows, changed, found = await _site_changes(db)
    site = next((p.draft_tree for p in rows if p.kind == SITE_KIND), None)
    return {"documents": [_document_ref(p) for p in changed],
            "first_shown": [{**_document_ref(p), "empty": not ((p.draft_tree if p in changed else p.published_tree) or {}).get("sections")}
                            for p in await page_access.first_shown(db, rows, changed)] if changed else [],
            "problems": sorted(found, key=lambda p: p["level"] == "can_wait")[:100],
            "search_engines": bool(isinstance(site, dict) and site.get("search_engines")),
            "left_out": await records.left_out(db, rows, user)}


async def publish_site(db: AsyncSession, user_id: uuid.UUID | None = None, user_name: str | None = None,
                       expected: set[uuid.UUID] | None = None) -> dict:
    """«انشر» for a schema-2 site (ADR-021 D7): every changed page, template, group and the site
    document in one transaction, one revision each and one audit row.

    Every changed document is checked first, in the languages of the site document as it will be
    published; one refusal publishes nothing and lists every problem with its document. What can
    wait (missing alt text, a name not yet translated) is published and listed. Schema-1
    pages are not touched: they keep their own publish. Pages that are drafts only are published
    too, and visitors may open every published page the owner didn't hide (page_access.py).
    `expected`: the pages the owner was told visitors open for the first time; any other one refuses the publish."""
    from app.platform.audit import service as audit
    from app.platform.site import page_access

    rows, changed, found = await _site_changes(db, locked=True)
    if not changed:
        await db.rollback()
        return {"result": "nothing_to_publish", "documents": []}
    blocking = [p for p in found if p["level"] != "can_wait"]
    if blocking:
        await db.rollback()
        raise HTTPException(422, {"message": "في حاجات ناقصة، ومفيش حاجة اتنشرت", "problems": blocking[:100]})
    if expected is not None and {p.id for p in await page_access.first_shown(db, rows, changed)} - expected:
        await db.rollback()
        raise HTTPException(409, "في صفحة هتظهر للناس لأول مرة وما كانتش في القايمة. راجع القايمة وانشر تاني.")
    done = []
    for page in changed:
        await _write_publish(db, page, user_id, commit=False)
        number = await db.scalar(select(func.max(SitePageRevision.number)).where(SitePageRevision.page_id == page.id))
        done.append({**_document_ref(page), "revision": number})
    await page_access.make_public(db, user_id)
    await audit.log(db, "site_publish", "publish", user_id, user_name, changes={"documents": done})
    await db.commit()
    return {"result": "published", "documents": done, "can_wait": found[:100]}


async def list_revisions(db: AsyncSession, page_id: uuid.UUID) -> list[SitePageRevision]:
    await get_page(db, page_id)
    res = await db.execute(
        select(SitePageRevision).where(SitePageRevision.page_id == page_id).order_by(SitePageRevision.number.desc())
    )
    return list(res.scalars())


async def rollback(db: AsyncSession, page_id: uuid.UUID, revision_id: uuid.UUID) -> SitePage:
    """Copy a revision into the draft. The published tree changes only on the next publish
    (page-engine.md: "rollback copies a revision into the draft")."""
    page = await get_page(db, page_id, locked=True)
    revision = await db.get(SitePageRevision, revision_id)
    if revision is None or revision.page_id != page.id:
        raise HTTPException(404, "المراجعة غير موجودة")
    page.draft_tree = await check_page_tree(db, page, restored(revision.tree))
    page.titles = dict(revision.titles or page.titles)
    await db.commit()
    # func.now() onupdate leaves updated_at expired; refresh it inside the session,
    # an expired-attribute read after commit is implicit IO and breaks under async.
    await db.refresh(page)
    return page


async def _snapshot_draft(db: AsyncSession, page: SitePage, user_id: uuid.UUID | None = None) -> None:
    """Record the page's current draft, then prune the oldest rows past the cap.

    Written BEFORE the draft is overwritten, so every row is a state the page
    actually had. A draft identical to the newest snapshot is skipped: autosave
    fires on every save, and a history of identical rows is noise, not history.
    `user_id` is given when someone replaces the draft on purpose; what an autosave replaces has none.
    """
    tree = page.draft_tree
    if tree is None:
        return
    newest = (await db.execute(
        select(SitePageDraftSnapshot).where(SitePageDraftSnapshot.page_id == page.id)
        .order_by(SitePageDraftSnapshot.created_at.desc()).limit(1)
    )).scalar_one_or_none()
    if newest is not None and newest.tree == tree and (newest.titles or {}) == (page.titles or {}):
        return
    db.add(SitePageDraftSnapshot(page_id=page.id, tree=tree, titles=dict(page.titles or {}),
                                 created_by=user_id))
    await db.flush()
    if is_schema2(tree):
        await db.execute(text(
            "DELETE FROM site_page_draft_snapshots WHERE tenant_id = :t AND page_id = :p AND id IN ("
            "SELECT id FROM (SELECT id, created_at, created_by, row_number() OVER ("
            "PARTITION BY created_by IS NULL, floor(extract(epoch FROM created_at) / 600) ORDER BY created_at DESC) AS place"
            " FROM site_page_draft_snapshots WHERE tenant_id = :t AND page_id = :p) kept"
            " WHERE created_by IS NULL AND place > 1 AND created_at < :whole)"
        ), {"t": page.tenant_id, "p": page.id, "whole": datetime.now(UTC) - EDITOR_DRAFTS_WHOLE})
        return
    stale = (await db.execute(
        select(SitePageDraftSnapshot).where(SitePageDraftSnapshot.page_id == page.id)
        .order_by(SitePageDraftSnapshot.created_at.desc())
        .offset(MAX_DRAFT_SNAPSHOTS)
    )).scalars().all()
    for row in stale:
        await db.delete(row)


async def list_draft_snapshots(db: AsyncSession, page_id: uuid.UUID) -> list[SitePageDraftSnapshot]:
    """The page's recoverable draft states, newest first."""
    page = await get_page(db, page_id)
    rows = (await db.execute(
        select(SitePageDraftSnapshot).where(SitePageDraftSnapshot.page_id == page.id)
        .order_by(SitePageDraftSnapshot.created_at.desc()).limit(MAX_DRAFT_SNAPSHOTS)
    )).scalars().all()
    return list(rows)


async def restore_draft_snapshot(db: AsyncSession, page_id: uuid.UUID, snapshot_id: uuid.UUID,
                                 user_id: uuid.UUID | None = None) -> SitePage:
    """Put one recorded draft state back. The state being replaced is snapshotted
    first, so a restore is itself undoable."""
    page = await get_page(db, page_id, locked=True)
    if page.status == "archived":
        raise HTTPException(409, "الصفحة مؤرشفة؛ أعد فتحها قبل التعديل")
    snapshot = await db.scalar(
        select(SitePageDraftSnapshot).where(SitePageDraftSnapshot.id == snapshot_id,
                                            SitePageDraftSnapshot.page_id == page.id))
    if snapshot is None:
        raise HTTPException(404, "النسخة المطلوبة مش موجودة للصفحة دي")
    await _snapshot_draft(db, page, user_id)
    page.draft_tree = restored(snapshot.tree)
    page.titles = dict(snapshot.titles or {})
    await db.commit()
    await db.refresh(page)
    return page


async def discard_draft(db: AsyncSession, page_id: uuid.UUID, user_id: uuid.UUID | None = None) -> SitePage:
    """Throw the draft away and put the published tree back in its place.

    The discarded draft is snapshotted first, so this is recoverable too. A page
    that was never published has nothing to go back to; it says so plainly
    instead of pretending to discard.
    """
    page = await get_page(db, page_id, locked=True)
    if page.published_tree is None:
        raise HTTPException(409, "الصفحة دي ما اتنشرتش قبل كده، فمفيش نسخة منشورة ترجعلها. المسودة الحالية هي كل اللي موجود.")
    await _snapshot_draft(db, page, user_id)
    page.draft_tree = page.published_tree
    page.titles = dict(page.published_titles or page.titles or {})
    await db.commit()
    await db.refresh(page)
    return page


async def set_home_page(db: AsyncSession, page_id: uuid.UUID, *, commit: bool = True) -> SitePage:
    """Mark this page as the workspace's home. The previous home is unmarked in the
    same transaction and keeps its own address; a page that was never published
    cannot be the home, because the root would have nothing to serve."""
    page = await get_page(db, page_id, locked=True)
    if page.kind != "page":
        raise HTTPException(409, "القالب أو الجزء المشترك مش ممكن يكون الصفحة الرئيسية")
    if page.published_tree is None:
        raise HTTPException(409, "الصفحة دي ما اتنشرتش قبل كده، فمش ممكن تكون الصفحة الرئيسية. انشرها الأول.")
    for previous in (await db.execute(select(SitePage).where(SitePage.is_home.is_(True)))).scalars().all():
        previous.is_home = False
    # The partial unique index allows one home per workspace, so the unmark has to
    # reach the database before the new home is written.
    await db.flush()
    page.is_home = True
    if not commit:
        await db.flush()
        return page
    await db.commit()
    await db.refresh(page)
    return page


async def clear_home_page(db: AsyncSession, page_id: uuid.UUID) -> SitePage:
    """Stop treating this page as the home; the workspace is left without one."""
    page = await get_page(db, page_id, locked=True)
    page.is_home = False
    await db.commit()
    await db.refresh(page)
    return page


async def home_page_path(db: AsyncSession) -> str | None:
    """The home page's own page path, or None when the workspace has not marked one."""
    return await db.scalar(select(SitePage.slug).where(SitePage.is_home.is_(True),
                                                      SitePage.status == "published",
                                                      SitePage.published_tree.is_not(None)))


async def archive(db: AsyncSession, page_id: uuid.UUID) -> SitePage:
    """Archive instead of delete (docs/MODULE_STANDARD.md); the public site stops serving
    the page, the draft and the revisions stay."""
    page = await get_page(db, page_id, locked=True)
    if page.kind == SITE_KIND:
        raise HTTPException(409, "إعدادات الموقع مش ممكن تتأرشف")
    page.status = "archived"
    await db.commit()
    # func.now() onupdate leaves updated_at expired; refresh it inside the session,
    # an expired-attribute read after commit is implicit IO and breaks under async.
    await db.refresh(page)
    return page


async def reopen(db: AsyncSession, page_id: uuid.UUID) -> SitePage:
    page = await get_page(db, page_id, locked=True)
    if page.status != "archived":
        raise HTTPException(409, "الصفحة ليست مؤرشفة")
    page.status = "published" if page.published_tree is not None else "draft"
    await db.commit()
    # func.now() onupdate leaves updated_at expired; refresh it inside the session,
    # an expired-attribute read after commit is implicit IO and breaks under async.
    await db.refresh(page)
    return page


async def rename_page(db: AsyncSession, page_id: uuid.UUID, *, titles: dict) -> SitePage:
    """Rename a page: its titles per language, and nothing else.

    The address and both trees stay exactly as they are, so renaming never moves a
    page, never rewrites a revision and never touches a public URL. A published page
    keeps the title (and languages) it was published with until the next publish:
    page-engine.md's rule that nothing reaches the public site before publish holds
    here too. Archived pages are read-only until reopened."""
    page = await get_page(db, page_id, locked=True)
    if page.status == "archived":
        raise HTTPException(409, "الصفحة مؤرشفة؛ أعد فتحها قبل التعديل")
    page.titles = check_titles(titles)
    await db.commit()
    # func.now() onupdate leaves updated_at expired; refresh it inside the session,
    # an expired-attribute read after commit is implicit IO and breaks under async.
    await db.refresh(page)
    return page


HEX = re.compile(r"#[0-9a-fA-F]{6}")
COLOR_TOKENS = {"background", "foreground", "card", "primary", "primary-foreground", "dark", "dark-foreground", "dark-raised"}
HEADER_ICON_NAMES = ("whatsapp", "cart", "heart", "user", "phone", "globe", "search")
SOCIAL_ICON_NAMES = ("whatsapp", "facebook", "instagram", "x", "youtube", "linkedin")
FONT_FAMILIES = ("sans-serif", "serif", "monospace", "plex-arabic", "exo")
DISPLAY_FAMILIES = ("cairo", "plex-arabic", "exo")
MAX_SETTINGS_BYTES = 20_000


def _check_labels(raw, limit: int = 40) -> dict:
    """Per-language chrome labels: {ar?, en?}. A plain `label` string stays valid and is the
    fallback for every language, so saved themes keep rendering exactly as before."""
    if raw is None:
        return {}
    if not isinstance(raw, dict) or any(k not in ("ar", "en") for k in raw):
        raise HTTPException(422, "روابط الموقع غير صالحة")
    out = {}
    for lang, text in raw.items():
        if text is None or text == "":
            continue
        if not isinstance(text, str) or not text.strip() or len(text.strip()) > limit:
            raise HTTPException(422, "روابط الموقع غير صالحة")
        out[lang] = text.strip()
    return out


def _check_link(entry) -> dict:
    """One chrome link: a label in at least one language and a safe href. The Studio writes the
    label of the language being edited into `labels`, so a row typed there has an empty plain
    `label`; a saved theme that only has the plain `label` stays valid as it is."""
    if not isinstance(entry, dict):
        raise HTTPException(422, "روابط الموقع غير صالحة")
    label, href = entry.get("label", ""), entry.get("href")
    if label is None:
        label = ""
    if (not isinstance(label, str) or len(label) > 40
            or not isinstance(href, str) or not href.startswith(("#", "/", "https://")) or len(href) > 200):
        raise HTTPException(422, "روابط الموقع غير صالحة")
    labels = _check_labels(entry.get("labels"))
    if not label.strip() and not labels:
        raise HTTPException(422, "روابط الموقع غير صالحة")
    item = {"label": label.strip(), "href": href}
    if labels:
        item["labels"] = labels
    return item


def _check_links(entries, limit: int) -> list:
    if entries is None:
        return []
    if not isinstance(entries, list) or len(entries) > limit:
        raise HTTPException(422, "روابط الموقع غير صالحة")
    return [_check_link(entry) for entry in entries]


# The phone tab bar's icons (render._TAB_ICONS draws the same names).
STOREFRONT_TAB_ICONS = ("home", "grid", "wrench", "track", "cart", "user", "whatsapp", "phone", "search")
MSG_STOREFRONT = "إعدادات شكل المتجر غير صالحة"


def _check_storefront(value) -> dict:
    """The storefront opt-in (ADR-020 D1): {"version": 1, "tabs"?: ≤5, "trust"?: ≤4}."""
    from app.framework.manifest import PAGE_ICONS
    if not isinstance(value, dict) or value.get("version") != 1 or set(value) - {"version", "tabs", "trust"}:
        raise HTTPException(422, MSG_STOREFRONT)
    out: dict = {"version": 1}
    tabs = value.get("tabs")
    if tabs is not None:
        if not isinstance(tabs, list) or len(tabs) > 5:
            raise HTTPException(422, MSG_STOREFRONT)
        checked = []
        for tab in tabs:
            if not isinstance(tab, dict) or tab.get("icon") not in STOREFRONT_TAB_ICONS or set(tab) - {"icon", "label", "labels", "href"}:
                raise HTTPException(422, MSG_STOREFRONT)
            link = _check_links([{k: tab[k] for k in ("label", "labels", "href") if k in tab}], 1)
            if not link:
                raise HTTPException(422, MSG_STOREFRONT)
            checked.append({"icon": tab["icon"], **link[0]})
        if checked:
            out["tabs"] = checked
    trust = value.get("trust")
    if trust is not None:
        if not isinstance(trust, list) or len(trust) > 4:
            raise HTTPException(422, MSG_STOREFRONT)
        checked = []
        for row in trust:
            if (not isinstance(row, dict) or row.get("icon") not in PAGE_ICONS
                    or set(row) - {"icon", "title", "title_labels", "text", "text_labels"}):
                raise HTTPException(422, MSG_STOREFRONT)
            title, text = row.get("title", ""), row.get("text", "")
            try:
                title_labels = _check_labels(row.get("title_labels"), 40)
                text_labels = _check_labels(row.get("text_labels"), 80)
            except HTTPException:
                raise HTTPException(422, MSG_STOREFRONT) from None
            if (not isinstance(title, str) or len(title) > 40 or title != title.strip()
                    or not isinstance(text, str) or len(text) > 80 or text != text.strip()
                    or (not title and not title_labels)):
                raise HTTPException(422, MSG_STOREFRONT)
            item = {"icon": row["icon"], "title": title, "text": text}
            if title_labels:
                item["title_labels"] = title_labels
            if text_labels:
                item["text_labels"] = text_labels
            checked.append(item)
        if checked:
            out["trust"] = checked
    return out


def check_settings(value) -> dict:
    """Validate and normalize the theme document: known keys only, same constraints the
    renderer enforces, so a stored value can never carry markup or CSS expressions."""
    if not isinstance(value, dict):
        raise HTTPException(422, "إعدادات الموقع غير صالحة")
    if len(json.dumps(value, ensure_ascii=False).encode()) > MAX_SETTINGS_BYTES:
        raise HTTPException(422, "إعدادات الموقع أكبر من الحد المسموح")
    out: dict = {}
    colors = value.get("colors")
    if colors is not None:
        if not isinstance(colors, dict) or not isinstance(colors.get("light"), dict):
            raise HTTPException(422, "ألوان الموقع غير صالحة")
        light = {k: v for k, v in colors["light"].items()
                 if k in COLOR_TOKENS and isinstance(v, str) and HEX.fullmatch(v)}
        out["colors"] = {"light": light}
    typography = value.get("typography")
    if typography is not None:
        if not isinstance(typography, dict) or typography.get("family") not in FONT_FAMILIES:
            raise HTTPException(422, "خط الموقع غير صالح")
        out["typography"] = {"family": typography["family"]}
        display = typography.get("display")
        if display is not None:
            if display not in DISPLAY_FAMILIES:
                raise HTTPException(422, "خط العناوين غير صالح")
            out["typography"]["display"] = display
    shape = value.get("shape")
    if shape is not None:
        radius = shape.get("radius") if isinstance(shape, dict) else None
        if not isinstance(radius, int) or isinstance(radius, bool) or not 0 <= radius <= 64:
            raise HTTPException(422, "حواف الموقع غير صالحة")
        out["shape"] = {"radius": radius}
    header = value.get("header")
    if header is not None:
        if not isinstance(header, dict):
            raise HTTPException(422, "ترويسة الموقع غير صالحة")
        brand = header.get("brand")
        if brand is not None and (not isinstance(brand, str) or len(brand.strip()) > 80):
            raise HTTPException(422, "اسم المتجر غير صالح")
        logo = header.get("logo")
        if logo is not None and logo != "":
            if (not isinstance(logo, str) or logo != logo.strip() or len(logo) > 300
                    or not logo.startswith(("/", "https://")) or not page_url(logo, "url")):
                raise HTTPException(422, "شعار الموقع غير صالح")
        logo_alt = header.get("logo_alt")
        if logo_alt is not None:
            if (not isinstance(logo_alt, str) or logo_alt != logo_alt.strip()
                    or len(logo_alt) > 120 or any(ord(c) < 32 for c in logo_alt)):
                raise HTTPException(422, "نص بديل الشعار غير صالح")
        show_brand = header.get("show_brand_with_logo")
        if show_brand is not None and not isinstance(show_brand, bool):
            raise HTTPException(422, "اختيار عرض الاسم مع الشعار غير صالح")
        out["header"] = {"brand": (brand or "").strip(),
                         "links": _check_links(header.get("links"), 8),
                         "actions": _check_links(header.get("actions"), 4)}
        # The brand per language ({ar?, en?}); the plain brand stays the name every other
        # language shows, so a saved theme with one brand renders exactly as before.
        try:
            brand_labels = _check_labels(header.get("brand_labels"), 80)
        except HTTPException:
            raise HTTPException(422, "اسم المتجر غير صالح") from None
        if brand_labels:
            out["header"]["brand_labels"] = brand_labels
        if logo:
            out["header"]["logo"] = logo
        if show_brand:
            out["header"]["show_brand_with_logo"] = True
        if logo_alt:
            # The logo's alt text lives in site settings, never per page, and falls back
            # to the site name in the renderer when it is not set.
            out["header"]["logo_alt"] = logo_alt
        if "layout" in header:
            if header["layout"] not in ("inline", "centered", "band"):
                raise HTTPException(422, "Invalid header layout")
            out["header"]["layout"] = header["layout"]
        if "surface" in header:
            if header["surface"] not in ("default", "dark"):
                raise HTTPException(422, "Invalid header surface")
            out["header"]["surface"] = header["surface"]
        if "sticky" in header:
            if not isinstance(header["sticky"], bool):
                raise HTTPException(422, "تثبيت الترويسة غير صالح")
            out["header"]["sticky"] = header["sticky"]
        if "search_enabled" in header:
            if not isinstance(header["search_enabled"], bool):
                raise HTTPException(422, "بحث الترويسة غير صالح")
            out["header"]["search_enabled"] = header["search_enabled"]
        search_target = header.get("search_target")
        if search_target is not None and search_target != "":
            if (not isinstance(search_target, str) or len(search_target) > 200
                    or not search_target.startswith("/") or not page_url(search_target, "href")):
                raise HTTPException(422, "وجهة بحث الترويسة غير صالحة")
            out["header"]["search_target"] = search_target
        search_placeholder = header.get("search_placeholder")
        if search_placeholder is not None:
            if not isinstance(search_placeholder, str) or len(search_placeholder.strip()) > 80:
                raise HTTPException(422, "نص بحث الترويسة غير صالح")
            out["header"]["search_placeholder"] = search_placeholder.strip()
        search_labels = _check_labels(header.get("search_placeholder_labels"), 80)
        if search_labels:
            out["header"]["search_placeholder_labels"] = search_labels
        for field, allowed in (("search_style", ("filled", "outline")),
                               ("bar_style", ("pills", "plain")),
                               ("density", ("comfortable", "compact")),
                               ("row_align", ("start", "center", "end", "between", "around", "evenly")),
                               ("row_gap", ("tight", "wide"))):
            chosen = header.get(field)
            if chosen is not None:
                if chosen not in allowed:
                    raise HTTPException(422, "شكل الترويسة غير صالح")
                out["header"][field] = chosen
        gap_px = header.get("gap_px")
        if gap_px is not None:
            if type(gap_px) is not int or not 0 <= gap_px <= 64:
                raise HTTPException(422, "شكل الترويسة غير صالح")
            out["header"]["gap_px"] = gap_px
        for dev in ("tablet", "mobile"):
            sub = header.get(dev)
            if sub is None:
                continue
            if not isinstance(sub, dict) or any(k not in ("density", "hide_search", "hide_bar") for k in sub):
                raise HTTPException(422, "شكل الترويسة غير صالح")
            cleaned = {}
            d = sub.get("density")
            if d is not None:
                if d not in ("comfortable", "compact"):
                    raise HTTPException(422, "شكل الترويسة غير صالح")
                cleaned["density"] = d
            for key in ("hide_search", "hide_bar"):
                v = sub.get(key)
                if v is not None:
                    if type(v) is not bool:
                        raise HTTPException(422, "شكل الترويسة غير صالح")
                    if v:
                        cleaned[key] = True
            if cleaned:
                out["header"][dev] = cleaned
        order = header.get("element_order")
        if order is not None:
            if (not isinstance(order, list) or len(order) > 3
                    or any(t not in ("brand", "search", "icons") for t in order)
                    or len(set(order)) != len(order)):
                raise HTTPException(422, "ترتيب الترويسة غير صالح")
            if order:
                out["header"]["element_order"] = list(order)
        icons = header.get("icons")
        if icons is not None:
            if not isinstance(icons, list) or len(icons) > 6:
                raise HTTPException(422, "أيقونات الترويسة غير صالحة")
            checked_icons = []
            for entry in icons:
                if not isinstance(entry, dict) or entry.get("icon") not in HEADER_ICON_NAMES:
                    raise HTTPException(422, "أيقونات الترويسة غير صالحة")
                badge = entry.get("badge")
                if badge is not None and not isinstance(badge, bool):
                    raise HTTPException(422, "أيقونات الترويسة غير صالحة")
                # The per-language labels and the badge flag are kept: dropping them made the
                # saved value differ from what the Studio sent, so the save read as failed.
                link = _check_link({k: entry[k] for k in ("label", "labels", "href") if k in entry})
                checked = {"icon": entry["icon"], **link}
                if badge is not None:
                    checked["badge"] = badge
                checked_icons.append(checked)
            out["header"]["icons"] = checked_icons
        if "bar_links" in header:
            out["header"]["bar_links"] = _check_links(header.get("bar_links"), 12)
        cta_label = header.get("bar_cta_label")
        if cta_label is not None:
            if not isinstance(cta_label, str) or len(cta_label.strip()) > 40:
                raise HTTPException(422, "زر شريط الترويسة غير صالح")
            if cta_label.strip():
                out["header"]["bar_cta_label"] = cta_label.strip()
        cta_labels = _check_labels(header.get("bar_cta_labels"))
        if cta_labels:
            out["header"]["bar_cta_labels"] = cta_labels
        cta_href = header.get("bar_cta_href")
        if cta_href is not None and cta_href != "":
            if not isinstance(cta_href, str) or not page_url(cta_href, "href"):
                raise HTTPException(422, "رابط زر شريط الترويسة غير صالح")
            out["header"]["bar_cta_href"] = cta_href
    footer = value.get("footer")
    if footer is not None:
        if not isinstance(footer, dict):
            raise HTTPException(422, "تذييل الموقع غير صالح")
        lines = footer.get("lines") or []
        if not isinstance(lines, list) or len(lines) > 4:
            raise HTTPException(422, "تذييل الموقع غير صالح")
        checked_lines = []
        for x in lines:
            if isinstance(x, str):
                if not x.strip() or len(x) > 120:
                    raise HTTPException(422, "تذييل الموقع غير صالح")
                checked_lines.append(x.strip())
            else:
                pair = _check_labels(x, 120)
                if not pair:
                    raise HTTPException(422, "تذييل الموقع غير صالح")
                checked_lines.append(pair)
        out["footer"] = {"lines": checked_lines, "links": _check_links(footer.get("links"), 8)}
        groups = footer.get("groups")
        if groups is not None:
            if not isinstance(groups, list) or len(groups) > 4:
                raise HTTPException(422, "تذييل الموقع غير صالح")
            checked_groups = []
            for group in groups:
                if not isinstance(group, dict):
                    raise HTTPException(422, "تذييل الموقع غير صالح")
                title = group.get("title", "")
                title_labels = _check_labels(group.get("title_labels"))
                if (not isinstance(title, str) or (not title.strip() and not title_labels)
                        or len(title) > 40 or title != title.strip()):
                    raise HTTPException(422, "تذييل الموقع غير صالح")
                item = {"title": title, "links": _check_links(group.get("links"), 6)}
                if title_labels:
                    item["title_labels"] = title_labels
                checked_groups.append(item)
            if checked_groups:
                out["footer"]["groups"] = checked_groups
        socials = footer.get("socials")
        if socials is not None:
            if not isinstance(socials, list) or len(socials) > 6:
                raise HTTPException(422, "أيقونات التواصل غير صالحة")
            checked_socials = []
            for entry in socials:
                if not isinstance(entry, dict) or entry.get("icon") not in SOCIAL_ICON_NAMES:
                    raise HTTPException(422, "أيقونات التواصل غير صالحة")
                pair = _check_links([{"label": entry.get("label"), "href": entry.get("href")}], 1)
                if not pair:
                    raise HTTPException(422, "أيقونات التواصل غير صالحة")
                checked_socials.append({"icon": entry["icon"], "label": pair[0]["label"], "href": pair[0]["href"]})
            if checked_socials:
                out["footer"]["socials"] = checked_socials
        if "layout" in footer:
            if footer["layout"] not in ("split", "stacked"):
                raise HTTPException(422, "Invalid footer layout")
            out["footer"]["layout"] = footer["layout"]
        if "surface" in footer:
            if footer["surface"] not in ("default", "dark"):
                raise HTTPException(422, "Invalid footer surface")
            out["footer"]["surface"] = footer["surface"]
    storefront = value.get("storefront")
    if storefront is not None:
        out["storefront"] = _check_storefront(storefront)
    follow = value.get("follow_workspace")
    if follow is not None:
        if not isinstance(follow, bool):
            raise HTTPException(422, "إعدادات الموقع غير صالحة")
        out["follow_workspace"] = follow
    seo = value.get("seo")
    if seo is not None:
        if not isinstance(seo, dict) or set(seo) - {"index"} or not isinstance(seo.get("index", False), bool):
            raise HTTPException(422, "إعدادات الموقع غير صالحة")
        # «يظهر في جوجل» is off unless stored on: off is the key's absence, never {"index": false}.
        if seo.get("index") is True:
            out["seo"] = {"index": True}
    unknown = set(value) - {"colors", "typography", "shape", "header", "footer", "follow_workspace", "storefront",
                            "seo"}
    if unknown:
        raise HTTPException(422, "إعدادات الموقع تحتوي مفاتيح غير معروفة")
    return out


# --- Public activation (visitor runtime, synthetic scope) ----------------------

# The anonymous visitor route serves /site/{slug}/{page_path} only when an
# enabled site_activation row exists for the exact (host, slug, page_path)
# triple (website_api/routers/public_pages.py). This is the scoped UI-driven
# form of that step: rows are pinned to the deployment's own configured host
# (PUBLIC_SITE_HOST from trusted server config, never a client header), the
# fixed synthetic test-site slug, and allow_connected_data=False. Connected
# business data exposure stays a manual, separately reviewed operation; this
# flow can never create it.
PUBLIC_SITE_SLUG = "studio"


_SLUG_SLOT = "{slug}"


def _public_host_pattern() -> tuple[str, str] | None:
    """(before, after) around the workspace slug in PUBLIC_SITE_HOST, or None
    when the setting names one literal host. The shape is configuration:
    "{slug}-c.example.com", "site-{slug}.example.com" and "{slug}.example.com"
    all work; ".example.com" and "*.example.com" are shorthand for the last."""
    from app.core.config import settings
    value = (settings.PUBLIC_SITE_HOST or "").strip().lower()
    if not value:
        return None
    if _SLUG_SLOT not in value:
        if value.startswith("*."):
            value = value[1:]
        if not value.startswith("."):
            return None
        value = _SLUG_SLOT + value
    before, _, after = value.partition(_SLUG_SLOT)
    if _SLUG_SLOT in after or not _HOST_RE.fullmatch((before + "a" + after).replace("..", ".")):
        return None
    return before, after


async def _tenant_site_slug(db: AsyncSession) -> str | None:
    """This workspace's public slug from the tenant row, or None when unset."""
    tid = current_tenant_id.get()
    if tid is None:
        return None
    value = (await db.execute(
        text("SELECT slug FROM tenants WHERE id = :tid"), {"tid": tid}
    )).scalar()
    value = (value or "").strip().lower()
    return value or None


async def _site_slug(db: AsyncSession) -> str:
    """Activation slug for this workspace on this deployment's public host.

    Literal PUBLIC_SITE_HOST: the fixed synthetic slug, exactly as before.
    Suffix PUBLIC_SITE_HOST: the tenant's own slug, which is also the subdomain
    label the visitor route accepts.
    """
    if _public_host_pattern() is None:
        return PUBLIC_SITE_SLUG
    slug = await _tenant_site_slug(db)
    if not slug:
        raise HTTPException(409, "This workspace has no public site slug")
    return slug


def _public_host_for(slug: str | None) -> str:
    """Configured public host for one workspace; "" when unconfigured."""
    from app.core.config import settings
    base = (settings.PUBLIC_SITE_HOST or "").strip().lower()
    pattern = _public_host_pattern()
    if pattern is None:
        return base
    if not slug:
        return ""
    before, after = pattern
    return f"{before}{slug}{after}"


async def move_site(db: AsyncSession, tenant_id: uuid.UUID, old: str | None, new: str) -> None:
    """A workspace's URL name goes from `old` to `new`: what it has published answers on the new
    address, as it was. Visitors are looked up by the address each page was published on, so without
    this the site is on neither address until it is published again. The caller has checked that `new`
    is free. On a literal host the address doesn't carry the workspace's name: nothing moves."""
    if not old or old == new or _public_host_pattern() is None:
        return
    await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
    was, now = ({"h": _public_host_for(s), "s": s} for s in (old, new))
    here = "tenant_id = :t AND host = :h AND slug = :s"
    moving = await db.scalar(text(f"SELECT 1 FROM site_activation WHERE {here} LIMIT 1"), {**was, "t": tenant_id})
    # Rows left on the new address by whoever had it before: nobody is served from them, and each page's
    # address is unique. The workspace's own are kept when it comes back to them with nothing to bring.
    await db.execute(text("DELETE FROM site_activation WHERE host = :h AND slug = :s"
                          + ("" if moving else " AND tenant_id <> :t")), now if moving else {**now, "t": tenant_id})
    await db.execute(text(f"UPDATE site_activation SET host = :nh, slug = :ns WHERE {here}"),
                     {**was, "t": tenant_id, "nh": now["h"], "ns": now["s"]})


def public_address(host: str, slug: str, path: str = "/") -> str:
    """A page of this site as its visitors see it: a clean address on a shop's own host
    (site/addresses.py), under /site/<slug> on the literal host."""
    return f"https://{host}{Addresses(slug, prefixed=_public_host_pattern() is not None).page(path)}"


async def public_product_base(db: AsyncSession) -> str | None:
    """The address this workspace's product pages answer on, up to the product's own
    segment (https://<host>/product/), for the product form's hint. None
    when this deployment has no public site host or the workspace no site slug."""
    try:
        slug = await _site_slug(db)
    except HTTPException:
        return None
    host = _public_host_for(slug)
    return public_address(host, slug, "/product/") if host else None


def _require_public_host(slug: str | None) -> str:
    host = _public_host_for(slug)
    if not host:
        raise HTTPException(409, "This deployment has no public site host configured")
    return host
_AUDIENCE_POLICY = "v1"


def _has_bound_node(node) -> bool:
    """Any node that reads business data: a binding, a card plan, a repeat plan, or one
    of the Help Desk service blocks (data_reads.py owns the rule)."""
    return has_data_reads(node)


_ABS_URL_RE = re.compile(r"^(https?://|mailto:|tel:)", re.IGNORECASE)


def _off_host_urls(node, host: str, out: list[str], limit: int = 3, key: str | None = None) -> None:
    """Collect absolute URLs the synthetic visitor contract refuses: http(s) URLs outside
    the activation host, except a link (an `href`) to one of the trusted outside places
    (outside_links.py: WhatsApp, Google Maps, Facebook, Instagram over https, and
    tel:/mailto:), and a video_embed's YouTube / Google Maps embed address. An <img> written
    into text or html markup must be on the site too; links in that markup are not checked.
    Mirrors the request-time enforcement in website_api/routers/public_pages.py so
    publish/Make-public fail with a readable error instead of a silent public 404."""
    from urllib.parse import urlsplit
    if len(out) >= limit:
        return
    if isinstance(node, str):
        out.extend(markup_images_off_site(node, host)[:max(0, limit - len(out))])
        if len(out) >= limit:
            return
        if not _ABS_URL_RE.match(node) or allowed_embed(node, key) or (
                isinstance(key, str) and (key == "href" or key.endswith("_href")) and allowed_outside(node)):
            return
        if not node.lower().startswith(("http://", "https://")):
            out.append(node.split(":", 1)[0] + ": links")
            return
        try:
            if urlsplit(node).hostname != host:
                out.append(node)
        except ValueError:
            out.append(node)
        return
    if isinstance(node, dict):
        for name, value in node.items():
            _off_host_urls(value, host, out, limit, name)
    elif isinstance(node, list):
        for value in node:
            _off_host_urls(value, host, out, limit, key)


def synthetic_scope_violations(tree, host: str, *, include_bound: bool = True) -> list[str]:
    """Readable reasons a tree cannot be publicly served in synthetic scope.

    include_bound=False is for publish(), which checks bound trees against the
    page's own activation state separately; Make-public keeps the default True.
    """
    problems: list[str] = []
    if include_bound and _has_bound_node(tree):
        problems.append("it reads business data (bound/provider nodes)")
    _off_host_urls(tree, host, problems)
    return problems


async def get_public_access(db: AsyncSession, page_id: uuid.UUID) -> dict:
    """Activation state for one page on this deployment's public host."""
    page = await get_page(db, page_id)
    slug = await _site_slug(db)
    host = _public_host_for(slug) or None
    enabled = False
    connected = False
    sources: list = []
    if host:
        row = (await db.execute(text(
            "SELECT enabled, allow_connected_data, approved_sources FROM site_activation"
            " WHERE host = :h AND slug = :s AND page_path = :p"
        ), {"h": host, "s": slug, "p": page.slug})).first()
        enabled = bool(row and row.enabled)
        connected = bool(row and row.allow_connected_data)
        if connected and isinstance(row.approved_sources, list):
            sources = [s for s in row.approved_sources if isinstance(s, str)]
    return {"enabled": enabled, "host": host,
            "url": public_address(host, slug, page.slug) if host and enabled else None,
            "connected_data": connected, "sources": sources}


class PublicAccessIn(BaseModel):
    # Deliberately the ONLY client-controlled field: the host comes from server
    # config, the slug is the fixed synthetic site slug, and connected data
    # stays pinned off; extra body fields are ignored by pydantic.
    enabled: bool


class ConnectedAccessIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    # Explicit acknowledgement of the audience wording the client showed. The
    # writer only accepts the CURRENT wording version: a stale cached client
    # (older or missing acknowledgement) is refused, never silently upgraded.
    audience_version: str


# Current public-audience wording version for connected-data activation. Bump
# when the wording changes; clients acknowledging older text are refused.
AUDIENCE_POLICY_CONNECTED = "mizan.site-audience.connected-data.v1"


def _route_references(tree) -> dict[str, set[tuple[str, str]]]:
    """Route-parameterized reads a published tree performs, by URL segment kind.

    'p': v2 route item bindings (mode "route"), the URL item segment selects
    the record. 'c': v2 category card-repeat plans (category "route"), the URL
    category segment filters the list. Defensive shape handling matches
    bound_sources: anything unrecognized yields no reference; validation of
    the binding or plan itself happens in check_bound_tree / the dry-run."""
    found: dict[str, set[tuple[str, str]]] = {"p": set(), "c": set()}

    def visit(node) -> None:
        if isinstance(node, dict):
            bindings = node.get("bindings")
            if isinstance(bindings, dict):
                content = bindings.get("content")
                if isinstance(content, dict):
                    for fields in content.values():
                        if isinstance(fields, dict):
                            for binding in fields.values():
                                if isinstance(binding, dict) and binding.get("mode") == "route":
                                    module, source = binding.get("module"), binding.get("source")
                                    if isinstance(module, str) and isinstance(source, str):
                                        found["p"].add((module, source))
            for key in ("repeat", "card"):
                payload = node.get(key)
                if isinstance(payload, dict):
                    content = payload.get("content")
                    if isinstance(content, dict):
                        for plan in content.values():
                            if isinstance(plan, dict) and plan.get("category") == "route":
                                module, source = plan.get("module"), plan.get("source")
                                if isinstance(module, str) and isinstance(source, str):
                                    found["c"].add((module, source))
                            # A product card in mode "route" reads the record the URL item
                            # segment names through the same reader as a route element
                            # binding (inventory products), so it is the same reference.
                            if (key == "card" and isinstance(plan, dict) and plan.get("mode") == "route"
                                    and plan.get("module") == "inventory"):
                                found["p"].add(("inventory", "products"))
            # The product page block reads the record the URL item segment names (ADR-020 P2-D3).
            if node.get("type") == "product_detail":
                found["p"].add(("inventory", "products"))
            if (node.get("type") == "product_listing"
                    and ((node.get("settings") or {}).get("desktop") or {}).get("scope") == "route"):
                found["c"].add(("inventory", "category_products"))
            for child in node.get("children") or []:
                visit(child)

    visit(tree)
    return found


# Public alias: the visitor router needs the same route-reference detection to
# decide whether a missing URL record warrants the generic unavailable notice.
route_references = _route_references


def bound_sources(tree) -> list[str]:
    """The sorted module.source pairs a tree reads (data_reads.py owns the rule)."""
    return data_read_sources(tree)


async def set_connected_data_access(db: AsyncSession, page_id: uuid.UUID, *, enabled: bool,
                                    user_id: uuid.UUID | None = None,
                                    audience_version: str, commit: bool = True) -> dict:
    """The separately approved operation: anonymous access WITH connected data.

    Enabling requires a published page that actually reads business data and
    pins the exact module.source set being approved. The whole published tree
    is dry-run through the same trusted registries and module consent
    machinery the visitor runtime uses: any source that is not currently
    exposable (missing/revoked consent, inactive module, unpublished record)
    refuses the activation with the source's own reason. No bypass is
    introduced: allowlisting is the trusted registry plus each module's
    enforced consent. Disabling always works on a managed row and keeps the
    approved set for audit; re-enabling is a fresh approval here, never the
    ordinary toggle.
    """
    if audience_version != AUDIENCE_POLICY_CONNECTED:
        raise HTTPException(409, "Connected-data audience wording changed. Reload before continuing.")
    page = await get_page(db, page_id, locked=True)
    if page.status != "published" or page.published_tree is None:
        raise HTTPException(409, "Publish the page before changing connected-data access")
    if enabled and page.kind != "page":
        raise HTTPException(409, "Only pages have an address; templates, groups and the site document are part of every page")
    if enabled and is_schema2(page.published_tree):
        # Data approvals for pages built from sections move to the site with the «انشر» press
        # (ADR-021 D7, PLAN M1-31); until then they read no business data in public.
        raise HTTPException(409, "Connected data for pages built from sections comes with the site-wide publish")
    slug = await _site_slug(db)
    host = _require_public_host(slug)
    if enabled:
        # What the owner can see when they click: the published tree and the draft they are
        # editing. The draft is in the set because the refusal that sends them here happens
        # when the DRAFT reads a source the published tree does not; without it the approval
        # could never cover the thing they are trying to publish, and the only way out would be
        # the disable-publish-re-enable workaround.
        # This is not a widening of what "approve" means. The recorded set is exactly the
        # sources of those two trees at this moment, and publish() re-checks that the tree it is
        # about to publish reads a subset of it - so a draft that grows a new source afterwards
        # fails that check and asks again, with the same wording.
        trees = [t for t in (page.published_tree, page.draft_tree) if isinstance(t, dict)]
        if not any(_has_bound_node(t) for t in trees):
            raise HTTPException(409, "This page reads no business data; use ordinary public access")
        sources = sorted({source for tree in trees for source in bound_sources(tree)})
        from app.framework.activation import get_active_modules
        from app.framework.storefront_runtime import SourceContext, SourceUnavailable
        from .storefront.registry import scalar_registry, collection_registry, item_resolver
        from .storefront.bindings import resolve_tree
        from .storefront.repeats import has_repeat
        from .storefront.card_runtime import has_card, resolve_cards
        ctx = SourceContext(current_tenant_id.get(), "en", frozenset(await get_active_modules(db)), audience="public")
        for tree in trees:
            if not _has_bound_node(tree):
                continue
            problems = synthetic_scope_violations(tree, host, include_bound=False)
            if problems:
                raise HTTPException(422, "This page cannot be made public: it references " + ", ".join(problems))
            await check_bound_tree(db, tree)
            try:
                if has_card(tree):
                    await resolve_cards(db, tree, ctx)
                elif has_repeat(tree):
                    from .storefront.composition import resolve_composition
                    await resolve_composition(tree, scalar_registry(db), collection_registry(db), ctx,
                                              item_resolver(db))
                else:
                    await resolve_tree(tree, scalar_registry(db), ctx,
                                       lambda t: page_problems(t, LANGUAGES), item_resolver(db))
            except SourceUnavailable as exc:
                raise HTTPException(422, "A data source on this page is not currently exposable to the public: "
                                    f"{exc}. Fix the module's website consent and selection, then approve again.") from None
        # Route-parameterized probe (gap register item 16): v2 route reads
        # resolve empty without a route item, so the dry-run above never
        # exercises them and their first real read used to happen at visitor
        # request time (this is how the over-full-row expansion failure
        # reached the visitor). Re-resolve each tree once per real
        # currently-exposable record the route segment could name, so
        # record-driven failures refuse the approval here. A source with
        # nothing exposable is skipped: the visitor render is empty/hidden
        # by design then and there is nothing to probe.
        from .storefront.registry import route_probe
        sample = route_probe(db)
        for tree in trees:
            if not _has_bound_node(tree):
                continue
            refs = _route_references(tree)
            if not (refs["p"] or refs["c"]):
                continue
            for kind in ("p", "c"):
                keys: list[str] = []
                for module, source in sorted(refs[kind]):
                    keys.extend(await sample(ctx, kind, module, source))
                for key in sorted(set(keys)):
                    probe_ctx = SourceContext(current_tenant_id.get(), "en", ctx.active_modules,
                                              audience="public", route_item=key)
                    try:
                        if has_card(tree):
                            await resolve_cards(db, tree, probe_ctx)
                        elif has_repeat(tree):
                            from .storefront.composition import resolve_composition
                            await resolve_composition(tree, scalar_registry(db), collection_registry(db),
                                                      probe_ctx, item_resolver(db))
                        else:
                            await resolve_tree(tree, scalar_registry(db), probe_ctx,
                                               lambda t: page_problems(t, LANGUAGES), item_resolver(db))
                    except SourceUnavailable as exc:
                        raise HTTPException(422, "This page's dynamic template fails when a real published record "
                                            f"loads through its URL: {exc}. Fix the template or the module's website "
                                            "consent and selection, then approve again.") from None
        theme = await resolved_settings(db)
        await db.execute(text("""
            INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled,
                                         allow_connected_data, theme, audience_policy_version,
                                         approved_sources, activated_by, created_at, updated_at)
            VALUES (:tid, :h, :s, :p, true, true, CAST(:theme AS jsonb), :apv,
                    CAST(:src AS jsonb), :uid, now(), now())
            ON CONFLICT (host, slug, page_path) DO UPDATE
            SET enabled = true, allow_connected_data = true, theme = CAST(:theme AS jsonb),
                audience_policy_version = :apv, approved_sources = CAST(:src AS jsonb),
                activated_by = :uid, updated_at = now()
        """), {"tid": current_tenant_id.get(), "h": host, "s": slug,
               "p": page.slug, "theme": json.dumps(theme, ensure_ascii=False),
               "apv": AUDIENCE_POLICY_CONNECTED, "src": json.dumps(sources), "uid": user_id})
        if commit:
            await db.commit()
    else:
        await db.execute(text(
            "UPDATE site_activation SET enabled = false, updated_at = now()"
            " WHERE host = :h AND slug = :s AND page_path = :p AND allow_connected_data IS TRUE"
        ), {"h": host, "s": slug, "p": page.slug})
        if commit:
            await db.commit()
    return await get_public_access(db, page_id)


async def set_public_access(db: AsyncSession, page_id: uuid.UUID, *, enabled: bool,
                            user_id: uuid.UUID | None = None, commit: bool = True) -> dict:
    """Enable or disable anonymous access to one published page, synthetic scope.

    Only published pages can be made reachable; disabling is always allowed.
    The activation theme snapshots the workspace's saved site settings so the
    public header/colors match what the studio's settings describe, without
    ever reading the tenant's shared settings at request time.
    """
    page = await get_page(db, page_id, locked=True)
    if enabled and (page.status != "published" or page.published_tree is None):
        raise HTTPException(409, "Publish the page before making it public")
    if enabled and page.kind != "page":
        raise HTTPException(409, "Only pages have an address; templates, groups and the site document are part of every page")
    if enabled and has_data_bindings(page.published_tree):
        # The page assembler serves sections in synthetic scope only without ERP records, like
        # the bound nodes of schema-1 pages below.
        raise HTTPException(409, "Pages that read business data cannot be made public in synthetic scope")
    if enabled and _has_bound_node(page.published_tree):
        # publish() already refuses bound trees; this guards pages published
        # before that rule or through any other path. Synthetic scope serves
        # content only.
        raise HTTPException(409, "Pages that read business data cannot be made public in synthetic scope")
    slug = await _site_slug(db)
    host = _require_public_host(slug)
    # Fail-closed on managed rows (review F1): an activation row carrying
    # allow_connected_data=True can only come from a separately approved
    # operation. An ordinary availability toggle must not re-enable such a
    # row: that would expose connected data publicly without renewed scope.
    # Refuse instead of silently stripping the approved flag. Disabling is
    # unaffected and never touches the flag - and now also preserves the
    # connected-data audience wording the row was approved under instead of
    # overwriting it with the synthetic one.
    existing = (await db.execute(text(
        "SELECT enabled, allow_connected_data, audience_policy_version FROM site_activation"
        " WHERE host = :h AND slug = :s AND page_path = :p"
    ), {"h": host, "s": slug, "p": page.slug})).first()
    managed = existing is not None and existing.allow_connected_data
    effective_apv = (existing.audience_policy_version if managed and existing.audience_policy_version
                     else _AUDIENCE_POLICY)
    if enabled:
        if managed:
            if existing.enabled:
                # Already public under the managed activation: refusing the
                # toggle changes nothing, so say exactly that - never claim
                # the page is private when it is not.
                raise HTTPException(409, "This address is public under a managed connected-data activation. "
                                    "The ordinary availability toggle cannot change a managed activation; its current state is unchanged.")
            raise HTTPException(409, "This address has a managed connected-data activation, currently disabled. "
                                "Re-enabling public access needs the separately approved operation; the ordinary toggle leaves it unchanged.")
        # Sections hold only uploaded files and outside addresses from the trusted list (checked at
        # save and publish), and the assembler resolves every link again when it draws the page.
        problems = [] if is_schema2(page.published_tree) else synthetic_scope_violations(page.published_tree, host)
        if problems:
            raise HTTPException(422, "This page cannot be made public: it references " + ", ".join(problems)
                                + f". Public pages in synthetic scope only allow addresses on {host} or relative links. "
                                "Edit the page, publish it again, then make it public; it stays private meanwhile.")
    theme = await resolved_settings(db)
    await db.execute(text("""
        INSERT INTO site_activation (tenant_id, host, slug, page_path, enabled,
                                     allow_connected_data, theme, audience_policy_version,
                                     activated_by, created_at, updated_at)
        VALUES (:tid, :h, :s, :p, :en, false, CAST(:theme AS jsonb), :apv, :uid, now(), now())
        ON CONFLICT (host, slug, page_path) DO UPDATE
        SET enabled = :en, theme = CAST(:theme AS jsonb), audience_policy_version = :apv,
            activated_by = :uid, updated_at = now()
    """), {"tid": current_tenant_id.get(), "h": host, "s": slug,
           "p": page.slug, "en": enabled, "theme": json.dumps(theme, ensure_ascii=False),
           "apv": effective_apv, "uid": user_id})
    if commit:
        await db.commit()
    return await get_public_access(db, page_id)


async def _refresh_activation_theme(db: AsyncSession, page, *, commit: bool = True) -> None:
    """Re-snapshot the workspace settings into this page's activation row, if
    one exists on this deployment's host. No-op without a configured host."""
    from app.core.config import settings
    host = (settings.PUBLIC_SITE_HOST or "").strip().lower()
    if not host:
        return
    slug = await _site_slug(db)
    host = _public_host_for(slug)
    theme = await resolved_settings(db)
    await db.execute(text(
        "UPDATE site_activation SET theme = CAST(:theme AS jsonb), updated_at = now()"
        " WHERE host = :h AND slug = :s AND page_path = :p"
    ), {"theme": json.dumps(theme, ensure_ascii=False), "h": host,
        "s": slug, "p": page.slug})
    if commit:
        await db.commit()


async def refresh_activation_themes(db: AsyncSession, *, commit: bool = True) -> None:
    """Re-snapshot this workspace's settings into its activation rows on this
    deployment's host after the workspace theme or logo changes. Only sites that
    follow the workspace are touched: any other site's activation snapshot stays
    byte-identical until its own settings are saved. No-op without a configured host."""
    from app.core.config import settings
    host = (settings.PUBLIC_SITE_HOST or "").strip().lower()
    if not host:
        return
    if (await get_settings(db)).get("follow_workspace") is not True:
        return
    slug = await _site_slug(db)
    host = _public_host_for(slug)
    theme = await resolved_settings(db)
    await db.execute(text(
        "UPDATE site_activation SET theme = CAST(:theme AS jsonb), updated_at = now()"
        " WHERE host = :h AND slug = :s"
    ), {"theme": json.dumps(theme, ensure_ascii=False), "h": host, "s": slug})
    if commit:
        await db.commit()


async def get_settings(db: AsyncSession) -> dict:
    res = await db.execute(select(SiteSettings).limit(1))
    row = res.scalars().first()
    return dict(row.value) if row else {}


def _radius_px(value) -> int | None:
    """Pack radius (\"0.625rem\") to the renderer's integer px, or None to omit."""
    if isinstance(value, str):
        try:
            if value.endswith("rem"):
                return max(0, min(64, round(float(value[:-3]) * 16)))
            if value.endswith("px"):
                return max(0, min(64, round(float(value[:-2]))))
        except ValueError:
            return None
    return None


async def _workspace_logo(db: AsyncSession) -> str:
    from app.platform.settings.branding import get_workspace_logo
    return await get_workspace_logo(db)


async def workspace_theme_base(db: AsyncSession) -> dict:
    """The workspace's resolved theme pack mapped onto the site renderer's v0 tokens,
    plus the workspace logo. Base layer for sites that follow the workspace."""
    from app.platform.themes import service as themes
    tid = current_tenant_id.get()
    tenant = await db.get(Tenant, tid) if tid else None
    if tenant is None:
        return {}
    pack = await themes.resolved(db, tenant)
    light = themes.site_colors(pack, tenant)
    base: dict = {"colors": {"light": {t: light[t] for t in COLOR_TOKENS
                                        if isinstance(light.get(t), str) and HEX.fullmatch(light[t])}},
                  "typography": {"family": "sans-serif"}}
    radius = _radius_px(pack.get("radius"))
    if radius is not None:
        base["shape"] = {"radius": radius}
    logo = await _workspace_logo(db)
    if logo:
        base["header"] = {"brand": "", "links": [], "actions": [], "logo": logo}
    return base


def _merge_site_settings(base: dict, explicit: dict) -> dict:
    """Explicit site settings win over the workspace base, per token for colors and
    per key for the header (a site with no logo of its own inherits the workspace's)."""
    out = dict(base)
    if "colors" in explicit:
        light = {**(base.get("colors") or {}).get("light", {}),
                 **(explicit["colors"].get("light") or {})}
        out["colors"] = {"light": light}
    for key in ("typography", "shape"):
        if key in explicit:
            out[key] = explicit[key]
    if "header" in explicit:
        out["header"] = {**(base.get("header") or {}), **explicit["header"]}
    if "footer" in explicit:
        out["footer"] = explicit["footer"]
    # The storefront opt-in (ADR-020) and «يظهر في جوجل» belong to the site, never to the
    # workspace base.
    for key in ("storefront", "seo"):
        if key in explicit:
            out[key] = explicit[key]
    return out


def search_indexable(value) -> bool:
    """«يظهر في جوجل»: whether a settings value (or an activation's snapshot of it) asks search
    engines to index the site. Off unless the owner turned it on."""
    seo = value.get("seo") if isinstance(value, dict) else None
    return isinstance(seo, dict) and seo.get("index") is True


async def resolved_settings(db: AsyncSession) -> dict:
    """What visitors get. Sites that follow the workspace (the new-workspace default,
    opt-in otherwise) render the workspace theme and logo under their own overrides;
    other sites keep exactly their stored settings."""
    raw = await get_settings(db)
    if raw.get("follow_workspace") is not True:
        return raw
    return _merge_site_settings(await workspace_theme_base(db), raw)


def settings_token(value: dict) -> str:
    """Tenant-bound content fingerprint, not a monotonic revision counter."""
    snapshot = {"tenant": str(current_tenant_id.get()), "value": value}
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


async def put_settings(db: AsyncSession, *, value: dict, expected_token: str | None = None) -> dict:
    """Serialize even first creation on the tenant row, then compare a fresh snapshot.

    Legacy callers may omit the token. Those writes are serialized but unconditional.
    Shared settings are live configuration, not a page draft or publish transaction.
    """
    clean = check_settings(value)
    tid = current_tenant_id.get()
    if tid is None:
        raise HTTPException(409, "Workspace context required for site settings")
    tenant = await db.execute(select(Tenant.id).where(Tenant.id == tid).with_for_update())
    if tenant.scalar_one_or_none() is None:
        raise HTTPException(404, "Workspace not found")
    res = await db.execute(select(SiteSettings).limit(1).with_for_update()
                           .execution_options(populate_existing=True))
    row = res.scalars().first()
    current = dict(row.value) if row else {}
    if expected_token is not None and expected_token != settings_token(current):
        raise HTTPException(409, "Shared site settings changed in another session. Local changes were not saved.")
    if row is None:
        row = SiteSettings(value=clean)
        db.add(row)
    else:
        row.value = clean
    await db.commit()
    await db.refresh(row)
    # Public pages render the header and footer from the snapshot taken into their
    # activation row, so a design change used to stay invisible on every live page
    # until that page was republished, with nothing telling the author. Refresh the
    # snapshots that follow this workspace now; a site with its own settings keeps
    # its own snapshot untouched.
    await refresh_activation_themes(db)
    return dict(row.value)
