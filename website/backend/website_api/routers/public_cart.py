"""Visitor cart mutations: the POST side of the cart (Functions block family).

Same trust boundary as the visitor form endpoint (public_forms.py): the exact
host must match the configured PUBLIC_SITE_HOST, an enabled site_activation
row must exist for the exact (host, slug, page_path) triple, only the
activation host's own origin may submit, posts are rate-limited and
length-capped, a honeypot answers bots with a fake success, and every answer
is the same 303 back to the page - no oracle for unknown products, missing
carts or over-limit posts.

Cart identity is an opaque 256-bit token in an HttpOnly SameSite=Lax cookie
scoped to the mounted site path; the database stores only its SHA-256 hash.
Posts carry a product id and a quantity, never a price: each product is
re-validated through the inventory storefront's consent-checked route reader
(read_route_item), so a product is purchasable exactly when it is exposable
on a public product route. Pricing happens at cart render and checkout, never
here.

Anonymous rate limit: a stricter fixed window than the page route, keyed per
(client IP, host, slug). In-memory, so per-instance on serverless; it blunts
abuse, it is not a global quota.
"""
import hashlib
import json
import re
import secrets
import time
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.framework.activation import get_active_modules
from app.framework.storefront_runtime import SourceContext, SourceUnavailable
from app.platform.tenancy.context import bind_tenant, current_tenant_id

from .public_pages import _SLUG_RE, _activation, _configured_host, _not_found, _public_host

router = APIRouter(tags=["Public site cart"])

_CART_RATE_WINDOW_SECONDS = 60
_CART_RATE_MAX_REQUESTS = 20
_cart_hits: dict[str, list[float]] = {}

# A cart post is a product id plus a small integer: well under 1 KB. The bound
# is enforced on the declared length before the body is read at all, then on
# the streamed bytes themselves.
_MAX_BODY_BYTES = 4096

# Server-side caps: one cart holds at most this many distinct products and a
# line never exceeds this quantity. Beyond them the post is dropped with the
# same redirect a real mutation gets.
_MAX_ITEMS = 50
_MAX_QTY = 999

# The cookie value is secrets.token_urlsafe(32): exactly 43 base64url chars.
# Anything else in the cookie is ignored, never used in a query.
_CART_COOKIE = "mizan_cart"
_CART_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")
_CART_COOKIE_MAX_AGE = 30 * 24 * 60 * 60

_POST_KEYS = {"product", "qty"}


def _cart_rate_ok(key: str) -> bool:
    now = time.monotonic()
    hits = [t for t in _cart_hits.get(key, []) if now - t < _CART_RATE_WINDOW_SECONDS]
    if len(hits) >= _CART_RATE_MAX_REQUESTS:
        _cart_hits[key] = hits
        return False
    hits.append(now)
    _cart_hits[key] = hits
    return True


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


async def _mutate(slug: str, page_path: str, mode: str, request: Request,
                  db: AsyncSession) -> RedirectResponse:
    host = _public_host(request)
    configured = _configured_host()
    if host is None or configured is None or host != configured:
        raise _not_found()
    if not _SLUG_RE.fullmatch(slug) or not _SLUG_RE.fullmatch(page_path):
        raise _not_found()
    # Same cross-site POST boundary as the form endpoint: only the activation
    # host's own origin may submit; an absent Origin still faces the rate
    # limit, honeypot and validation below.
    origin = request.headers.get("origin")
    if origin is not None and origin.strip().lower() not in (
            f"https://{configured}", f"http://{configured}"):
        raise _not_found()
    length = request.headers.get("content-length")
    if length is not None:
        try:
            if int(length) > _MAX_BODY_BYTES:
                raise _not_found()
        except ValueError:
            raise _not_found() from None
    client = request.client.host if request.client else "unknown"
    if not _cart_rate_ok(f"{client}:{host}:{slug}"):
        raise _not_found()

    lang = request.query_params.get("lang")
    lang_suffix = ""
    if isinstance(lang, str) and _SLUG_RE.fullmatch(lang):
        lang_suffix = f"?lang={lang}"
    back = RedirectResponse(f"/site/{slug}/{page_path}{lang_suffix}", status_code=303)

    received = bytearray()
    async for chunk in request.stream():
        received.extend(chunk)
        if len(received) > _MAX_BODY_BYTES:
            raise _not_found()
    request._body = bytes(received)
    try:
        posted = await request.form()
    except Exception:
        return back
    if posted.get("website"):
        return back

    # Duplicated keys are not a browser form's doing: refuse rather than guess.
    keys = [k for k, _ in posted.multi_items() if k != "website"]
    if len(set(keys)) != len(keys) or not set(keys) <= _POST_KEYS or "product" not in keys:
        raise HTTPException(400, "Invalid cart submission")
    product = posted.get("product")
    qty_raw = posted.get("qty")
    if not isinstance(product, str) or (qty_raw is not None and not isinstance(qty_raw, str)):
        raise HTTPException(400, "Invalid cart submission")
    try:
        product_id = str(uuid.UUID(product))
    except (ValueError, TypeError):
        raise HTTPException(400, "Invalid cart submission") from None
    if product_id != product:
        raise HTTPException(400, "Invalid cart submission")
    if qty_raw is None or qty_raw == "":
        qty = 1 if mode == "add" else None
    else:
        try:
            qty = int(qty_raw, 10)
        except ValueError:
            raise HTTPException(400, "Invalid cart submission") from None
    if qty is None or qty < 0 or qty > _MAX_QTY or (mode == "add" and qty == 0):
        raise HTTPException(400, "Invalid cart submission")

    row = await _activation(db, host, slug, page_path)
    if row is None or row.tstatus != "active":
        raise _not_found()

    try:
        await bind_tenant(db, row.tid)
        # Purchasable == exposable on a public product route: the same
        # consent-checked reader the /p/<id> page render uses, under the
        # public audience. Unavailable and unconsented look identical.
        ctx = SourceContext(row.tid, "en", frozenset(await get_active_modules(db)),
                            audience="public", route_item=product_id)
        from app.activities.general.modules.inventory.storefront import cards as inventory_cards
        try:
            item = await inventory_cards.read_route_item(db, ctx, product_id, ("name",))
        except SourceUnavailable:
            item = None
        if item is None:
            return back

        token = request.cookies.get(_CART_COOKIE)
        if not isinstance(token, str) or not _CART_TOKEN_RE.fullmatch(token):
            token = None
        set_cookie = token is None
        if token is None:
            token = secrets.token_urlsafe(32)
        cart = None
        if not set_cookie:
            cart = (await db.execute(text(
                "SELECT id, items FROM site_carts"
                " WHERE token_hash = :h AND status = 'open'"
            ), {"h": _token_hash(token)})).first()

        items: list[dict] = []
        cart_id = None
        if cart is not None:
            cart_id = cart.id
            if isinstance(cart.items, list):
                items = [dict(i) for i in cart.items
                         if isinstance(i, dict) and isinstance(i.get("p"), str)
                         and isinstance(i.get("q"), int)]

        line = next((i for i in items if i["p"] == product_id), None)
        if mode == "add":
            if line is not None:
                line["q"] = min(line["q"] + qty, _MAX_QTY)
            elif len(items) < _MAX_ITEMS:
                items.append({"p": product_id, "q": qty})
            else:
                return back
        else:  # set: qty 0 removes the line
            if line is not None:
                if qty == 0:
                    items = [i for i in items if i["p"] != product_id]
                else:
                    line["q"] = qty
            elif qty > 0 and len(items) < _MAX_ITEMS:
                items.append({"p": product_id, "q": qty})
            elif qty > 0:
                return back

        if cart_id is None:
            if not items:
                return back
            await db.execute(text(
                "INSERT INTO site_carts (id, token_hash, items, updated_at)"
                " VALUES (:id, :h, CAST(:items AS jsonb), now())"
            ), {"id": uuid.uuid4(), "h": _token_hash(token), "items": json.dumps(items)})
        else:
            await db.execute(text(
                "UPDATE site_carts SET items = CAST(:items AS jsonb), updated_at = now()"
                " WHERE id = :id AND status = 'open'"
            ), {"id": cart_id, "items": json.dumps(items)})
        await db.commit()

        if set_cookie:
            back.set_cookie(_CART_COOKIE, token, max_age=_CART_COOKIE_MAX_AGE,
                            path=f"/site/{slug}", httponly=True, secure=True,
                            samesite="lax")
        return back
    finally:
        current_tenant_id.set(None)


@router.post("/cart/{slug}/{page_path}/add")
async def cart_add(slug: str, page_path: str, request: Request,
                   db: AsyncSession = Depends(get_db)):
    """Add a product to the visitor cart (default quantity 1)."""
    return await _mutate(slug, page_path, "add", request, db)


@router.post("/cart/{slug}/{page_path}/set")
async def cart_set(slug: str, page_path: str, request: Request,
                   db: AsyncSession = Depends(get_db)):
    """Set a cart line's exact quantity; 0 removes the line."""
    return await _mutate(slug, page_path, "set", request, db)
