"""The fixed page a visitor gets when no site's own page can answer: nothing of a shop is read for it,
so it has no logo, colours or name, but on a closed site (site_closed.py). An address with nothing on it (`NothingHere`, registered in main.py)
and a page over its limit (limits.py)."""
from html import escape

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

_STYLE = (
    "*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;padding:24px;"
    "background:#f1f5f8;color:#1a1a1a;font:17px/1.7 system-ui,sans-serif;text-align:center}"
    "main{max-width:26rem;padding:40px 24px;border:1px dashed #8a949c;border-radius:14px;background:#fff}"
    "span{display:inline-grid;place-items:center;width:56px;height:56px;border-radius:50%;background:#e3eef4;color:#1f5673}"
    "h1{margin:12px 0 4px;font-size:24px;line-height:1.4;text-wrap:balance}p{margin:0;color:#5b6670;text-wrap:balance}"
    "a{display:inline-block;margin-top:20px;padding:9px 22px;border-radius:999px;background:#1f5673;color:#fff;"
    "font-weight:700;text-decoration:none}"
    "header{margin-bottom:20px;font-size:20px;font-weight:700;overflow-wrap:anywhere}"
    "img{display:block;max-width:180px;max-height:80px;margin:0 auto 8px;object-fit:contain}")
_ICON = ('<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"'
         ' stroke-linecap="round" aria-hidden="true">{}</svg>')
CLOCK = _ICON.format('<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>')
SEARCH = _ICON.format('<circle cx="11" cy="11" r="7"/><path d="m16.5 16.5 4 4"/>')

# An address nobody has, a site that isn't published and a site with no home page all say the same.
_NOTHING = {"en": ("There's no page at this address",
                   "The address may have changed, or the site isn't open yet. Ask the shop for its address."),
            "ar": ("مفيش صفحة على العنوان ده",
                   "ممكن يكون العنوان اتغيّر، أو الموقع لسه ما فتحش. اسأل المحل عن عنوانه.")}


class NothingHere(HTTPException):
    def __init__(self):
        super().__init__(404, "Not found")


def language(request: Request) -> str:
    """The page's language without reading the site: the address's own (?lang=en, /en/...), else the
    browser's first; Arabic otherwise."""
    asked = request.query_params.get("lang") or request.url.path.strip("/").split("/")[0]
    if asked in ("en", "ar"):
        return asked
    return "en" if request.headers.get("accept-language", "").lower().startswith("en") else "ar"


def plain_page(lang: str, icon: str, heading: str, line: str, button: str = "", shop: str = "", logo: str = "") -> str:
    """`shop` and `logo`: whose page it is, above the heading, and the name in the browser's tab too."""
    whose = (f'<img src="{escape(logo)}" alt="">' if logo else "") + (f'<div dir="auto">{escape(shop)}</div>' if shop else "")
    return (f'<!doctype html><html lang="{lang}" dir="{"ltr" if lang == "en" else "rtl"}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">'
            f"<title>{escape(f'{shop} · {heading}' if shop else heading)}</title><style>{_STYLE}</style></head>"
            f"<body><main>{f'<header>{whose}</header>' if whose else ''}<span>{icon}</span><h1>{escape(heading)}</h1><p>{escape(line)}</p>{button}</main></body></html>")


async def nothing_here_page(request: Request, exc: NothingHere):
    from .routers.public_pages import _HEADERS

    if "text/html" not in request.headers.get("accept", ""):
        return JSONResponse({"detail": exc.detail}, 404)  # a script or a file, not a visitor
    lang = language(request)
    return HTMLResponse(plain_page(lang, SEARCH, *_NOTHING[lang]), 404, headers=_HEADERS)
