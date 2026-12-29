"""Keys derived from SECRET_KEY, one per purpose (SYSTEM-REVIEW R17).

SECRET_KEY itself signs nothing. Each purpose below has its own 256-bit key, HKDF-SHA256 (RFC 5869)
of SECRET_KEY with the purpose's label as `info`, so what is made for one purpose (a session for one
API, an emailed code, a signed link, a licence) never verifies for another, and one derived key
reveals neither SECRET_KEY nor the other keys. A label never changes: changing it ends everything
made with it. Rotating SECRET_KEY changes every key at once.

Until LEGACY_UNTIL, what SECRET_KEY itself signed before these keys existed still verifies
(`legacy()`; nothing is signed with it any more), so nobody is signed out at the deploy. All of it
expires on its own: sessions after ACCESS_TOKEN_EXPIRE_MINUTES (8 hours), owners' codes after 15
minutes, signed links after 5. After LEGACY_UNTIL `legacy()` is None, and the fallbacks that call it
can be deleted.
"""
from __future__ import annotations

from datetime import UTC, datetime
from functools import lru_cache

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

# Sessions (JWT), one key per API audience.
ERP_SESSION = "mizan/jwt/erp/v1"            # system API (and the website and owner APIs' ERP routes)
ADMIN_SESSION = "mizan/jwt/admin/v1"        # admin API: platform staff signed in to the control plane
# v2: the httpOnly cookie only (E1-12). A v1 token was a bearer token kept in localStorage; one copied
# from there before the change must not work as the cookie.
OWNER_SESSION = "mizan/jwt/owner/v2"        # owner API: owner accounts
DEVELOPER_SESSION = "mizan/jwt/developer/v1"  # developer portal (website API)
PRINT_TOKEN = "mizan/jwt/print/v1"          # 60-second print tokens, which travel in URLs
ADMIN_STEP = "mizan/jwt/admin-step/v1"      # the admin sign-in's challenge between password and code (E1-12)
# Other secrets.
ADMIN_CSRF = "mizan/admin-csrf/v1"          # the admin panel's CSRF token, an HMAC of its session's id (E1-12)
ADMIN_TWO_STEP = "mizan/admin-two-step/v1"  # seals admins' authenticator keys (Fernet)
ADMIN_RECOVERY = "mizan/admin-recovery/v1"  # keyed hash of admins' recovery codes
OWNER_CSRF = "mizan/owner-csrf/v1"          # the owner panel's, the same way
OWNER_CODE = "mizan/owner-code/v1"          # keyed hash of the codes emailed to owners
SIGNED_LINK = "mizan/signed-link/v1/"       # + the link's purpose (app/framework/signed.py)
TILL_OFFER = "mizan/till-offer/v1"          # signs the prices a till may sell at offline (pos/offline.py)
TENANT_SECRETS = "mizan/tenant-secrets/v1"  # seals workspaces' secrets for other services (framework/tenant_secrets.py)
DEV_LICENCE = "mizan/dev-licence/v1"        # licences of stacks without LICENSE_SIGNING_KEY (never production)

LEGACY_UNTIL = datetime(2027, 2, 1, tzinfo=UTC)


def derive(label: str) -> bytes:
    """The 32-byte key for `label`."""
    from app.core.config import settings

    return _derive(settings.SECRET_KEY, label)


@lru_cache(maxsize=64)
def _derive(secret: str, label: str) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=label.encode()).derive(secret.encode())


def legacy(now: datetime | None = None) -> bytes | None:
    """SECRET_KEY as everything used it before, to verify (never to sign) until LEGACY_UNTIL."""
    from app.core.config import settings

    return settings.SECRET_KEY.encode() if (now or datetime.now(UTC)) < LEGACY_UNTIL else None
