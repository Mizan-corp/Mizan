"""Whether a cookie the APIs set is marked Secure: one rule for every cookie.

The session, CSRF, cart and shop-visitor cookies all decide Secure here, so a hop that reports the
wrong scheme can't strip Secure from one of them while the others keep it
(tests/test_cookie_secure.py scans every set_cookie). A `__Host-` cookie is always Secure, because
the browser refuses one without it.
"""
from app.core.config import settings


def is_https(request) -> bool:
    """The visitor's scheme was https. uvicorn's --proxy-headers sets the request's scheme from
    X-Forwarded-Proto when a trusted proxy (FORWARDED_ALLOW_IPS) sent it. A forwarded https from any
    other hop counts too: it can only make a cookie stricter."""
    url = getattr(request, "url", None)
    if url is not None and getattr(url, "scheme", "") == "https":
        return True
    headers = getattr(request, "headers", None)
    forwarded = headers.get("x-forwarded-proto", "") if headers is not None else ""
    return "https" in (forwarded or "").lower()


def secure_cookie(request) -> bool:
    """Mark the cookie Secure.

    COOKIE_SECURE=always (the cloud, deploy/server/compose.yaml) marks every cookie Secure: TLS ends
    at Cloudflare, so every visitor is on https whatever a hop behind it reports. "auto" (the
    default) follows is_https, so local development and on-site installs on a plain-http network
    keep working.
    """
    return settings.COOKIE_SECURE == "always" or is_https(request)
