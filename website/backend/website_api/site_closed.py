"""A shop's site while it is closed: «الموقع الإلكتروني» is off in its «الوحدات» (QA, 29 December 2026: a site switched
off that way still took an order, and its owner couldn't open it), or the owner closed it for a while with «اقفل الموقع»
(app/platform/site/closing.py).

Every address of the site then answers with one plain page: whose site it is, by the name and logo it published, that it
is closed, never why, and the shop's phone when the owner shows one on the site. Nothing is read, put in a cart, ordered,
booked or sent. Published pages keep their state, so switching the module on, or opening the site, brings it back as it
was. The orders already in are finished from the shop's own screens.

`closed_for` is the one place that says whether a site is closed, and OPEN_SQL the same rule inside a query. It is asked
where a site's row is read (public_pages), which every public address does before anything else. A site its owner closed
still opens in the browser that tries out the new look (tryout.py), to look at. What is sent from there would be a real
order or message, so it is refused as a visitor's is, and the page says why.
"""
import re
from contextlib import contextmanager
from contextvars import ContextVar
from html import escape

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import text

from app.platform.site import closing, passes

from .plain import CLOCK, language, plain_page

MODULE = "website"
_LOGO = re.compile(r"/uploads/[A-Za-z0-9_./-]+")
_WORDS = {"en": ("The site is closed right now", "You can call the shop.", "Try again later."),
          "ar": ("الموقع مقفول دلوقتي", "تقدر تكلّم المحل.", "جرّب تاني بعدين.")}
# For the owner, when he sends something from the try-out.
_FROM_TRYOUT = {"en": ("Your site is closed, so nothing was sent",
                       "What you send from the try-out reaches your shop as a real order or message. Open the site in Mizan first.",
                       "Back to the try-out"),
                "ar": ("موقعك مقفول، فمفيش حاجة اتبعتت",
                       "اللي بتبعته من التجربة بيوصل لمحلك طلب أو رسالة بجد. افتح الموقع من ميزان الأول.",
                       "ارجع للتجربة")}
_CLOSED = (f"EXISTS (SELECT 1 FROM store_settings c WHERE c.tenant_id = t.id AND c.key = '{closing.KEY}'"
           f" AND c.value = '{closing.CLOSED}')")
# Read with a site's row: whether its owner closed it.
CLOSED_SQL = f"{_CLOSED} AS closed"
_pass: ContextVar[tuple[str | None, str, bool]] = ContextVar("site_closed_pass", default=(None, "", False))
# For a query over `tenants t`: the site is open. A workspace with no list of modules has the default ones (activation.py).
OPEN_SQL = f"(t.active_modules = '[]'::jsonb OR t.active_modules @> '[\"{MODULE}\"]'::jsonb) AND NOT {_CLOSED}"


class SiteClosed(HTTPException):
    def __init__(self, phone: str | None = None, names: dict[str, str] | None = None, logo: str = "", from_tryout: bool = False):
        super().__init__(503, "The site is closed right now")
        self.phone, self.names, self.logo, self.from_tryout = phone, names or {}, logo, from_tryout


@contextmanager
def carrying(value: str | None, purpose: str, sending: bool = False):
    """While a request that brought this try-out pass (the ERP's link, or the cookie it leaves) is answered. `sending`:
    it sends something, and doesn't only look."""
    token = _pass.set((value, purpose, sending))
    try:
        yield
    finally:
        _pass.reset(token)


def opens(value: str | None, purpose: str, tenant_id) -> bool:
    """Whether this pass was made for that, for this shop, and hasn't run out."""
    found = passes.read(value, purpose)
    return found is not None and found.tenant_id == tenant_id


def closed_for(row) -> str | None:
    """Why the site is closed, or None: it is open. `row`: a site's activation, with its workspace's `modules`
    and `closed` (CLOSED_SQL)."""
    modules = getattr(row, "modules", None)
    if isinstance(modules, list) and modules and MODULE not in modules:
        return "module"
    return "owner" if getattr(row, "closed", None) is True else None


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
    why = closed_for(row)
    if why is None:
        return
    value, purpose, sending = _pass.get()
    if why == "owner" and opens(value, purpose, row.tid):
        if sending:
            raise SiteClosed(from_tryout=True)
        return
    from app.platform.settings.business_profile import published

    details = published(getattr(row, "profile", None), getattr(row, "country", None))
    phone = next(iter(details.get("phones") or []), None) or (details.get("whatsapp") or {}).get("number")
    raise SiteClosed(phone, *await _whose(db, row, details))


async def site_closed_page(request: Request, exc: SiteClosed):
    from .routers.public_pages import _HEADERS, _public_host, _workspace_label

    if "text/html" not in request.headers.get("accept", ""):  # a script or a file; `said` is what the page's own says
        said = {k: f"{_FROM_TRYOUT[k][0]}. {_FROM_TRYOUT[k][1]}" if exc.from_tryout else _WORDS[k][0] for k in _WORDS}
        return JSONResponse({"detail": exc.detail, "said": said}, exc.status_code)
    lang = language(request)
    if exc.from_tryout:
        heading, line, back = _FROM_TRYOUT[lang]
        own = _workspace_label(_public_host(request)) is not None  # the shop's own address: its home is at the top
        home = "/" if own else "/".join(["/site", request.path_params.get("slug", "")])
        return HTMLResponse(plain_page(lang, CLOCK, heading, line, button=f'<a href="{escape(home)}">{back}</a>'), exc.status_code, headers=_HEADERS)
    heading, call, later = _WORDS[lang]
    button = f'<a href="tel:{escape(exc.phone.replace(" ", ""))}" dir="ltr">{escape(exc.phone)}</a>' if exc.phone else ""
    page = plain_page(lang, CLOCK, heading, call if button else later, button=button, shop=exc.names.get(lang, ""), logo=exc.logo)
    return HTMLResponse(page, exc.status_code, headers=_HEADERS)
