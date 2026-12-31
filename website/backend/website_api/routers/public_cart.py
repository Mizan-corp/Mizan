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
(client IP, host, slug). Shared through site_rate_hits across instances, with a bounded database
counter and the in-memory counter below as the fail-open fallback.
"""
import hashlib
import json
import logging
import re
import secrets
import time
import uuid
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.client_ip import client_ip
from app.core.cookies import secure_cookie
from app.core.ratelimit import BoundedHits
from app.db.base import get_db
from app.framework.activation import get_active_modules
from app.framework.storefront_runtime import SourceContext, SourceUnavailable
from app.platform.settings import countries
from app.platform.settings.countries import phone as country_phone
from app.platform.messaging import queue
from app.platform.site import arrivals
from app.platform.tenancy.context import bind_tenant, current_tenant_id

from .. import ratelimit
from .. import cart_lines, checkout_cookie
from ..limits import ShopClosed, TooMany, until_next
from .public_accounts import _visitor
from .public_pages import (_SLUG_RE, _activation, _not_found, _public_host, _workspace_gate, _workspace_label,
                           wants_json)

router = APIRouter(tags=["Public site cart"])
logger = logging.getLogger("mizan.site.checkout")

_CART_RATE_WINDOW_SECONDS = 60
_CART_RATE_MAX_REQUESTS = 20
_cart_hits = BoundedHits()

# Checkout is the expensive write (it creates an order): a tighter window per
# (client IP, host, slug) and per cart token, on top of the cart limit above.
_CHECKOUT_RATE_MAX_REQUESTS = 5
_checkout_hits = BoundedHits()

# A cart post is a product id plus a small integer: well under 1 KB. The bound
# is enforced on the declared length before the body is read at all, then on
# the streamed bytes themselves.
_MAX_BODY_BYTES = 4096
# The checkout's: an address and notes at their full 1,000 letters each, in Arabic, are 6 bytes a
# letter once the browser encodes them.
_MAX_CHECKOUT_BYTES = 16384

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

_POST_KEYS = {"product", "qty", "go"}


def _cart_rate_ok(key: str) -> bool:
    now = time.monotonic()
    hits = [t for t in _cart_hits.get(key, []) if now - t < _CART_RATE_WINDOW_SECONDS]
    if len(hits) >= _CART_RATE_MAX_REQUESTS:
        _cart_hits[key] = hits
        return False
    hits.append(now)
    _cart_hits[key] = hits
    return True


def _checkout_rate_ok(key: str) -> bool:
    now = time.monotonic()
    hits = [t for t in _checkout_hits.get(key, []) if now - t < _CART_RATE_WINDOW_SECONDS]
    if len(hits) >= _CHECKOUT_RATE_MAX_REQUESTS:
        _checkout_hits[key] = hits
        return False
    hits.append(now)
    _checkout_hits[key] = hits
    return True


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


# The cart and the order it became, with that order's secret token (E1-01): the confirmation
# address carries the token, so it opens in any browser, not only the one holding the cart cookie.
_CART_WITH_ORDER = (
    "SELECT c.id, c.items, c.status, c.order_number, o.access_token FROM site_carts c"
    " LEFT JOIN storefront_orders o ON o.tenant_id = c.tenant_id AND o.order_number = c.order_number"
    " WHERE c.tenant_id = :tid")


_NAME_MAX = 128
_PHONE_MAX = 32
_TEXT_MAX = 1000
_DELIVERY_VALUE = re.compile(r"pickup|zone:[0-9a-f-]{36}")
# The refusals the checkout form answers next to a field or above it (render.py `_checkout_error`).
# `checkout_items` is a line the shop can't sell now (cart_lines.py): the form lists which and why.
CHECKOUT_REFUSALS = frozenset({"name", "phone", "address", "zone", "checkout_items", "empty", "busy"})


# May the shop message them about the order? Left blank it stays unanswered, and holds nothing back.
_ANSWERS = {"yes": True, "no": False}


def _draft(name: str, phone: str, address: str, notes: str, delivery, updates=None) -> dict:
    """The checkout's fields as the visitor sent them, each within its form limit."""
    out = {"name": name, "phone": phone[:_PHONE_MAX], "address": address, "notes": notes}
    if isinstance(delivery, str) and _DELIVERY_VALUE.fullmatch(delivery):
        out["delivery"] = delivery
    if updates in _ANSWERS:
        out["updates"] = updates
    return {k: v for k, v in out.items() if v}


async def _remember_answer(db: AsyncSession, order, agreed: bool) -> None:
    """The customer's answer to being messaged, with their order. A failure loses the answer, never the
    order; the log names the error only, as its text would carry the phone."""
    from app.platform.messaging import consent
    await db.flush()
    try:
        async with db.begin_nested():
            await consent.record(db, order.customer_phone, agreed, source="checkout", on=("website_order", order.id))
    except Exception as exc:  # noqa: BLE001
        logger.error("The answer about messages wasn't kept for order %s: %s", order.id, type(exc).__name__)


# What the checkout page may show again of what the visitor typed, each within its form limit.
DRAFT_LIMITS = {"name": _NAME_MAX, "phone": _PHONE_MAX, "address": _TEXT_MAX, "notes": _TEXT_MAX, "delivery": 41, "updates": 3}


async def _is_home(db: AsyncSession, tid, page_path: str) -> bool:
    """Whether the checkout sits on the home page, which answers on `/`."""
    await bind_tenant(db, tid)
    return bool(await db.scalar(text("SELECT is_home FROM site_pages WHERE tenant_id = :t AND slug = :s"),
                                {"t": tid, "s": page_path}))


async def _shop_of_cart(db: AsyncSession, host: str, slug: str, page_path: str, token: str | None):
    """The workspace whose site has this page switched off, for the visitor holding an open cart there;
    None for anyone else, so the address says nothing about a site that is off."""
    if token is None:
        return None
    await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
    try:
        return await db.scalar(text(
            "SELECT a.tenant_id FROM site_activation a JOIN site_carts c ON c.tenant_id = a.tenant_id"
            " WHERE a.host = :host AND a.slug = :s AND a.page_path = :p AND c.token_hash = :h AND c.status = 'open'"
        ), {"host": host, "s": slug, "p": page_path, "h": _token_hash(token)})
    finally:
        await db.execute(text("SELECT set_config('app.bypass', 'off', true)"))


async def _lower(db: AsyncSession, tid, token: str, most: dict[str, int]) -> None:
    """Leave at most so many of each product in the visitor's open cart, and take out a product left with 0.
    A quantity never goes up. The cart is held meanwhile, so a double press changes nothing more."""
    await bind_tenant(db, tid)
    cart = (await db.execute(text(
        "SELECT id, items FROM site_carts WHERE tenant_id = :t AND token_hash = :h AND status = 'open' FOR UPDATE"
    ), {"t": tid, "h": _token_hash(token)})).first()
    if cart is not None:
        items = [{**line, "q": min(int(line["q"]), most.get(line["p"], int(line["q"])))} for line in cart.items]
        await db.execute(text("UPDATE site_carts SET items = CAST(:items AS jsonb), updated_at = now() WHERE tenant_id = :t AND id = :id"),
                         {"items": json.dumps([line for line in items if line["q"] > 0]), "t": tid, "id": cart.id})
    await db.commit()


def _ordered(cart) -> str:
    """The confirmation's query for a converted cart: its order's code, and its token when known."""
    token = getattr(cart, "access_token", None)
    return f"ordered={cart.order_number}" + (f"&t={token}" if isinstance(token, str) and token else "")


async def _record_target(db: AsyncSession, slug: str, page_path: str, tenant_id,
                        product_id: str | None) -> str:
    """Where a cart action on a product page should land: the record's own address.

    The bare product template has no record behind it, so a visitor sent there
    sees an empty product card - after a refused add that reads as a broken shop,
    and after an accepted one it hides the product they just added. The canonical
    /product/<slug> address is used because the page-scoped /product/p/<id> form
    answers with a redirect of its own, and a redirect target cannot carry a
    reason code. Anything that stops the slug resolving keeps the plain page: a
    nicety here must never turn a cart action into an error.
    """
    plain = f"/site/{slug}/{page_path}"
    if not product_id:
        return plain
    try:
        from app.platform.site.storefront.registry import public_slug_for_item

        ctx = SourceContext(tenant_id, "en", frozenset(await get_active_modules(db)),
                            audience="public")
        canonical = await public_slug_for_item(db)(ctx, product_id)
        if isinstance(canonical, str) and canonical:
            return f"/site/{slug}/product/{canonical}"
    except Exception:  # pragma: no cover - the plain page is always a safe answer
        return plain
    return plain


async def _refused(slug: str, page_path: str, lang_suffix: str, *, db: AsyncSession,
                    tenant_id, product_id: str | None = None, reason: str = "stock") -> RedirectResponse:
    """Send the visitor back to the page with the reason code the render reads.

    The code is one this router chose; the render turns it into fixed copy, so
    a visitor can never put text of their own on the page through it.

    A refused add on a product template goes back to that product's own address,
    not to the bare template: landing on /product with no record left the
    shopper staring at an empty product card with an error under it, which reads
    as a broken shop rather than a refusal. The address is the canonical
    /product/<slug> shape, because the page-scoped /product/p/<id> form answers
    with a redirect of its own and a redirect target cannot carry the reason
    code. Anything that stops the slug resolving falls back to the plain page:
    a nicety here must never turn a refusal into an error.
    """
    # Only a product page has a record to land on: a refusal on a listing page
    # stays on the listing, where the button the visitor pressed lives.
    target = await _record_target(db, slug, page_path, tenant_id,
                                  product_id if page_path == "product" else None)
    query = f"cart_error={reason}"
    if lang_suffix:
        query += "&" + lang_suffix.lstrip("?")
    return RedirectResponse(f"{target}?{query}", status_code=303)


async def _mutate(slug: str, page_path: str, mode: str, request: Request,
                  db: AsyncSession) -> RedirectResponse:
    host = _public_host(request)
    _workspace_gate(host, slug)
    if not _SLUG_RE.fullmatch(slug) or not _SLUG_RE.fullmatch(page_path):
        raise _not_found()
    # Same cross-site POST boundary as the form endpoint: only the activation
    # host's own origin may submit; an absent Origin still faces the rate
    # limit, honeypot and validation below.
    origin = request.headers.get("origin")
    if origin is not None and origin.strip().lower() not in (
            f"https://{host}", f"http://{host}"):
        raise _not_found()
    length = request.headers.get("content-length")
    if length is not None:
        try:
            if int(length) > _MAX_BODY_BYTES:
                raise _not_found()
        except ValueError:
            raise _not_found() from None
    client = client_ip(request)
    visitor_key = f"{client}:{host}:{slug}"
    if not await ratelimit.allow(f"cart:{visitor_key}", _CART_RATE_WINDOW_SECONDS,
                                 _CART_RATE_MAX_REQUESTS, lambda: _cart_rate_ok(visitor_key)):
        raise TooMany(slug, page_path, until_next(_CART_RATE_WINDOW_SECONDS))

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
    # «اشتري دلوقتي» (sf2 trial gap b): the add, then on to the checkout instead of back.
    go = posted.get("go")
    if go is not None and (go != "checkout" or mode != "add"):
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
            item = await inventory_cards.read_route_item(db, ctx, product_id, ("name", "priced", "prescription"))
        except SourceUnavailable:
            item = None
        # Taking a product out of the cart always works: one the shop hid is there to be taken out.
        if item is None and not (mode == "set" and qty == 0):
            return back
        if item is not None and item.get("prescription") and qty > 0:
            return await _refused(slug, page_path, lang_suffix, db=db, tenant_id=row.tid,
                                  product_id=product_id, reason="prescription")
        if item is not None and item.get("priced") is False and qty > 0:
            return await _refused(slug, page_path, lang_suffix, db=db, tenant_id=row.tid,
                                  product_id=product_id, reason="price")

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
                " WHERE tenant_id = :tid AND token_hash = :h AND status = 'open'"
            ), {"tid": row.tid, "h": _token_hash(token)})).first()
            if cart is None:
                # The cookie's cart is not open any more: it became an order, or
                # it is past its life. Reusing that token would collide with
                # ux_site_carts_tenant_token (one row per token, whatever its
                # status) and answer the visitor a bare 409, which locked a
                # returning shopper out of ever adding to a cart again. A fresh
                # token gives them a working cart and leaves the converted row
                # with the order it belongs to.
                token = secrets.token_urlsafe(32)
                set_cookie = True

        items: list[dict] = []
        cart_id = None
        if cart is not None:
            cart_id = cart.id
            if isinstance(cart.items, list):
                items = [dict(i) for i in cart.items
                         if isinstance(i, dict) and isinstance(i.get("p"), str)
                         and isinstance(i.get("q"), int)]

        line = next((i for i in items if i["p"] == product_id), None)
        # A shop must not sell past zero without saying so: the same balance the
        # POS sells against gates the cart. `set` to 0 is a removal, so only a
        # positive target quantity is checked. A product allowed to backorder,
        # and a product that is not stock-counted, are never refused.
        requested = ((line["q"] if line is not None else 0) + qty
                     if mode == "add" else qty)
        if requested > 0:
            from app.activities.general.modules.inventory.storefront import stock as stock_rules
            available, allow_backorder = await stock_rules.stock_state(db, row.tid, uuid.UUID(product_id))
            if stock_rules.exceeds_available(available, requested, allow_backorder):
                # The add button says "stock" beside it, the cart says "cart_stock" above its lines.
                return await _refused(slug, page_path, lang_suffix, db=db, tenant_id=row.tid,
                                      product_id=product_id, reason="stock" if mode == "add" else "cart_stock")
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

        # A signed-in visitor's cart is kept longer than a guest's (#521, cart_retention.py); the
        # id comes from the session cookie's row, and signing out never makes it a guest's.
        visitor = await _visitor(db, request, slug)
        customer_id = visitor["customer_id"] if visitor else None
        if cart_id is None:
            if not items:
                return back
            await db.execute(text(
                "INSERT INTO site_carts (id, token_hash, items, customer_id, updated_at)"
                " VALUES (:id, :h, CAST(:items AS jsonb), :c, now())"
            ), {"id": uuid.uuid4(), "h": _token_hash(token), "items": json.dumps(items), "c": customer_id})
        else:
            await db.execute(text(
                "UPDATE site_carts SET items = CAST(:items AS jsonb), updated_at = now(),"
                " customer_id = COALESCE(CAST(:c AS uuid), customer_id)"
                " WHERE id = :id AND status = 'open'"
            ), {"id": cart_id, "items": json.dumps(items), "c": customer_id})
        await db.commit()

        # Land the visitor back on the record they added instead of on the page
        # shape they posted from: an add from a product page belongs to a record
        # whose canonical address is /product/<slug>.
        #
        # Two things here are load-bearing. The address is resolved AFTER the
        # commit and after the tenant is bound again, because the commit clears
        # the transaction-local binding (the same pattern public_pages uses) -
        # resolved inside the write, a lookup that raises would take the cart
        # write down with it, which is how #359 answered every add a 500. And the
        # redirect is built as a RedirectResponse, which percent-encodes the URL:
        # assigning a header by hand raised UnicodeEncodeError on an Arabic
        # product slug, because an HTTP header value is latin-1.
        #
        # An accepted add says so: the redirect names the product it added, and the page
        # confirms it beside that product's own add button with a link to the cart. The
        # value is the canonical uuid this handler just validated, never request text.
        onward = None
        if mode == "add" and go == "checkout":
            # The site's checkout page, else its cart page; with neither, back as any add.
            from .public_pages import _function_page_path
            for block in ("checkout", "cart"):
                try:
                    await bind_tenant(db, row.tid)
                    onward = await _function_page_path(db, host, slug, row.tid, block)
                except Exception:
                    onward = None
                if onward:
                    break
        if onward:
            back = RedirectResponse(f"/site/{slug}{onward}{lang_suffix}", status_code=303)
        elif mode == "add":
            target = f"/site/{slug}/{page_path}"
            if page_path == "product":
                try:
                    await bind_tenant(db, row.tid)
                    target = await _record_target(db, slug, page_path, row.tid, product_id)
                except Exception:
                    target = f"/site/{slug}/{page_path}"
            query = f"cart_added={product_id}"
            if lang_suffix:
                query += "&" + lang_suffix.lstrip("?")
            back = RedirectResponse(f"{target}?{query}", status_code=303)

        back.headers[_CART_COUNT] = str(sum(i["q"] for i in items))
        if set_cookie:
            # Path "/" on purpose: the visitor's cart is mutated under
            # /cart/{slug}/... and rendered under /site/{slug}/..., so a cookie
            # scoped to either prefix is never sent to the other one. Scoped to
            # /site/{slug} it was invisible to add/set/checkout: every add made a
            # fresh one-item cart and every checkout bounced back with the cart
            # intact, so no visitor could ever complete an order. "/" is safe
            # here because this cookie name is only ever set by this router and
            # every workspace is served from its own subdomain, so the reach is
            # the same workspace and nothing else.
            back.set_cookie(_CART_COOKIE, token, max_age=_CART_COOKIE_MAX_AGE,
                            path="/", httponly=True, secure=secure_cookie(request),
                            samesite="lax")
        return back
    finally:
        current_tenant_id.set(None)


@router.post("/cart/{slug}/{page_path}/add")
async def cart_add(slug: str, page_path: str, request: Request,
                   db: AsyncSession = Depends(get_db)):
    """Add a product to the visitor cart (default quantity 1): back to the page, or for the runtime's `cart` module
    the cart's new number of pieces, or the reason it was refused (409)."""
    back = await _mutate(slug, page_path, "add", request, db)
    if not wants_json(request):
        return back
    if _CART_COUNT not in back.headers:
        said = parse_qs(urlsplit(back.headers["location"]).query)
        return JSONResponse({"error": said.get("cart_error", ["unavailable"])[0]}, status_code=409)
    answer = JSONResponse({"count": int(back.headers[_CART_COUNT])})
    answer.raw_headers += [(k, v) for k, v in back.raw_headers if k == b"set-cookie"]
    return answer


@router.post("/cart/{slug}/{page_path}/set")
async def cart_set(slug: str, page_path: str, request: Request,
                   db: AsyncSession = Depends(get_db)):
    """Set a cart line's exact quantity; 0 removes the line."""
    return await _mutate(slug, page_path, "set", request, db)
_CART_COUNT = "x-mizan-cart"  # how many pieces the cart holds after a change
# The two ways on when the form said what can't be ordered: `left`, with as many as there are of each product
# (0: without it), and `without`, without these products.
_CHECKOUT_KEYS = {"name", "phone", "address", "notes", "delivery", "updates", "left", "without"}
_LEFT = re.compile(r"[0-9a-f-]{36}:[0-9]{1,3}(,[0-9a-f-]{36}:[0-9]{1,3}){0,49}")
_WITHOUT = re.compile(r"[0-9a-f-]{36}(,[0-9a-f-]{36}){0,49}")


@router.post("/cart/{slug}/{page_path}/checkout")
async def cart_checkout(slug: str, page_path: str, request: Request,
                        db: AsyncSession = Depends(get_db)):
    """Place the visitor's order (store commerce slice 4).

    Same trust boundary as the cart mutations above, plus a stricter rate
    limit. The post carries only the customer's details: every line is
    re-priced from Inventory through the consent-checked route reader, the
    order is created COD/unpaid/pending (stock moves on merchant confirm, by
    design), and the cart flips open -> converted so a repeated submit
    redirects to the same confirmation instead of duplicating the order.
    The order takes the workspace's next code and keeps exact money (E1-01);
    the confirmation address carries its code and its secret token.
    A signed-in visitor's order carries their customer_id (design D7); a guest
    order leaves it NULL, and guest checkout is otherwise untouched.
    A refusal, whatever its reason, goes back to the form with what the visitor
    typed. A line the shop can't sell now (hidden, its price removed, sold out,
    more than there is: cart_lines.py) is never dropped in silence: the form says
    which, why and how many are left; `left` orders what there is, `without` leaves
    those products out.
    """
    host = _public_host(request)
    _workspace_gate(host, slug)
    if not _SLUG_RE.fullmatch(slug) or not _SLUG_RE.fullmatch(page_path):
        raise _not_found()
    origin = request.headers.get("origin")
    if origin is not None and origin.strip().lower() not in (
            f"https://{host}", f"http://{host}"):
        raise _not_found()
    length = request.headers.get("content-length")
    if length is not None:
        try:
            if int(length) > _MAX_CHECKOUT_BYTES:
                raise _not_found()
        except ValueError:
            raise _not_found() from None
    client = client_ip(request)
    visitor_key = f"{client}:{host}:{slug}"
    allowed = (await ratelimit.allow(f"cart:{visitor_key}", _CART_RATE_WINDOW_SECONDS,
                                     _CART_RATE_MAX_REQUESTS, lambda: _cart_rate_ok(visitor_key))
               and await ratelimit.allow(f"checkout:{visitor_key}", _CART_RATE_WINDOW_SECONDS,
                                         _CHECKOUT_RATE_MAX_REQUESTS,
                                         lambda: _checkout_rate_ok(visitor_key)))

    lang = request.query_params.get("lang")
    lang_suffix = ""
    if isinstance(lang, str) and _SLUG_RE.fullmatch(lang):
        lang_suffix = ("&" if "?" in "" else "") + f"lang={lang}"

    def back_to(extra: str = "") -> RedirectResponse:
        q = extra
        if lang_suffix:
            q = q + ("&" if q else "") + lang_suffix
        return RedirectResponse(f"/site/{slug}/{page_path}" + (f"?{q}" if q else ""),
                                status_code=303)

    back = back_to()

    received = bytearray()
    async for chunk in request.stream():
        received.extend(chunk)
        if len(received) > _MAX_CHECKOUT_BYTES:
            raise _not_found()
    request._body = bytes(received)
    try:
        posted = await request.form()
    except Exception:
        return back
    if posted.get("website"):
        return back

    keys = [k for k, _ in posted.multi_items() if k != "website"]
    if len(set(keys)) != len(keys) or not set(keys) <= _CHECKOUT_KEYS:
        raise HTTPException(400, "Invalid checkout submission")
    values = {k: posted.get(k) for k in _CHECKOUT_KEYS}
    if any(v is not None and not isinstance(v, str) for v in values.values()):
        raise HTTPException(400, "Invalid checkout submission")
    name = (values.get("name") or "").strip()[:_NAME_MAX]
    phone = (values.get("phone") or "").strip()
    address = (values.get("address") or "").strip()[:_TEXT_MAX]
    notes = (values.get("notes") or "").strip()[:_TEXT_MAX]

    left, without = values.get("left"), values.get("without")
    if left is not None and not _LEFT.fullmatch(left) or without is not None and not _WITHOUT.fullmatch(without):
        raise HTTPException(400, "Invalid checkout submission")
    most = {p: int(n) for p, _, n in (x.partition(":") for x in left.split(","))} if left else {}
    most.update(dict.fromkeys(without.split(",") if without else (), 0))

    token = request.cookies.get(_CART_COOKIE)
    if not isinstance(token, str) or not _CART_TOKEN_RE.fullmatch(token):
        token = None
    # What the visitor typed, kept in their browser when the order is refused so the form comes
    # back filled (sf7 trial): these fields only, never the honeypot or anything else posted.
    draft = _draft(name, phone, address, notes, values.get("delivery"), values.get("updates"))
    clean = _workspace_label(host) is not None

    def keep(response, home: bool = False):
        checkout_cookie.keep(response, request, draft,
                             checkout_cookie.paths(slug, page_path, clean=clean, lang=lang, home=home))
        return response

    if not allowed:
        raise TooMany(slug, page_path, until_next(_CART_RATE_WINDOW_SECONDS), then=keep)
    row = await _activation(db, host, slug, page_path)
    if row is None or row.tstatus != "active":
        if await _shop_of_cart(db, host, slug, page_path, token) is None:
            raise _not_found()
        raise ShopClosed(slug, page_path, then=keep)

    async def refuse(reason: str) -> RedirectResponse:
        await db.rollback()
        return keep(back_to(f"cart_error={reason}"), clean and await _is_home(db, row.tid, page_path))

    def placed(cart) -> RedirectResponse:
        done = back_to(_ordered(cart))
        checkout_cookie.wipe(done, request, slug, page_path, clean=clean)
        return done

    if token is None:
        return await refuse("empty")

    if most:
        await _lower(db, row.tid, token, most)
        if not (name or phone or address or notes):
            return back  # said before anything was typed: the form as it was, with what is left

    # Name and phone are required (the merchant calls to confirm, matching the COD flow); the
    # phone must fit the model's column whole: a silently truncated phone number is a wrong number.
    if not name:
        return await refuse("name")
    if not phone or len(phone) > _PHONE_MAX:
        return await refuse("phone")
    # One shape for every way of writing the number, by the workspace's country profile (E1-03);
    # a number it refuses goes back to the form, which says what to write.
    phone = country_phone.normalize(phone, countries.known(getattr(row, "country", None)))
    if phone is None:
        return await refuse("phone")

    token_key = f"token:{_token_hash(token)}"
    if not await ratelimit.allow(f"checkout:{token_key}", _CART_RATE_WINDOW_SECONDS,
                                 _CHECKOUT_RATE_MAX_REQUESTS, lambda: _checkout_rate_ok(token_key)):
        return await refuse("busy")

    try:
        await bind_tenant(db, row.tid)
        # Storefront accounts (D7): a signed-in visitor's order is linked to their
        # account, a guest's stays NULL. The id comes from the session cookie's
        # row, never from the posted form.
        visitor = await _visitor(db, request, slug)
        cart = (await db.execute(text(
            f"{_CART_WITH_ORDER} AND c.token_hash = :h"
        ), {"tid": row.tid, "h": _token_hash(token)})).first()
        if cart is None:
            return await refuse("empty")
        if cart.status == "converted":
            # One order per cart: a repeated submit lands on the same
            # confirmation, never a second order.
            return placed(cart) if cart.order_number else back
        if not cart_lines.stored(cart.items):
            return await refuse("empty")

        # Claim the cart before creating anything: the conditional update is
        # what makes a racing double-submit convert exactly one cart.
        claimed = (await db.execute(text(
            "UPDATE site_carts SET status = 'converted', updated_at = now()"
            " WHERE id = :id AND status = 'open'"
        ), {"id": cart.id})).rowcount
        if not claimed:
            other = (await db.execute(text(
                f"{_CART_WITH_ORDER} AND c.id = :id"
            ), {"tid": row.tid, "id": cart.id})).first()
            await db.commit()
            return placed(other) if other and other.order_number else back

        from decimal import Decimal
        # Lines are read (consent, price) in the language the shopper bought in: an
        # Arabic shop's order line used to carry the English name because this reader
        # was pinned to "en". The line then keeps both of the product's names (E1-06).
        # The stock is checked again here because the cart is only a wish list: it may have
        # moved since the add (a confirm, a sale at the POS), and an order is the moment the
        # shop promises the goods. Nothing is committed yet, so the claim above is rolled back
        # with the refusal and the cart stays open.
        order_lang = lang if isinstance(lang, str) and _SLUG_RE.fullmatch(lang) else "en"
        read = await cart_lines.read(db, row.tid, order_lang, frozenset(await get_active_modules(db)), cart.items)
        if any(line["problem"] for line in read):
            return await refuse("checkout_items")
        lines = []
        for line in read:
            # The product's name and its English name, as the order keeps its zone's (E1-06): the
            # confirmation, the shop's screens and the books each show their own language's.
            own, own_en = line["names"].get("name"), line["names"].get("name_en")
            lines.append({"product_id": uuid.UUID(line["id"]),
                          "name": (own if isinstance(own, str) and own.strip() else line["name"]).strip()[:255],
                          "name_en": own_en.strip()[:255] if isinstance(own_en, str) and own_en.strip() else None,
                          "unit": line["unit"], "qty": line["qty"]})

        # Delivery (ADR-020 P2-D4): the zone or pickup the visitor chose, priced here from the
        # owner's zones; a posted fee does not exist. A choice the checkout does not offer (an
        # inactive, deleted or made-up zone) sends the visitor back to choose again.
        from app.platform.site.delivery import checkout_options, delivery_charge
        subtotal = sum(l["unit"] * l["qty"] for l in lines)
        options = await checkout_options(db)
        charge = delivery_charge(options, values.get("delivery"), subtotal)
        if charge is None:
            return await refuse("zone")
        if options is not None and charge["type"] == "delivery" and not address:
            return await refuse("address")

        from app.activities.general.modules.storefront import service as orders
        from app.activities.general.modules.storefront.models import (
            StorefrontOrder, StorefrontOrderItem)
        # The workspace's next code in its activity's format (E1-01), counted in this transaction:
        # a checkout that fails from here on gives its code back.
        order_number = await orders.next_order_code(db, row.tid)
        access_token = orders.new_access_token()
        cent = Decimal("0.01")
        total = subtotal.quantize(cent)
        fee = Decimal(charge["fee"]).quantize(cent)
        order = StorefrontOrder(
            tenant_id=row.tid,
            order_number=order_number,
            access_token=access_token,
            customer_name=name,
            customer_phone=phone,
            customer_id=visitor["customer_id"] if visitor else None,
            delivery_type=charge["type"],
            delivery_address=(address or None) if charge["type"] == "delivery" else None,
            zone_id=charge["zone_id"],
            zone_name=charge["zone_name"],
            zone_name_en=charge.get("zone_name_en"),
            notes=notes or None,
            subtotal=total,
            delivery_fee=fee,
            discount_amount=Decimal("0.00"),
            total_amount=total + fee,
            status="pending",
            payment_method="cod",
            payment_status="unpaid",
        )
        order.items = [StorefrontOrderItem(
            tenant_id=row.tid, product_id=l["product_id"], product_name=l["name"], product_name_en=l.get("name_en"),
            unit_price=l["unit"].quantize(cent), quantity=l["qty"],
            total_price=(l["unit"] * l["qty"]).quantize(cent)) for l in lines]
        db.add(order)
        if values.get("updates") in _ANSWERS:
            await _remember_answer(db, order, _ANSWERS[values["updates"]])
        await db.execute(text(
            "UPDATE site_carts SET order_number = :n, items = CAST('[]' AS jsonb),"
            " updated_at = now() WHERE id = :id"
        ), {"id": cart.id, "n": order_number})
        await arrivals.tell(db, row.tid, "order", order)
        await queue.offer(db, "website_order", order)
        await db.commit()
        return placed(SimpleNamespace(order_number=order_number, access_token=access_token))
    finally:
        current_tenant_id.set(None)
