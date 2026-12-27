"""Mizan Website API: plans, self-serve signup, the developer portal (ADR-007) and the website's
cookieless visit counters (ADR-016)."""
from app.factory import create_app
from app.platform.site.fonts import fonts_router
from website_api.site_addresses import SiteAddresses
from website_api.routers import (analytics, branding, dev_sections, developers, public_accounts, public_cart, public_forms,
                                 public_pages, public_requests, public_robots, public_runtime, public_sitemap, public_track,
                                 signup, uploads)

app = create_app(
    title="Mizan Website API",
    routers=[signup.router, signup.assets_router, developers.router, fonts_router, public_pages.router,
             public_cart.router, public_accounts.router, public_forms.router, public_requests.router,
             public_track.router, public_robots.router, public_sitemap.router, public_runtime.router, dev_sections.router,
             branding.router, uploads.router,
             analytics.router],
    # No blanket /uploads mount here: uploads.router serves only recorded
    # public site-asset kinds, so business documents (po_invoice) and
    # unrecorded paths stay unreachable for anonymous visitors.
)
# Shop sites answer search engines per site, by the owner's «يظهر في جوجل» (public_robots.py).
app.add_middleware(public_robots.SiteRobots)
# A shop's own host serves its pages at clean addresses (/about, /en/about; site_addresses.py).
app.add_middleware(SiteAddresses)
