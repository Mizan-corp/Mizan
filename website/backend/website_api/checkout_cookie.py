"""What a visitor typed into a checkout or a contact form (`FORM`) that was refused, kept in their own browser and
nowhere else.

The refusal's answer sets it as a cookie, and the page fills its form from it. Nothing of it is written on the
server before there is an order or a message. It is personal data, so:

- it lasts half an hour, and the answer that places the order or takes the message wipes it (`wipe`);
- the browser sends it with that page only (its path), never with the shop's other pages, its
  photos or the cart;
- no script can read it (HttpOnly).

It is a cookie rather than the browser's storage because the site's pages work without a script.
"""
import base64
import json
import zlib

from app.core.cookies import secure_cookie
from app.platform.site.addresses import LANGUAGES, encoded

NAME = "mizan_checkout"
FORM = "mizan_form"
MINUTES = 30
# What a browser takes for one cookie is 4,096 bytes with its name and attributes.
_MAX = 3700
_MAX_OPEN = 16384


def paths(slug: str, page_path: str, *, clean: bool, lang: str | None = None, home: bool = False) -> list[str]:
    """Where the checkout page answers (platform/site/addresses.py): on a shop's own host without a
    language and under `lang`; on a literal host, the one address of every language."""
    if not clean:
        return [encoded(f"/site/{slug}/{page_path}")]
    if home:
        return ["/"]
    return [encoded(f"{prefix}/{page_path}") for prefix in ("", *([f"/{lang}"] if lang in LANGUAGES else []))]


def _pack(fields: dict) -> str | None:
    raw = zlib.compress(json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode(), 9)
    value = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    return value if len(value) <= _MAX else None


def keep(response, request, fields: dict, where: list[str], name: str = NAME) -> None:
    """Set `fields` on `response`; the longest text is left out when they don't fit a cookie together."""
    fields = {k: v for k, v in fields.items() if v}
    while fields and (value := _pack(fields)) is None:
        fields.pop(max(fields, key=lambda k: len(fields[k])))
    if not fields:
        return
    for path in where:
        response.set_cookie(name, value, max_age=MINUTES * 60, path=path, httponly=True,
                            secure=secure_cookie(request), samesite="lax")


def wipe(response, request, slug: str, page_path: str, *, clean: bool, name: str = NAME) -> None:
    """Remove it from every address it may have been set for."""
    where = {p for lang in LANGUAGES for p in paths(slug, page_path, clean=clean, lang=lang)} | ({"/"} if clean else set())
    for path in sorted(where):
        response.delete_cookie(name, path=path, httponly=True, secure=secure_cookie(request), samesite="lax")


def read(request, limits: dict[str, int], name: str = NAME) -> dict:
    """The kept fields named in `limits`, each a text within its limit. {} for anything else: the value
    comes from the browser, and the form escapes it like any other."""
    value = (getattr(request, "cookies", None) or {}).get(name)
    if not isinstance(value, str) or not 0 < len(value) <= _MAX:
        return {}
    try:
        packed = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        fields = json.loads(zlib.decompressobj().decompress(packed, _MAX_OPEN))
    except (ValueError, zlib.error):
        return {}
    if not isinstance(fields, dict):
        return {}
    return {k: v for k, v in fields.items() if k in limits and isinstance(v, str) and 0 < len(v) <= limits[k]}
