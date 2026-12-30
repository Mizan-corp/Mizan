"""Mizan Website API: plans, self-serve signup, the developer portal (ADR-007) and the website's
cookieless visit counters (ADR-016)."""
from app.factory import create_app
from app.platform.site.fonts import fonts_router
from website_api.site_addresses import SiteAddresses
from website_api.routers import (analytics, branding, dev_sections, developers, public_accounts, public_cart, public_forms,
                                 public_pages, public_requests, public_robots, public_runtime, public_sitemap, public_track,
                                 signup, uploads)
from website_api.limits import ShopClosed, TooMany, shop_closed_page, too_many_page
from website_api.plain import NothingHere, nothing_here_page
from website_api.site_closed import SiteClosed, site_closed_page
from website_api import preview, tryout

app = create_app(
    title="Mizan Website API",
    routers=[signup.router, signup.assets_router, developers.router, fonts_router, tryout.router, preview.router, public_pages.router,
             public_cart.router, public_accounts.router, public_forms.router, public_requests.router,
             public_track.router, public_robots.router, public_sitemap.router, public_runtime.router, dev_sections.router,
             branding.router, uploads.router,
             analytics.router],
    # No blanket /uploads mount here: uploads.router serves only recorded
    # public site-asset kinds, so business documents (po_invoice) and
    # unrecorded paths stay unreachable for anonymous visitors.
)
# A public form over its limit answers as a page of the site, never raw JSON (limits.py).
app.add_exception_handler(TooMany, too_many_page)
app.add_exception_handler(ShopClosed, shop_closed_page)
# An address with nothing on it is a page for a visitor too (plain.py).
app.add_exception_handler(NothingHere, nothing_here_page)
app.add_exception_handler(SiteClosed, site_closed_page)
# Shop sites answer search engines per site, by the owner's «يظهر في جوجل» (public_robots.py).
app.add_middleware(public_robots.SiteRobots)
# A shop's own host serves its pages at clean addresses (/about, /en/about; site_addresses.py).
app.add_middleware(SiteAddresses)
# The bar over a shop's site while its owner tries the new look (tryout.py).
app.add_middleware(tryout.TryOutBar)
