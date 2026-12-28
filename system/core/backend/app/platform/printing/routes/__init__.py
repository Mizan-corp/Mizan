"""Central print system — shared utilities.

Every document is opened in a browser tab with a print token (POST /auth/print-token). Each route
checks the permission of its document and the branch it belongs to (`guard`), and every text that
comes from the workspace (store, customer, supplier, product, user and branch names, notes, document
numbers) is escaped with `h()`. Errors reach the tab as an Arabic page (`PrintRoute`)."""
import html
import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, Response
from fastapi.routing import APIRoute


def h(s: str | None) -> str:
    """HTML escape helper — returns empty string for None."""
    return html.escape(str(s)) if s is not None else ""


PRINT_ERRORS = {
    401: "انتهت صلاحية رابط الطباعة. أغلق هذه الصفحة واطبع المستند من جديد من الشاشة.",
    403: "ليس لديك صلاحية طباعة هذا المستند.",
    404: "المستند غير موجود.",
    422: "رابط الطباعة غير صالح.",
}


def error_page(status_code: int, detail=None) -> HTMLResponse:
    """What a print tab shows instead of a JSON error: an Arabic message (the server's own when it
    wrote one in Arabic)."""
    message = PRINT_ERRORS.get(status_code, "تعذر تجهيز المستند للطباعة. حاول مرة أخرى.")
    if isinstance(detail, str) and any("\u0600" <= c <= "\u06ff" for c in detail):
        message = detail
    page = (f'<!DOCTYPE html><html dir="rtl" lang="ar"><head><meta charset="utf-8"><title>تعذرت الطباعة</title></head>'
            f'<body style="font-family:Tahoma,sans-serif;background:#f6f3f0;color:#1d1b1a;display:flex;justify-content:center;'
            f'padding:48px 16px"><div style="max-width:480px;background:#fff;border:1px solid #e9e3de;border-radius:12px;padding:24px">'
            f'<h1 style="font-size:18px;margin:0 0 12px">تعذرت الطباعة</h1><p style="margin:0;line-height:1.8">{h(message)}</p>'
            f'</div></body></html>')
    return HTMLResponse(page, status_code=status_code)


class PrintRoute(APIRoute):
    """A document route: a browser tab (Accept: text/html) gets errors as an Arabic page, never the
    API's JSON; API clients keep the JSON errors."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def route(request: Request) -> Response:
            try:
                return await handler(request)
            except (HTTPException, RequestValidationError) as exc:
                if "text/html" not in request.headers.get("accept", ""):
                    raise
                if isinstance(exc, RequestValidationError):
                    return error_page(422)
                return error_page(exc.status_code, exc.detail)

        return route


router = APIRouter(prefix="/print", tags=["print"], route_class=PrintRoute)

# A PDF's paper: "A4" (the default) or a receipt roll ("80mm"); the workspace's setting when not given.
PaperSize = Annotated[str | None, Query(max_length=16, pattern=r"^[A-Za-z0-9]+$")]


def sees_every_branch(user) -> bool:
    """Who prints any branch's documents: a manager, `supervise`, or `reports:finance` (accountants
    answer for the company's figures), as in the reports (reporting/scope.py)."""
    from app.platform.permissions.access import can

    return bool(user.is_manager or can(user, "supervise") or can(user, "reports:finance"))


async def guard(db, user, perms: tuple[str, ...], branches=(), message: str = PRINT_ERRORS[403]) -> None:
    """The print user holds one of `perms` and reaches one of the document's `branches` (none named:
    a document of the company)."""
    from sqlalchemy import select

    from app.platform.auth.models.user import user_warehouses
    from app.platform.permissions.access import can

    if not can(user, *perms):
        raise HTTPException(status_code=403, detail=message)
    wanted = [b for b in branches if b]
    if not wanted or sees_every_branch(user):
        return
    mine = await db.scalar(select(user_warehouses.c.warehouse_id).where(
        user_warehouses.c.user_id == user.id, user_warehouses.c.warehouse_id.in_(wanted)).limit(1))
    if mine is None:
        raise HTTPException(status_code=403, detail="ليس لديك صلاحية الوصول إلى هذا الفرع")


def not_found(what: str = "المستند") -> HTTPException:
    return HTTPException(status_code=404, detail=f"{what} غير موجود")


def as_uuid(value) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value)) if value else None
    except ValueError:
        return None


async def get_settings(db):
    import json as _json
    from sqlalchemy import text
    rows = await db.execute(text("SELECT key, value FROM store_settings WHERE tenant_id = :tid"), {"tid": bound_tenant_id()})
    out = {}
    for r in rows.fetchall():
        try:
            out[r.key] = _json.loads(r.value) if r.value and r.value.startswith(('[', '{')) else r.value
        except Exception:
            out[r.key] = r.value
    out["store_name"] = await shop_name(db, out.get("store_name"))
    return out


def ar_num(n, decimals=2):
    """A number on an Arabic document, in Latin digits as everywhere else in the app."""
    try:
        return f'{float(n):,.{decimals}f}'
    except (TypeError, ValueError):
        return str(n)


def ar_egp(n, decimals=2):
    return f'{ar_num(n, decimals)} ج.م'


def ar_qty(n):
    """A quantity as it was sold: up to the three decimals stock keeps (1.25 kg), none for whole ones."""
    n = float(n)
    decimals = next((d for d in range(3) if round(n, d) == round(n, 3)), 3)
    return ar_num(n, decimals)


def _local(v) -> datetime:
    """A moment on the shop's clock (the database keeps UTC); a plain date stays as it is."""
    dt = datetime.fromisoformat(str(v))
    return dt.astimezone(clock.TZ) if dt.tzinfo else dt


def fmt_date(v):
    try:
        return _local(v).strftime('%d / %m / %Y')
    except Exception:
        return str(v) if v else ''


def fmt_dt(v):
    try:
        return _local(v).strftime('%d/%m/%Y  %I:%M %p').replace('AM', 'ص').replace('PM', 'م')
    except Exception:
        return str(v) if v else ''


def css():
    return """
<style>
*{margin:0;padding:0;box-sizing:border-box}
html,body{background:#e8e8e8;font-family:'Segoe UI',Tahoma,sans-serif;direction:rtl;color:#111;font-size:13px}

.sheet{width:210mm;min-height:297mm;margin:6mm auto;background:#fff;box-shadow:0 2px 12px rgba(0,0,0,.15);display:flex;flex-direction:column}

.top-band{padding:12px 18px;display:flex;justify-content:space-between;align-items:center;border-bottom:2px solid #111}
.brand{display:flex;align-items:center;gap:10px}
.brand-logo{width:44px;height:44px;object-fit:contain;flex-shrink:0}
.brand-initials{width:44px;height:44px;background:#111;display:flex;align-items:center;justify-content:center;font-size:18px;font-weight:900;color:#fff;flex-shrink:0}
.brand-text .co-name{font-size:16px;font-weight:900;color:#111;line-height:1.2}
.brand-text .co-sub{font-size:11px;color:#666;margin-top:1px}
.doc-id{text-align:left}
.doc-id .doc-type{font-size:10px;font-weight:700;color:#666;letter-spacing:1.5px;text-transform:uppercase;margin-bottom:2px}
.doc-id .doc-num{font-size:20px;font-weight:900;color:#111}
.doc-id .doc-date{font-size:11px;color:#666;margin-top:1px}
.ribbon{height:2px;background:#111}

.body{padding:14px 18px;flex:1;display:flex;flex-direction:column}

.parties{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:12px}
.party-card{padding:8px 12px;border:1px solid #ccc}
.party-card.buyer{border-right:2px solid #111}
.party-label{font-size:9px;font-weight:700;color:#999;text-transform:uppercase;letter-spacing:1px;margin-bottom:3px}
.party-name{font-size:13px;font-weight:800;color:#111}
.party-detail{font-size:11px;color:#555;margin-top:2px;line-height:1.4}

.meta-row{display:flex;gap:0;margin-bottom:12px;border:1px solid #ccc}
.meta-cell{flex:1;padding:6px 10px;border-left:1px solid #ccc}
.meta-cell:last-child{border-left:none}
.meta-cell .m-lbl{font-size:9px;font-weight:700;color:#999;text-transform:uppercase;letter-spacing:.8px;margin-bottom:2px}
.meta-cell .m-val{font-size:12px;font-weight:700;color:#111}

.badge{display:inline-block;padding:2px 6px;font-size:10px;font-weight:700;border:1px solid currentColor}
.b-green{color:#166534;border-color:#166534}
.b-yellow{color:#854d0e;border-color:#854d0e}
.b-red{color:#991b1b;border-color:#991b1b}
.b-blue{color:#1e40af;border-color:#1e40af}

.tbl-label{font-size:10px;font-weight:700;color:#666;text-transform:uppercase;letter-spacing:.8px;margin-bottom:5px}
table{width:100%;border-collapse:collapse;border:1px solid #ccc;table-layout:auto}
thead tr{background:#111}
thead th{padding:7px 9px;color:#fff;font-size:11px;font-weight:700;text-align:right;white-space:nowrap}
thead th:last-child{text-align:left}
tbody tr{border-bottom:1px solid #e8e8e8}
tbody tr:last-child{border-bottom:none}
tbody tr:nth-child(even){background:#f9f9f9}
tbody td{padding:7px 9px;font-size:12px;vertical-align:middle}
tbody td:last-child{text-align:left;font-weight:700;white-space:nowrap}
.td-name{font-weight:600;color:#111;word-break:break-word}
.td-sub{font-size:10px;color:#999;margin-top:1px}
.col-num{width:24px;text-align:center!important;color:#999;font-size:11px}
.col-price,.col-qty,.col-unit,.col-total{white-space:nowrap;width:1%}

.totals-section{display:flex;justify-content:flex-end;margin-top:12px}
.totals-box{min-width:220px;border:1px solid #ccc}
.t-line{display:flex;justify-content:space-between;padding:5px 12px;border-bottom:1px solid #e8e8e8;font-size:12px}
.t-line:last-child{border-bottom:none}
.t-lbl{color:#555}
.t-val{font-weight:700;color:#111;white-space:nowrap}
.t-val.neg{color:#991b1b}
.t-grand{padding:10px 14px;background:#111;display:flex;justify-content:space-between;align-items:center}
.t-grand .t-lbl{color:rgba(255,255,255,.7);font-size:12px;font-weight:600}
.t-grand .t-val{color:#fff;font-size:17px;font-weight:900}

.notes-box{margin-top:12px;padding:8px 12px;border-right:2px solid #111;background:#f9f9f9}
.notes-box .n-lbl{font-size:10px;font-weight:700;color:#111;margin-bottom:3px}
.notes-box .n-txt{font-size:12px;color:#333;line-height:1.5}
.note-section{font-size:11px;color:#555;margin-bottom:8px;line-height:1.6}

.doc-footer{border-top:2px solid #111;padding:12px 18px;display:grid;grid-template-columns:1fr auto 1fr;align-items:end;gap:12px;background:#f9f9f9}
.sig{text-align:center}
.sig .sig-name{font-size:11px;font-weight:700;color:#333;margin-bottom:26px}
.sig .sig-line{border-top:1px solid #999;padding-top:5px;font-size:10px;color:#999}
.footer-mid{text-align:center}
.stamp-circle{width:56px;height:56px;border-radius:50%;border:1px dashed #ccc;display:flex;align-items:center;justify-content:center;margin:0 auto 5px;font-size:9px;color:#ccc}
.footer-meta{font-size:10px;color:#999;line-height:1.7;margin-top:2px}

.signatures{display:grid;grid-template-columns:1fr 1fr 1fr;gap:10px;margin-top:auto;padding-top:12px;border-top:1px solid #ccc}
.signature-item{text-align:center}
.signature-item .label{font-size:9px;font-weight:700;color:#999;text-transform:uppercase;letter-spacing:.5px;margin-bottom:4px}
.signature-line{height:36px;border-bottom:1px solid #111;margin-bottom:4px}
.signature-item .name{font-size:11px;font-weight:700}

.sale-footer-info{font-size:11px;color:#888;margin-top:10px;line-height:1.8}

@media print{
  *{-webkit-print-color-adjust:exact;print-color-adjust:exact}
  html,body{background:white}
  .sheet{margin:0;box-shadow:none;width:100%;min-height:unset;display:block}
  .no-print{display:none!important}
  tr{page-break-inside:avoid;break-inside:avoid}
  thead{display:table-header-group}
  .parties,.meta-row,.doc-footer,.totals-section{page-break-inside:avoid;break-inside:avoid}
  @page{margin:8mm 6mm;size:A4}
}
</style>"""


def pdf_css(paper_size="A4"):
    is_a4 = paper_size and paper_size.upper() == "A4"
    w = "210mm" if is_a4 else "80mm"
    css_ = css()
    css_ = css_.replace("width:210mm", f"width:{w}")
    if not is_a4:
        css_ = css_.replace(".sheet{", ".sheet{margin:0 auto;padding:0;min-height:auto;box-shadow:none;")
        css_ = css_.replace(
            "html,body{background:#e8e8e8;font-family:'Segoe UI',Tahoma,sans-serif;direction:rtl;color:#111;font-size:11px}",
            "html,body{background:#fff;font-family:'Segoe UI',Tahoma,sans-serif;direction:rtl;color:#111;font-size:10px}"
        )
    return css_


def wrap(body, title="مستند"):
    """`title` is plain text (escaped here)."""
    return f"""<!DOCTYPE html><html dir="rtl" lang="ar"><head><meta charset="utf-8"><title>{h(title)}</title>{css()}</head><body><div class="sheet">{body}</div></body></html>"""


def _css_string(value: str) -> str:
    """Text safe inside a CSS string ("..."): no quote, backslash, angle bracket or line break can end
    it or the <style> element."""
    return "".join(c for c in str(value) if c not in '"\\<>\n\r')


def wrap_pdf(body, title="مستند", paper_size="A4", company_name="", doc_number="", footer_html=""):
    extra = ""
    if footer_html:
        extra = f"""@page{{@bottom-left{{content:"{_css_string(footer_html)}";font-size:7px;color:#999;font-family:'Segoe UI',Tahoma,sans-serif}}}}"""
    return f"""<!DOCTYPE html><html dir="rtl" lang="ar"><head><meta charset="utf-8"><title>{h(title)}</title>{pdf_css(paper_size)}<style>{extra}</style></head><body><div class="sheet">{body}</div></body></html>"""


# Hosts a PDF may load images or styles from (https only). Anything else, above all file:// and
# addresses inside the server's network, is refused: a document built from what users typed (a
# customer's name, a product's) must not be able to read the server's files or reach its network.
PDF_ASSET_HOSTS = ("allmizan.live",)


def _pdf_asset_allowed(url: str) -> bool:
    from urllib.parse import urlsplit

    if url.startswith("data:"):
        return True
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and any(host == h or host.endswith("." + h) for h in PDF_ASSET_HOSTS)


def pdf_url_fetcher():
    """WeasyPrint's fetcher, limited to data: URIs and Mizan's own https hosts, without redirects."""
    from weasyprint.urls import URLFetcher

    class _Fetcher(URLFetcher):
        def fetch(self, url, headers=None):
            if not _pdf_asset_allowed(url):
                raise ValueError(f"PDF resource refused: {url[:80]}")
            return super().fetch(url, headers)

    return _Fetcher(timeout=5, allowed_protocols=("data", "https"), allow_redirects=False)


async def html_to_pdf(html: str, zoom: float = 1.0) -> bytes:
    import asyncio
    loop = asyncio.get_running_loop()
    from weasyprint import HTML

    from app.platform.printing.sheet import on_one_page

    def draw() -> bytes:
        document = HTML(string=html, url_fetcher=pdf_url_fetcher()).render()
        # What the page's own script does in a browser: a sheet that fits one page is laid out for it.
        if len(document.pages) == 1 and (short := on_one_page(html)):
            document = HTML(string=short, url_fetcher=pdf_url_fetcher()).render()
        return document.write_pdf(zoom=zoom)

    return await loop.run_in_executor(None, draw)


async def get_paper_size(db, override: str = None) -> str:
    if override:
        return override
    try:
        settings_ = await get_settings(db)
        return settings_.get("paper_size", "A4")
    except (ValueError, AttributeError):
        return "A4"


def store_of(s: dict) -> dict:
    """The store's details a document's header and footer print, from the workspace's settings."""
    return {"name": s.get("store_name", ""), "address": s.get("store_address", ""), "phone": s.get("store_phone", ""),
            "logo_url": s.get("logo_url", ""), "contacts": s.get("contact_phones") or []}


def top_band(store, doc_type_label, doc_number, date_str):
    """The document's header. Every argument is plain text (escaped here)."""
    store = store or {}
    logo = store.get('logo_url', '')
    logo_html = f'<img class="brand-logo" src="{h(logo)}" alt=""/>' if logo else f'<div class="brand-initials">{h((store.get("name") or "").strip()[:1])}</div>'
    co_name = h(store.get('name') or '')
    co_sub = h(store.get('address') or '')
    return (f'<div class="top-band"><div class="brand">{logo_html}<div class="brand-text"><div class="co-name">{co_name}</div>'
            f'<div class="co-sub">{co_sub}</div></div></div><div class="doc-id"><div class="doc-type">{h(doc_type_label)}</div>'
            f'<div class="doc-num">{h(doc_number)}</div><div class="doc-date">{h(date_str)}</div></div></div><div class="ribbon"></div>')


def _extract_body(html_response) -> str:
    body = html_response.body if hasattr(html_response, 'body') else str(html_response)
    if isinstance(body, bytes):
        body = body.decode()
    start = body.find('<div class="sheet">')
    end = body.find('</div></body></html>')
    if start >= 0 and end >= 0:
        return body[start + len('<div class="sheet">'):end]
    return body


def _extract_meta(html_response) -> tuple:
    company = ""
    doc_num = ""
    body = html_response.body if hasattr(html_response, 'body') else str(html_response)
    if isinstance(body, bytes):
        body = body.decode()
    import re
    m = re.search(r'<div class="co-name">([^<]+)</div>', body)
    if m:
        company = html.unescape(m.group(1))
    m2 = re.search(r'<div class="doc-num">([^<]*)</div>', body)
    if m2:
        doc_num = html.unescape(m2.group(1).strip())
    return company, doc_num


async def _make_pdf(html_response, title: str, filename: str, db, paper_size_override: str = None) -> Response:
    body = _extract_body(html_response)
    company, doc_num = _extract_meta(html_response)
    ps = await get_paper_size(db, paper_size_override)
    invoice_footer = f"{company} | {title} | {doc_num}"
    html = wrap_pdf(body, title, ps, company, doc_num, invoice_footer)
    from app.platform.printing.fallback import pdf_or_page

    content, media, ext = await pdf_or_page(html, zoom=1.0 if ps.upper() == "A4" else 2.0)
    if ext != "pdf":
        filename = filename.rsplit(".", 1)[0] + ".html"
    import re

    filename = re.sub(r"[^A-Za-z0-9._-]", "_", filename)  # a document number from the URL can't break the header
    return Response(content=content, media_type=media,
                    headers={"Content-Disposition": f'inline; filename="{filename}"'})


# Import sub-modules to register endpoints on the shared router
from . import receipt  # noqa: F401
from . import dispatch  # noqa: F401
from . import purchase  # noqa: F401
from . import archive  # noqa: F401
from . import inventory  # noqa: F401
from . import shift  # noqa: F401
from app.platform.tenancy.context import bound_tenant_id
from app.platform.settings.shop_name import shop_name
from app.platform.tenancy import clock
