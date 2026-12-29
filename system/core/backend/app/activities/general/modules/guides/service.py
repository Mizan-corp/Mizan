"""Guides: business logic. Everything a guide leads to is asked of framework/site_records.py."""
import re
import unicodedata
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.guides.models import Guide
from app.activities.general.modules.guides.schemas import Filter, GuideIn, PreviewIn, RecordRef
from app.activities.general.modules.guides.site.public import PREFIX, offered_after, on_site, page_of
from app.activities.general.modules.guides.text import BlockTooLong, blocks
from app.framework import files, rich_text, site_records
from app.framework.activation import get_active_modules
from app.platform.audit.service import log as audit_log
from app.platform.auth.models.user import User

MAX_TEXT = 20_000        # what a visitor reads of one guide
SEARCH_LIMIT = 50
PHOTO_KIND = "record_photo"
PHOTO_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
MAX_PHOTO = 5 * 1024 * 1024
WAITING = "guide-new"    # the owner of a photo sent before its guide was saved

NOT_FOUND = "الدليل ده مش موجود"
MISSING = {"title": "العنوان", "body": "الكلام", "record": "الخدمة أو المنتج"}

_MARKS = re.compile("[\u0300-\u036f\u0610-\u061a\u064b-\u065f\u0670\u200c-\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]")
_BETWEEN = re.compile("[^0-9a-z\u0621-\u064a]+")


# ── The website it is written for ────────────────────────────────────────────────────────────────

async def languages(db: AsyncSession) -> list[str]:
    """The website's languages, the main one first."""
    from app.platform.site.service import site_languages as documented
    from app.platform.site.simple.publish import site_languages
    from app.platform.site.simple.service import load_snapshot

    found = await documented(db)
    if not found:
        snap = await load_snapshot(db)
        found = site_languages(snap, [p for p in snap.pages if p.status != "archived"])
    return [lang for lang in found if lang in ("ar", "en")] or ["ar"]


async def address(db: AsyncSession, slug: str | None = None) -> str | None:
    """A guide's page on the website, or the page of them all. None while the shop has no website."""
    from app.platform.site.simple.publish import _host_and_slug, public_url
    from app.platform.site.service import public_address

    host, site = await _host_and_slug(db)
    if public_url(host, site) is None:
        return None
    return public_address(host, site, f"/{PREFIX}/{slug}" if slug else f"/{PREFIX}")


async def sources(db: AsyncSession) -> list[site_records.RecordSource]:
    return site_records.sources(await get_active_modules(db))


async def offered(db: AsyncSession) -> list[site_records.RecordSource]:
    """The sources with something on the website now."""
    return [s for s in await sources(db) if await s.search(db, "", 1)]


async def _can_be_asked(db: AsyncSession) -> bool:
    """Whether a visitor has a way to ask for a service on the live site: it is the same way for all of them. A site
    that isn't live yet is missing nothing."""
    from app.platform.site.service_ask import live_pages, way

    return not await live_pages(db) or await way(db, "", "ar") is not None


async def site(db: AsyncSession) -> dict:
    return {"languages": await languages(db), "services_have_button": await _can_be_asked(db),
            "sources": [{"id": s.id, "kind": s.kind, "name": s.many[0], "name_en": s.many[1]} for s in await offered(db)]}


def _record_out(source: site_records.RecordSource, record: site_records.SiteRecord) -> dict:
    ar, en = record.price or (None, None)
    return {"source": source.id, "id": record.id, "kind": source.kind, "name": record.name[0], "name_en": record.name[1],
            "price": ar, "price_en": en, "photo": record.photo, "on_site": record.on_site}


async def records_of(db: AsyncSession, guides: list[Guide]) -> dict[tuple[str, str], dict]:
    """What these guides lead to, as it is today, by (source, id). One that was deleted, or whose module is off,
    has no name and isn't on the website, so saving the guide doesn't lose it."""
    out = {}
    for source in await sources(db):
        ids = sorted({g.record_id for g in guides if g.record_source == source.id})
        for found in (await source.read(db, ids)).values() if ids else ():
            out[source.id, found.id] = _record_out(source, found)
    for g in guides:
        if g.record_id and (g.record_source, g.record_id) not in out:
            out[g.record_source, g.record_id] = {"source": g.record_source, "id": g.record_id, "kind": site_records.kind_of(g.record_source),
                                                 "name": "", "name_en": "", "on_site": False}
    return out


async def search_records(db: AsyncSession, source_id: str, q: str) -> list[dict]:
    source = next((s for s in await sources(db) if s.id == source_id), None)
    if source is None:
        raise HTTPException(404, "النوع ده مش متاح")
    return [_record_out(source, r) for r in await source.search(db, q.strip(), SEARCH_LIMIT)]


# ── Reading ──────────────────────────────────────────────────────────────────────────────────────

def _card(guide: Guide, records: dict) -> dict:
    return {"id": guide.id, "title": guide.title, "title_en": guide.title_en, "photo_url": guide.photo_url,
            "published": guide.published_at is not None, "changed_at": guide.changed_at,
            "record": records.get((guide.record_source, guide.record_id))}


async def _whole(db: AsyncSession, guide: Guide) -> dict:
    return {**_card(guide, await records_of(db, [guide])), "version": guide.version, "body": guide.body, "body_en": guide.body_en,
            "published_at": guide.published_at, "address": await address(db, guide.slug) if guide.published_at else None}


async def _guide(db: AsyncSession, guide_id: uuid.UUID, *, lock: bool = False) -> Guide:
    query = select(Guide).where(Guide.id == guide_id)
    guide = await db.scalar(query.with_for_update() if lock else query)
    if guide is None:
        raise HTTPException(404, NOT_FOUND)
    return guide


async def all_guides(db: AsyncSession, show: Filter, q: str) -> dict:
    """The list, the newest change first."""
    published = await db.scalar(select(func.count()).select_from(Guide).where(Guide.published_at.is_not(None))) or 0
    total = await db.scalar(select(func.count()).select_from(Guide)) or 0
    query = select(Guide).order_by(Guide.changed_at.desc(), Guide.id)
    if show != "all":
        query = query.where(Guide.published_at.is_not(None) if show == "published" else Guide.published_at.is_(None))
    if words := q.split():
        query = query.where(*[or_(Guide.title.icontains(w, autoescape=True), Guide.title_en.icontains(w, autoescape=True)) for w in words])
    guides = list((await db.execute(query)).scalars())
    records = await records_of(db, guides)
    return {"items": [_card(g, records) for g in guides],
            "counts": {"all": total, "published": published, "drafts": total - published},
            "address": await address(db) if published else None}


async def one(db: AsyncSession, guide_id: uuid.UUID) -> dict:
    return await _whole(db, await _guide(db, guide_id))


async def preview(db: AsyncSession, data: PreviewIn) -> str:
    """The guide's page as the website would draw it from the form, saved or not, half written too."""
    from app.platform.site.module_pages import preview as drawn

    guide = Guide(title=data.title, title_en=data.title_en, body=_text(data.body), body_en=_text(data.body_en), photo_url=data.photo_url,
                  record_source=data.record.source if data.record else None, record_id=data.record.id if data.record else None,
                  published_at=data.published_at or datetime.now(UTC))
    more = offered_after(await on_site(db), data.id, data.language)
    return await drawn(db, PREFIX, page_of(guide, data.language, more), data.language)


# ── Writing ──────────────────────────────────────────────────────────────────────────────────────

def _segment(title: str) -> str:
    """The address made from a title: small letters and digits, one dash between words."""
    return _BETWEEN.sub("-", _MARKS.sub("", unicodedata.normalize("NFKC", title)).lower()).strip("-")[:100].strip("-")


async def _free_slug(db: AsyncSession, title: str) -> str:
    base = _segment(title) or "guide"
    taken = set((await db.execute(select(Guide.slug).where(or_(Guide.slug == base, Guide.slug.startswith(f"{base}-", autoescape=True))))).scalars())
    return next(s for n in range(1, len(taken) + 2) if (s := base if n == 1 else f"{base}-{n}") not in taken)


def _text(value: str) -> str:
    if rich_text.visible_length(value) > MAX_TEXT:
        raise HTTPException(422, f"الكلام أطول من {MAX_TEXT} حرف. قسّمه على دليلين.")
    text = rich_text.clean(value) or ""
    try:
        blocks(text)
    except BlockTooLong:
        raise HTTPException(422, "فيه فقرة أو قايمة طويلة أوي. قسّمها.") from None
    return text


async def _record(db: AsyncSession, guide: Guide, ref: RecordRef | None) -> bool:
    """Set what the guide leads to. Whether publishing can go on: it leads to one, or the shop has none to choose."""
    same = ref is not None and (ref.source, ref.id) == (guide.record_source, guide.record_id)
    if ref is not None and not same:
        source = next((s for s in await sources(db) if s.id == ref.source), None)
        found = (await source.read(db, [ref.id])).get(ref.id) if source else None
        if found is None or not found.on_site:
            raise HTTPException(422, "اختار خدمة أو منتج معروض على موقعك")
    guide.record_source, guide.record_id = (ref.source, ref.id) if ref else (None, None)
    return ref is not None or not await offered(db)


async def _photo(db: AsyncSession, guide: Guide, url: str | None) -> None:
    """Keep the photo the form holds and delete the one it replaced."""
    if url == guide.photo_url:
        return
    owner = f"guide-{guide.id}"
    if url is not None:
        sent = await db.scalar(select(files.WorkspaceFile).where(
            files.WorkspaceFile.url == url, files.WorkspaceFile.kind == PHOTO_KIND, files.WorkspaceFile.owner_id == WAITING))
        if sent is None:
            raise HTTPException(422, "ارفع الصورة تاني")
    await files.remove(db, kind=PHOTO_KIND, owner_id=owner)
    if url is not None:
        sent.owner_id = owner
    guide.photo_url = url


async def _unchanged(db: AsyncSession, guide: Guide, version: int | None) -> None:
    """Refuse when someone saved the guide since `version` was opened, and say who and when. Sending the version
    in the answer saves over theirs, which the person chooses."""
    if version == guide.version:
        return
    name = await db.scalar(select(User.full_name).where(User.id == guide.changed_by)) if guide.changed_by else None
    raise HTTPException(409, {"message": "حد حفظ الدليل ده بعد ما فتحته", "version": guide.version, "changed_by": name,
                              "changed_at": guide.changed_at.isoformat()})


async def save(db: AsyncSession, guide_id: uuid.UUID | None, data: GuideIn, user: User) -> dict:
    """Save the form. With `published` it is on the website from now, so what publishing needs must be there."""
    if guide_id is None:
        guide = Guide(id=uuid.uuid4(), version=0)
    else:
        guide = await _guide(db, guide_id, lock=True)
        await _unchanged(db, guide, data.version)
    was = guide.published_at is not None
    guide.title, guide.title_en = data.title, data.title_en
    guide.body, guide.body_en = _text(data.body), _text(data.body_en)
    leads = await _record(db, guide, data.record)
    if data.published:
        english = (await languages(db))[0] == "en"
        title, body = (guide.title_en, guide.body_en) if english else (guide.title, guide.body)
        missing = [key for key, there in (("title", title), ("body", rich_text.to_text(body)), ("record", leads)) if not there]
        if missing:
            raise HTTPException(422, {"message": f"ناقص عشان يتنشر: {'، '.join(MISSING[m] for m in missing)}", "missing": missing})
        guide.slug = guide.slug or await _free_slug(db, title)
        if not was:
            guide.published_at = datetime.now(UTC)
    else:
        guide.published_at = None
    guide.changed_at, guide.changed_by, guide.version = datetime.now(UTC), user.id, guide.version + 1
    if guide_id is None:
        db.add(guide)
        await db.flush()
    await _photo(db, guide, data.photo_url)
    if was != data.published:
        await audit_log(db, "guide", "publish" if data.published else "unpublish", user.id, user.full_name, guide.id,
                        {"title": guide.title or guide.title_en}, "نشر دليل على الموقع" if data.published else "شيل دليل من الموقع")
    await db.commit()
    return await _whole(db, guide)


async def delete(db: AsyncSession, guide_id: uuid.UUID, version: int, user: User) -> None:
    guide = await _guide(db, guide_id, lock=True)
    await _unchanged(db, guide, version)
    if guide.published_at is not None:
        raise HTTPException(409, "الدليل على الموقع. شيله من الموقع الأول، وبعدين امسحه.")
    await files.remove(db, kind=PHOTO_KIND, owner_id=f"guide-{guide.id}")
    await audit_log(db, "guide", "delete", user.id, user.full_name, guide.id, {"title": guide.title or guide.title_en}, "مسح دليل")
    await db.delete(guide)
    await db.commit()


async def upload_photo(db: AsyncSession, content: bytes, filename: str | None, content_type: str | None) -> str:
    """Keep a photo until its guide is saved; one that never was goes after a day."""
    from app.framework.storage import ensure_room
    from app.platform.site.photos import widths_for_upload

    if content_type not in PHOTO_TYPES:
        raise HTTPException(422, "الصورة لازم تكون JPG أو PNG أو WebP")
    if len(content) > MAX_PHOTO:
        raise HTTPException(422, "الصورة أكبر من 5 ميجا")
    await ensure_room(db, len(content))
    old = (await db.execute(select(files.WorkspaceFile.url).where(
        files.WorkspaceFile.kind == PHOTO_KIND, files.WorkspaceFile.owner_id == WAITING,
        files.WorkspaceFile.created_at < datetime.now(UTC) - timedelta(days=1)))).scalars().all()
    for url in old:
        await files.remove(db, url=url)
    stem = re.sub(r"\.[^.]*$", "", (filename or "").replace("\\", "/").split("/")[-1]) or "photo"
    url = await files.store(db, content, kind=PHOTO_KIND, owner_id=WAITING, filename=stem + PHOTO_TYPES[content_type],
                            content_type=content_type, replace=False)
    await widths_for_upload(db, url, content, filename)
    await db.commit()
    return url
