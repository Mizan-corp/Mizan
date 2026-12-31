"""The guides on the shop's website (framework/public_pages.py): the page of them all, one of each, and the strip
a shop can add to its home page. A guide is there while it is published, in the languages it is written in."""
from sqlalchemy import select

from app.activities.general.modules.guides.models import Guide
from app.activities.general.modules.guides.text import nodes, opening
from app.framework import rich_text
from app.framework.public_pages import Card, Entry, PublicPage, PublicPages, Strip

PREFIX = "guides"
NAME = ("الأدلة", "Guides")
MORE = ("أدلة تانية", "More guides")
CARD_LINE, DESCRIPTION, OTHERS = 110, 160, 3


def _in(guide, language: str) -> tuple[str, str]:
    """(title, text) in this language."""
    return (guide.title_en, guide.body_en) if language == "en" else (guide.title, guide.body)


def _languages(guide) -> tuple[str, ...]:
    """What this guide is written in: a title and a text in each. Which of them the website has is its own to say."""
    return tuple(lang for lang in ("ar", "en") if all(part and rich_text.to_text(part) for part in _in(guide, lang)))


async def on_site(db) -> list[Guide]:
    return list((await db.execute(select(Guide).where(Guide.published_at.is_not(None)).order_by(Guide.published_at.desc(), Guide.id))).scalars())


def _cards(guides: list[Guide], language: str) -> list[Card]:
    return [Card(rest=g.slug, title=_in(g, language)[0], line=opening(_in(g, language)[1], CARD_LINE), photo=g.photo_url)
            for g in guides if language in _languages(g)]


def offered_after(guides: list[Guide], guide_id, language: str) -> list[Card]:
    """The ones offered after this guide. `guide_id` is None for one that isn't saved yet."""
    return _cards([g for g in guides if g.id != guide_id], language)[:OTHERS]


def page_of(guide, language: str, others: list[Card] = ()) -> PublicPage:
    """One guide as a visitor reads it. `guide` is a saved one, or the form's while it is being written."""
    title, body = _in(guide, language)
    return PublicPage(title=title, languages=_languages(guide), description=opening(body, DESCRIPTION), photo=guide.photo_url,
                      nodes=nodes(body, language), published=guide.published_at,
                      record=(guide.record_source, guide.record_id) if guide.record_id else None,
                      cards=tuple(others), cards_title=MORE[language == "en"] if others else "")


async def read(db, ctx, rest: str) -> PublicPage | None:
    guides = await on_site(db)
    if not rest:
        written = tuple(lang for lang in ("ar", "en") if any(lang in _languages(g) for g in guides))
        if not written:
            return None
        language = ctx.language if ctx.language in written else written[0]
        return PublicPage(title=NAME[language == "en"], languages=written, cards=tuple(_cards(guides, language)))
    guide = next((g for g in guides if g.slug == rest), None)
    written = _languages(guide) if guide else ()
    if not written:
        return None
    language = ctx.language if ctx.language in written else written[0]
    return page_of(guide, language, offered_after(guides, guide.id, language))


async def entries(db, ctx) -> list[Entry]:
    out = [Entry(rest=g.slug, languages=langs, changed=g.changed_at) for g in await on_site(db) if (langs := _languages(g))]
    if not out:
        return []
    return [Entry(rest="", languages=tuple(lang for lang in ("ar", "en") if any(lang in e.languages for e in out)), changed=max(e.changed for e in out)), *out]


async def newest(db, ctx, count: int) -> list[Card]:
    return _cards(await on_site(db), ctx.language)[:count]


async def photo_shown(db, ctx, url: str) -> bool:
    guide = await db.scalar(select(Guide).where(Guide.photo_url == url, Guide.published_at.is_not(None)))
    return guide is not None and bool(_languages(guide))


PAGES = PublicPages(
    prefix=PREFIX, name=NAME, read=read, entries=entries, photo_shown=photo_shown,
    strip=Strip(title=NAME, read=newest,
                line=("آخر الأدلة اللي نشرتها، وكل واحد بيوصّل لخدمة أو منتج.", "Your latest guides, each leading to a service or product."),
                empty=("انشر أول دليل الأول.", "Publish your first guide first.")))
