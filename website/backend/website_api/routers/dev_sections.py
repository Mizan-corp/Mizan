"""/_dev/sections: the variant gallery (ADR-021, PLAN M1-06; app/platform/site/gallery.py).

Development only: in production every address here is a 404. The gallery page carries no script;
its frame is a section page served under the public pages' CSP, framed by the gallery only.
"""
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, HTMLResponse

from app.core.config import settings
from app.platform.site import gallery
from app.platform.site.sections import registry
from app.platform.site.site_document import THEMES
from website_api.routers.public_pages import _SECTION_HEADERS

router = APIRouter(tags=["Section gallery (development)"], include_in_schema=False)

_PAGE_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "X-Robots-Tag": "noindex",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-src 'self'; "
                               "form-action 'none'; base-uri 'none'; frame-ancestors 'none'",
}
_FRAME_POLICY = _SECTION_HEADERS["Content-Security-Policy"].replace("frame-ancestors 'none'", "frame-ancestors 'self'")
assert _FRAME_POLICY != _SECTION_HEADERS["Content-Security-Policy"]
_FRAME_HEADERS = {**_SECTION_HEADERS, "Cache-Control": "no-store", "X-Robots-Tag": "noindex",
                  "Content-Security-Policy": _FRAME_POLICY}


def _check(theme: str, lang: str) -> None:
    if settings.is_production:
        raise HTTPException(404, "Not found")
    if theme not in THEMES or lang not in gallery.LANGUAGES:
        raise HTTPException(400, f"theme is one of {', '.join(THEMES)}; lang is one of {', '.join(gallery.LANGUAGES)}")


@router.get(gallery.PATH, response_class=HTMLResponse)
async def gallery_page(theme: str = "classic", lang: str = "ar", width: str = "390"):
    _check(theme, lang)
    if width not in gallery.WIDTHS:
        raise HTTPException(400, f"width is one of {', '.join(gallery.WIDTHS)}")
    return HTMLResponse(gallery.page(registry().types, theme=theme, lang=lang, width=width), headers=_PAGE_HEADERS)


@router.get(gallery.FRAME_PATH, response_class=HTMLResponse)
async def gallery_frame(theme: str = "classic", lang: str = "ar", only: str | None = None):
    _check(theme, lang)
    try:
        html = gallery.frame(registry().types, theme=theme, lang=lang, only=only)
    except KeyError:
        raise HTTPException(404, "No such entry") from None
    return HTMLResponse(html, headers=_FRAME_HEADERS)


@router.get("/uploads/gallery/{name}")
async def gallery_photo(name: str):
    """The gallery's example photos, at an address its sections may show."""
    _check("classic", "ar")
    path = next((p for p in gallery.PHOTOS.glob("*.webp") if p.name == name), None)
    if path is None:
        raise HTTPException(404, "Not found")
    return FileResponse(path, media_type="image/webp", headers={"Cache-Control": "no-store"})
