"""A shop's addresses on its own host (ADR-021 D11, PLAN M1-09a).

On a per-workspace host (PUBLIC_SITE_HOST's pattern, `<slug>-c.allmizan.live`) the site's pages are
at clean addresses, the default language unprefixed and every other one under its code:

    /                 the home page            /en            the home page in English
    /about            a page                   /en/about      the page in English
    /product/<slug>   a product                /en/product/<slug>

The routes still serve the shapes they always had (`/site/<slug>/…`, `?lang=`), which stay the
addresses on a literal host (one host for many workspaces, development). Here:
- `internal()` turns a clean address a visitor asked for into the route's own shape (the website
  API does this before routing, `website_api/site_addresses.py`);
- `clean()` turns an old shape into the clean address, for the 301 a visitor or a search engine
  gets, and for the redirects the routes answer with (a route's `Location` passes through it);
- `Addresses` builds this site's links in either shape, for the renderers.

A language prefix is one of `LANGUAGES`, so a page can't take one of those as its address
(`RESERVED`, `site/service.check_slug`). Paths that are not pages (runtime files, uploads,
robots.txt, the sitemap) are never rewritten.

Every address built here is percent-encoded (an Arabic product address, a `?` or a line break in a
path) and starts with exactly one `/`: a redirect to `//other.example` would leave the site.
"""
from __future__ import annotations

import string
from dataclasses import dataclass
from urllib.parse import quote

# The languages the platform names (assemble.LANGUAGE_NAMES): a first path segment that is one of
# these is a language, never a page.
LANGUAGES = ("ar", "en", "fr", "it", "de", "es", "tr")
# What a page can't be called: a language, and the first segments the server keeps for itself
# (deploy/server/asgi.py takes /api and /healthz, the routes' own shape /site).
RESERVED = frozenset({*LANGUAGES, "api", "healthz", "site"})
_NOT_PAGES = ("/_m/", "/uploads/", "/_dev/", "/studio-assets/", "/site/")
_NOT_PAGE_FILES = frozenset({"/robots.txt", "/sitemap.xml", "/favicon.ico", "/manifest.webmanifest", "/sw.js"})
_PREVIEW = "/_preview/"  # the editor's frames: their language stays in the query, so no frame is loaded twice
_FONTS = "/site/assets/fonts/"  # fonts.py, on every host; `assets` may also be a workspace's name
_PATH_SAFE = "/!$&'()*+,;=:@-._~"
_PRINTABLE = "".join(c for c in string.printable if c.isprintable() and c != " ")
# In the ASGI scope: the clean path the website API handed to a route in the route's own shape.
CLEAN = "mizan_clean"


def is_clean(request) -> bool:
    """Whether this request reached its route through a clean address (draw the links clean)."""
    return clean_path(request) is not None


def clean_path(request) -> str | None:
    """The clean path the visitor asked for (`/en/about`, percent-encoded), or None when the request
    came in the routes' own shape."""
    scope = getattr(request, "scope", None)
    path = scope.get(CLEAN) if isinstance(scope, dict) else None
    return path if isinstance(path, str) else None


def encoded(path: str) -> str:
    """A decoded path (ASGI's `scope["path"]`) as it is written in an address."""
    return quote(path, safe=_PATH_SAFE)


def split_language(path: str) -> tuple[str | None, str]:
    """(the language prefix or None, the rest of the path) of a clean path."""
    first, _, rest = path[1:].partition("/")
    return (first, "/" + rest) if first in LANGUAGES else (None, path)


def _without_lang(query: str) -> tuple[str | None, str]:
    """(the language a query asks for, the query without it), every other parameter as it was sent."""
    parts = query.split("&") if query else []
    asked = [p.partition("=")[2] for p in parts if p.partition("=")[0] == "lang"]
    kept = "&".join(p for p in parts if p.partition("=")[0] != "lang")
    # The last one, as a route reading `lang` would (starlette's query_params).
    return (asked[-1] if asked else None), quote(kept, safe=_PRINTABLE, encoding="latin-1")


def is_page_address(path: str) -> bool:
    return path.startswith("/") and path not in _NOT_PAGE_FILES and not path.startswith(_NOT_PAGES)


def internal(path: str, query: str, slug: str) -> tuple[str, str] | None:
    """The route's own shape for a clean address on `slug`'s host: (`/site/<slug>/…`, query with
    `lang=`), or None for an address that is not a page. `path` is decoded, and so is the result."""
    if not is_page_address(path):
        return None
    if path.startswith(_PREVIEW):
        return f"/site/{slug}{path}", query
    lang, rest = split_language(path)
    _, kept = _without_lang(query)
    if lang:
        kept += ("&" if kept else "") + "lang=" + lang
    return f"/site/{slug}" + ("" if rest == "/" else rest), kept


def clean(path: str, query: str, slug: str) -> str | None:
    """The clean address for an old shape on `slug`'s host, or None when it already is one:
    `/site/<slug>/…` loses its prefix and `?lang=<code>` becomes `/<code>/…` (dropped when it is
    not a language the platform names). Everything else in the query stays as it was. `path` is
    percent-encoded (`encoded`)."""
    prefix = f"/site/{slug}"
    asked, kept = _without_lang(query)
    if path.startswith((_FONTS, _PREVIEW)):
        return None
    if path == prefix or path.startswith(prefix + "/"):
        rest = path[len(prefix):]
    elif is_page_address(path) and asked is not None:
        rest = path
    else:
        return None
    current, rest = split_language("/" + rest.lstrip("/"))
    rest = "/" + rest.lstrip("/")
    lang = asked if asked in LANGUAGES else current
    return (f"/{lang}" + ("" if rest == "/" else rest) if lang else rest) + (f"?{kept}" if kept else "")


def clean_location(location: str, slug: str) -> str:
    """A route's redirect target on `slug`'s host, as the clean address when it is an old shape."""
    if not location.startswith("/") or location.startswith("//"):
        return location
    target, hash_mark, fragment = location.partition("#")
    path, _, query = target.partition("?")
    moved = clean(path, query, slug)
    return (target if moved is None else moved) + hash_mark + fragment


@dataclass(frozen=True)
class Addresses:
    """This site's links in one of its two shapes. `prefixed`: the clean addresses of a
    per-workspace host; otherwise the routes' own shape under `/site/<slug>` with `?lang=`."""
    slug: str
    default: str = "ar"
    prefixed: bool = False

    @property
    def root(self) -> str:
        """What goes before a page's own path: nothing on a shop's own host."""
        return "" if self.prefixed else f"/site/{self.slug}"

    def page(self, path: str, lang: str | None = None) -> str:
        """`path` (`/`, `/about`, `/product/x`) of this site in `lang`."""
        path = path if path.startswith("/") else "/" + path
        other = lang if lang and lang != self.default else None
        if self.prefixed:
            return path if other is None else f"/{other}" + ("" if path == "/" else path)
        out = (self.root + ("" if path == "/" else path)) or "/"
        return out if other is None else out + ("&" if "?" in out else "?") + "lang=" + quote(other, safe="")

    def link_base(self, lang: str | None) -> str:
        """The base the schema-1 renderer puts before a root-relative link of a page in `lang`
        (it adds ?lang= itself unless `prefixed`)."""
        other = lang if lang and lang != self.default else None
        return (f"/{other}" if other else "") if self.prefixed else self.root
