"""The outside addresses a public page may link to (owner decision, 23 Dec 2026).

A published page's links stay on the site, with a short allow-list of places a shop sends its
customers: a WhatsApp chat, the shop on Google Maps, its Facebook page and its Instagram account,
always over https, plus tel: and mailto: links. Everything else off the site is still refused.

One rule, read everywhere it is enforced: the publish and make-public checks
(`service.synthetic_scope_violations`), the request-time check on the public site
(`website_api/routers/public_pages._urls_stay_on_host`), the Simple Studio's publish checklist
(which calls the publish check) and the renderer, which opens these links in a new tab with
rel="noopener noreferrer". The Studio's copy is `studio/outsideLinks.ts`.
"""
from __future__ import annotations

from urllib.parse import urlsplit

# Whole hosts: any path on them is allowed.
TRUSTED_HOSTS = frozenset({
    "wa.me", "api.whatsapp.com",                                      # WhatsApp
    "maps.google.com", "maps.app.goo.gl",                             # Google Maps
    "facebook.com", "www.facebook.com", "m.facebook.com", "fb.com", "www.fb.com",  # Facebook
    "instagram.com", "www.instagram.com",                             # Instagram
})
# Hosts allowed only under one path: Google Maps on google.com and its goo.gl short links.
TRUSTED_PATHS = {"google.com": "/maps", "www.google.com": "/maps", "goo.gl": "/maps"}


def _parts(value) -> tuple[str, str, str] | None:
    """(scheme, host, path) of an absolute address, or None when it is not one we can read."""
    if not isinstance(value, str) or not 0 < len(value) <= 2000:
        return None
    if any(ord(c) < 33 or ord(c) == 127 for c in value) or "\\" in value:
        return None
    try:
        u = urlsplit(value)
        host = (u.hostname or "").lower()
        if u.username is not None or u.password is not None:
            return None
        port = u.port
    except ValueError:
        return None
    if port not in (None, 443):
        return None
    return u.scheme.lower(), host, u.path


def trusted_web_link(value) -> bool:
    """An https address on one of the allowed hosts (WhatsApp, Google Maps, Facebook, Instagram)."""
    parts = _parts(value)
    if parts is None:
        return False
    scheme, host, path = parts
    if scheme != "https" or not host:
        return False
    if host in TRUSTED_HOSTS:
        return True
    prefix = TRUSTED_PATHS.get(host)
    return prefix is not None and (path == prefix or path.startswith(prefix + "/"))


def google_maps_link(value) -> bool:
    """A Google Maps address the shop copied (the map & hours section's button)."""
    if not trusted_web_link(value):
        return False
    host = urlsplit(value).hostname.lower()
    return host in ("maps.google.com", "maps.app.goo.gl") or host in TRUSTED_PATHS


def contact_link(value) -> bool:
    """A tel: or mailto: link with something after the colon and no authority part."""
    parts = _parts(value)
    if parts is None:
        return False
    scheme, host, path = parts
    return scheme in ("tel", "mailto") and bool(path) and not host and not value.split(":", 1)[1].startswith("//")


def allowed_outside(value) -> bool:
    """An address off the site that a public page may still carry."""
    return trusted_web_link(value) or contact_link(value)
