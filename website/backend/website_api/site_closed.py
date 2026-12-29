"""A shop's site while it is closed: «الموقع الإلكتروني» is off in its «الوحدات» (QA, 29 December 2026: a site switched
off that way still took an order, and its owner couldn't open it).

Every address of the site then answers with one plain page: whose site it is, by the name and logo it published, that it
is closed, never why, and the shop's phone when the owner shows one on the site. Nothing is read, put in a cart, ordered, booked or sent. Published pages keep their state,
so switching the module on brings the site back as it was. The orders already in are finished from the shop's own screens.

`closed_for` is the one place that says whether a site is closed, and OPEN_SQL the same rule inside a query. It is asked
where a site's row is read (public_pages), which every public address does before anything else.
"""
import re
from html import escape

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import text

from .plain import CLOCK, language, plain_page

MODULE = "website"
_LOGO = re.compile(r"/uploads/[A-Za-z0-9_./-]+")
_WORDS = {"en": ("The site is closed right now", "You can call the shop.", "Try again later."),
          "ar": ("الموقع مقفول دلوقتي", "تقدر تكلّم المحل.", "جرّب تاني بعدين.")}
# For a query over `tenants t`: the site is open. A workspace with no list of modules has the default ones (activation.py).
OPEN_SQL = f"(t.active_modules = '[]'::jsonb OR t.active_modules @> '[\"{MODULE}\"]'::jsonb)"


class SiteClosed(HTTPException):
    def __init__(self, phone: str | None = None, names: dict[str, str] | None = None, logo: str = ""):
        super().__init__(503, "The site is closed right now")
        self.phone, self.names, self.logo = phone, names or {}, logo


def closed_for(row) -> str | None:
    """Why the site is closed, or None: it is open. `row`: a site's activation, with its workspace's `modules`."""
    modules = getattr(row, "modules", None)
    return "module" if isinstance(modules, list) and modules and MODULE not in modules else None


async def _whose(db, row, details: dict) -> tuple[dict[str, str], str]:
    """The shop's name in each language and its logo: as its site shows them, else the name on its papers."""
    from app.platform.site.shop_details import with_brand, with_identity
    from app.platform.tenancy.context import bind_tenant

    await bind_tenant(db, row.tid)
    site = await db.scalar(text("SELECT published_tree FROM site_pages WHERE tenant_id = :t AND kind = 'site' AND status = 'published'"
                                " AND published_tree IS NOT NULL LIMIT 1"), {"t": row.tid})
    identity = with_identity(site, details)["identity"] if site and (site.get("identity") or details) else {}
    theme = row.activation_theme if isinstance(row.activation_theme, dict) else {}
    header = with_brand({**theme, "header": theme.get("header") or {}}, details)["header"]  # a site from before sections
    papers = row.profile if isinstance(row.profile, dict) else {}
    brand = {"ar": header.get("brand"), **(header.get("brand_labels") or {})}

    def named(lang: str) -> str:
        shown = [name.get(at) for name in (identity.get("name") or {}, brand) for at in (lang, "ar", "en")]
        return next(n.strip() for n in (*shown, papers.get(f"company_name_{lang}"), papers.get("store_name"), row.shop) if (n or "").strip())

    logo = (identity.get("logo") or {}).get("file") or header.get("logo") or ""
    return {lang: named(lang) for lang in _WORDS}, logo if _LOGO.fullmatch(logo) and ".." not in logo else ""


async def refuse_if_closed(db, row) -> None:
    """The `row` of `closed_for`, with what the page says of the shop: its workspace's `country`, `profile` and name
    (`shop`), and the site's `activation_theme`."""
    if closed_for(row) is None:
        return
    from app.platform.settings.business_profile import published

    details = published(getattr(row, "profile", None), getattr(row, "country", None))
    phone = next(iter(details.get("phones") or []), None) or (details.get("whatsapp") or {}).get("number")
    raise SiteClosed(phone, *await _whose(db, row, details))


async def site_closed_page(request: Request, exc: SiteClosed):
    from .routers.public_pages import _HEADERS

    if "text/html" not in request.headers.get("accept", ""):
        return JSONResponse({"detail": exc.detail}, exc.status_code)  # a script or a file, not a visitor
    lang = language(request)
    heading, call, later = _WORDS[lang]
    button = f'<a href="tel:{escape(exc.phone.replace(" ", ""))}" dir="ltr">{escape(exc.phone)}</a>' if exc.phone else ""
    page = plain_page(lang, CLOCK, heading, call if button else later, button=button, shop=exc.names.get(lang, ""), logo=exc.logo)
    return HTMLResponse(page, exc.status_code, headers=_HEADERS)
