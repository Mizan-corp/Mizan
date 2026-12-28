"""Visitor accounts: the one-time sign-in code (storefront accounts slice 2).

docs/storefront-accounts-design.md. Same trust boundary as the visitor form and
cart endpoints (public_forms.py, public_cart.py): the exact host must match the
configured PUBLIC_SITE_HOST, an enabled site_activation row must exist for the
exact (host, slug, page_path) triple, only the activation host's own origin may
submit, posts are rate-limited and length-capped, a honeypot answers with the
same redirect, and every answer is a 303 back to the page.

Two answers are deliberately uniform because they must never tell a stranger
whether a phone has an account: a code request always redirects to the same
place whether the number is known or unknown, a refused one (limits.py) says the
same for both, and a
verification attempt reveals nothing until the code itself is right. The
redirect carries `account=ok` or `account=bad` so the page can speak, and that
marker only differs once a correct code has been presented.

Codes are six digits, stored as a salted SHA-256, valid for five minutes, single
use, five wrong attempts burn them, and a repeat request inside sixty seconds is
dropped. code_plain is the merchant-visible sender's documented exception (see
the design doc): the row is written with it, and it is cleared the moment a
sender carries the code, the moment the code is used, and the moment a newer
code replaces it. Delivery sits behind app/platform/site/code_sender.py (D5),
so this route never learns which channel carried the code.
"""
import hashlib
import hmac
import re
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.client_ip import client_ip
from app.core.config import settings
from app.core.cookies import secure_cookie
from app.core.ratelimit import BoundedHits
from app.db.base import get_db
from app.platform.settings import countries
from app.platform.settings.countries import phone as country_phone
from app.platform.site import send_ceiling
from app.platform.site.code_sender import build_code_sender
from app.platform.site.customer_orders import claim_orders
from app.platform.site.visitor_session import read_visitor
from app.platform.site.wishlist import WISHLIST_LIMIT, exposable_name
from app.platform.tenancy.context import bind_tenant, current_tenant_id

from .. import ratelimit
from ..limits import TooMany, until_next
from .public_pages import _SLUG_RE, _activation, _not_found, _public_host, _workspace_gate, _workspace_label

router = APIRouter(tags=["Public site accounts"])

# Per (action, client IP, host, slug): each action counts alone, so asking for codes never stops a
# visitor from doing something else. An address is often many people (Egyptian mobile networks share
# them), so these stop a flood; what is strict is per phone number: a code a minute and ten a day,
# thirty tries a day and five per code. Signing out has no limit: nobody is kept signed in.
_ACTION_WINDOW_SECONDS = 300
_ACTION_LIMITS = {
    "code": 20, "verify": 40, "delete": 10,
    "address_save": 30, "address_delete": 30, "address_default": 30,
    "wishlist_add": 60, "wishlist_remove": 60,
}
_code_hits = BoundedHits()

# Per (host, slug, phone): wrong guesses against one number, counted in
# site_rate_hits so every instance shares the count. Thirty attempts a day per
# number, unchanged. The bucket is the SHA-256 of the key, so the table never
# holds a phone number. The five-attempt cap on a single code is the hard limit;
# this one stops a visitor being ground through code after code.
_VERIFY_WINDOW_SECONDS = 24 * 60 * 60
_VERIFY_MAX_REQUESTS = 30
_verify_hits = BoundedHits()

# Per (host, slug, phone), checked against the rows themselves rather than in
# memory: a distributed burst must not multiply a phone's daily allowance.
_PHONE_DAILY_MAX = 10

_CODE_TTL_SECONDS = 300
_CODE_ATTEMPTS = 5
_RESEND_COOLDOWN_SECONDS = 60
_MAX_BODY_BYTES = 2048

# The signed-in session (D4): the token rides in an HttpOnly cookie scoped to the
# site's path, and the row keeps only its SHA-256 hash. One cookie name per slug,
# so two sites on one host cannot clobber each other's session.
_ACCOUNT_COOKIE = "mizan_acct"
# The code just requested, for the code step to say where it went (sf9 trial): the code row's id,
# never the number or the code, for as long as the code lives. A guessed id names nothing.
_CODE_COOKIE = "mizan_acode"
_SESSION_TTL_SECONDS = 30 * 24 * 60 * 60

_CODE_RE = re.compile(r"^[0-9]{6}$")
_POST_KEYS_CODE = {"phone", "website"}
_POST_KEYS_SIGNOUT = {"website"}
# Deleting one's own account: the confirmation step's form says yes, nothing else.
_POST_KEYS_DELETE = {"confirm", "website"}
_POST_KEYS_VERIFY = {"phone", "code", "website"}
# Address actions (D8): save creates or edits one address, delete removes it and
# default moves the one default marker. Ten per customer is the design cap.
_POST_KEYS_ADDRESS = {"id", "label", "recipient", "phone", "address", "website"}
_POST_KEYS_ADDRESS_ID = {"id", "website"}
_ADDRESS_MAX = 10
# Wishlist actions (D9): a product reference, added or removed, nothing else.
_POST_KEYS_WISHLIST = {"product", "website"}

def normalize_phone(raw: object, row=None) -> str | None:
    """The phone in E.164 (+<digits>) by the workspace's country profile (E1-03), or None when the
    profile refuses it. `row` is the site's activation row, which carries the workspace's country."""
    return country_phone.normalize(raw, countries.known(getattr(row, "country", None)))


def _cookie_name(slug: str) -> str:
    return f"{_ACCOUNT_COOKIE}_{slug}"


# Where the session cookie goes: the whole host, like the cart cookie (public_cart.py), so the
# visitor's own writes carry it. The pages are /site/<slug>/..., but the forms post to
# /account/<slug>/... and /cart/<slug>/...: a cookie on /site/<slug> (or the older /<slug>) never
# reached them, so sign-out left the session alive, addresses and the wishlist never saved and a
# signed-in checkout was a guest's. The name carries the slug, so two sites on one host never meet.
SESSION_COOKIE_PATH = "/"


def _clear_session(res: RedirectResponse, slug: str, request: Request) -> None:
    """Sign the browser out: the session cookie, and the copy a release that scoped it to the site's
    pages set."""
    res.delete_cookie(_cookie_name(slug), path=SESSION_COOKIE_PATH, httponly=True, samesite="lax",
                      secure=secure_cookie(request))
    res.delete_cookie(_cookie_name(slug), path=f"/site/{slug}", httponly=True, samesite="lax",
                      secure=secure_cookie(request))


def code_cookie_name(slug: str) -> str:
    return f"{_CODE_COOKIE}_{slug}"


def _pages_path(request: Request, slug: str) -> str:
    """Where the site's pages are, for the code cookie only they read: the whole of a shop's own
    host (its clean addresses, PLAN M1-09a), /site/<slug> on the literal host."""
    return "/" if _workspace_label(_public_host(request)) == slug else f"/site/{slug}"


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _code_hash(code: str, salt: str) -> str:
    return hashlib.sha256((salt + ":" + code).encode("ascii")).hexdigest()


def _action_ok(key: str, limit: int) -> bool:
    now = time.monotonic()
    hits = [t for t in _code_hits.get(key, []) if now - t < _ACTION_WINDOW_SECONDS]
    if len(hits) >= limit:
        _code_hits[key] = hits
        return False
    hits.append(now)
    _code_hits[key] = hits
    return True


def _verify_ok(key: str) -> bool:
    now = time.monotonic()
    hits = [t for t in _verify_hits.get(key, []) if now - t < _VERIFY_WINDOW_SECONDS]
    if len(hits) >= _VERIFY_MAX_REQUESTS:
        _verify_hits[key] = hits
        return False
    hits.append(now)
    _verify_hits[key] = hits
    return True


_send_hits = BoundedHits()


async def _may_send(tenant_id) -> bool:
    """Whether the shop is under its hour's ceiling of sent codes, counting this one."""
    key, limit = send_ceiling.counter_key(tenant_id), settings.OTP_SENDS_PER_SHOP_HOUR

    def in_memory() -> bool:
        now = time.monotonic()
        _send_hits[key] = [t for t in _send_hits.get(key, []) if now - t < send_ceiling.WINDOW_SECONDS] + [now]
        return len(_send_hits[key]) <= limit
    return await ratelimit.allow(key, send_ceiling.WINDOW_SECONDS, limit, in_memory)


async def _gate(slug: str, page_path: str, request: Request, action: str | None) -> tuple[str, RedirectResponse]:
    """The shared boundary. Returns (host, redirect back to the page). `action` names its limit in
    _ACTION_LIMITS; None has none (signing out)."""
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
            if int(length) > _MAX_BODY_BYTES:
                raise _not_found()
        except ValueError:
            raise _not_found() from None
    if action is not None:
        key, limit = f"account:{action}:{client_ip(request)}:{host}:{slug}", _ACTION_LIMITS[action]
        if not await ratelimit.allow(key, _ACTION_WINDOW_SECONDS, limit, lambda: _action_ok(key, limit)):
            raise TooMany(slug, page_path, until_next(_ACTION_WINDOW_SECONDS))

    lang = request.query_params.get("lang")
    lang_suffix = ""
    if isinstance(lang, str) and _SLUG_RE.fullmatch(lang):
        lang_suffix = f"&lang={lang}"
    return host, RedirectResponse(f"/site/{slug}/{page_path}?account=back{lang_suffix}", status_code=303)


async def _visitor(db: AsyncSession, request: Request, slug: str) -> dict | None:
    """The signed-in visitor for this site's cookie, or None.

    The customer id always comes from the session cookie, never from a form, so a
    posted id can only ever name a row this visitor owns."""
    visitor, _ = await read_visitor(db, request.cookies.get(_cookie_name(slug)))
    return visitor


def _address_id(raw: object) -> uuid.UUID | None:
    if not isinstance(raw, str) or not raw:
        return None
    try:
        return uuid.UUID(raw)
    except ValueError:
        return None


def _back(back: RedirectResponse, marker: str) -> RedirectResponse:
    """Same redirect with the account marker swapped: ok, bad or back."""
    url = str(back.headers["location"])
    base = url.split("?account=", 1)[0]
    rest = url.split("?account=", 1)[1].split("&", 1)
    tail = ("&" + rest[1]) if len(rest) > 1 else ""
    back.headers["location"] = f"{base}?account={marker}{tail}"
    return back


async def _read_form(request: Request) -> tuple[dict, bool] | None:
    """The posted fields, and whether the honeypot was filled.

    Duplicated keys are not a browser form's doing, so they are refused rather
    than guessed at. The honeypot is read before it is dropped from the values.
    """
    received = bytearray()
    async for chunk in request.stream():
        received.extend(chunk)
        if len(received) > _MAX_BODY_BYTES:
            raise _not_found()
    request._body = bytes(received)
    try:
        posted = await request.form()
    except Exception:
        return None
    items = [(k, v) for k, v in posted.multi_items() if isinstance(v, str)]
    keys = [k for k, _ in items]
    if len(set(keys)) != len(keys):
        raise HTTPException(400, "Invalid account submission")
    values = {k: v for k, v in items if k != "website"}
    return values, bool(posted.get("website"))


async def _activation_or_404(db: AsyncSession, host: str, slug: str, page_path: str):
    row = await _activation(db, host, slug, page_path)
    if row is None or row.tstatus != "active":
        raise _not_found()
    return row


@router.post("/account/{slug}/{page_path}/code")
async def account_code(slug: str, page_path: str, request: Request,
                       db: AsyncSession = Depends(get_db)):
    host, back = await _gate(slug, page_path, request, "code")
    read = await _read_form(request)
    if read is None:
        return back
    values, honeypot = read
    if honeypot or set(values) - _POST_KEYS_CODE:
        return back
    row = await _activation_or_404(db, host, slug, page_path)
    phone = normalize_phone(values.get("phone"), row)
    if phone is None:
        return _back(back, "phone")  # the form says what to write
    try:
        await bind_tenant(db, row.tid)
        recent = (await db.execute(text(
            "SELECT count(*) AS n, EXTRACT(EPOCH FROM min(created_at) + interval '24 hours' - now()) AS wait"
            " FROM site_customer_codes"
            " WHERE tenant_id = :tid AND phone_e164 = :p AND created_at > now() - interval '24 hours'"
        ), {"tid": row.tid, "p": phone})).first()
        # Neither answer reads the accounts: they say only that codes were asked for.
        if recent is not None and int(recent.n) >= _PHONE_DAILY_MAX:
            raise TooMany(slug, page_path, recent.wait)
        cooldown = (await db.execute(text(
            "SELECT 1 FROM site_customer_codes"
            " WHERE tenant_id = :tid AND phone_e164 = :p AND created_at > now() - make_interval(secs => :secs)"
        ), {"tid": row.tid, "p": phone, "secs": _RESEND_COOLDOWN_SECONDS})).first()
        if cooldown is not None:
            # A code is a moment old (the button pressed twice, or another phone of theirs): the code
            # step, which says so and when to ask for a new one.
            return _back(back, "wait")

        # A new code retires the previous one, and takes the merchant-visible
        # plaintext copy with it.
        await db.execute(text(
            "UPDATE site_customer_codes SET used_at = now(), code_plain = NULL"
            " WHERE tenant_id = :tid AND phone_e164 = :p AND used_at IS NULL"
        ), {"tid": row.tid, "p": phone})

        code = f"{secrets.randbelow(1_000_000):06d}"
        salt = secrets.token_hex(8)
        code_id = uuid.uuid4()
        await db.execute(text(
            "INSERT INTO site_customer_codes"
            " (id, phone_e164, code_hash, code_salt, code_plain, sent_via, expires_at)"
            " VALUES (:id, :p, :h, :s, :plain, 'merchant_visible', :exp)"
        ), {"id": code_id, "p": phone, "h": _code_hash(code, salt), "s": salt,
            "plain": code,
            "exp": datetime.now(timezone.utc) + timedelta(seconds=_CODE_TTL_SECONDS)})
        await db.commit()
        # The commit clears the transaction-local tenant binding, and the update
        # below is a tenant-scoped row: bound again first, or it silently matches
        # nothing and the plaintext copy stays after a sender carried it.
        await bind_tenant(db, row.tid)

        # D5: the row is written as the merchant-visible fallback first, so the code
        # is readable in the panel whatever happens next. A sender that carries it
        # then takes the plaintext copy away (D3a); a sender that is down leaves it
        # in place and the visitor still gets the same uniform answer.
        sender = build_code_sender()
        if sender.channel != "merchant_visible" and not await _may_send(row.tid):
            # The shop's ceiling for this hour (send_ceiling.py): the code waits in its list.
            await db.execute(text(
                "UPDATE site_customer_codes SET sent_via = :via WHERE tenant_id = :tid AND id = :id"
            ), {"via": send_ceiling.OVER, "tid": row.tid, "id": code_id})
            await db.commit()
        else:
            delivery = await sender.deliver(phone_e164=phone, code=code, site_name=host)
            if delivery.delivered:
                await db.execute(text(
                    "UPDATE site_customer_codes SET sent_via = :via, code_plain = NULL WHERE id = :id"
                ), {"via": delivery.channel, "id": code_id})
                await db.commit()
        res = _back(back, "sent")
        # Where the site's pages are, so the code step drawn on them reads it.
        res.set_cookie(code_cookie_name(slug), str(code_id), max_age=_CODE_TTL_SECONDS, path=_pages_path(request, slug),
                       httponly=True, samesite="lax", secure=secure_cookie(request))
        return res
    finally:
        current_tenant_id.set(None)


@router.post("/account/{slug}/{page_path}/verify")
async def account_verify(slug: str, page_path: str, request: Request,
                         db: AsyncSession = Depends(get_db)):
    host, back = await _gate(slug, page_path, request, "verify")
    read = await _read_form(request)
    if read is None:
        return back
    values, honeypot = read
    if honeypot or set(values) - _POST_KEYS_VERIFY:
        return back
    row = await _activation_or_404(db, host, slug, page_path)
    phone = normalize_phone(values.get("phone"), row)
    code = values.get("code")
    if phone is None or not isinstance(code, str) or not _CODE_RE.fullmatch(code):
        return _back(back, "bad")
    try:
        await bind_tenant(db, row.tid)
        verify_key = f"verify:{host}:{slug}:{phone}"
        if not await ratelimit.allow(verify_key, _VERIFY_WINDOW_SECONDS, _VERIFY_MAX_REQUESTS,
                                     lambda: _verify_ok(f"{host}:{slug}:{phone}")):
            raise TooMany(slug, page_path, until_next(_VERIFY_WINDOW_SECONDS))

        pending = (await db.execute(text(
            "SELECT id, code_hash, code_salt, attempts FROM site_customer_codes"
            " WHERE tenant_id = :tid AND phone_e164 = :p AND used_at IS NULL AND expires_at > now()"
            " ORDER BY created_at DESC LIMIT 1"
        ), {"tid": row.tid, "p": phone})).first()
        if pending is None:
            return _back(back, "bad")

        if hmac.compare_digest(_code_hash(code, pending.code_salt), pending.code_hash):
            await db.execute(text(
                "UPDATE site_customer_codes SET used_at = now(), code_plain = NULL WHERE id = :id"
            ), {"id": pending.id})
            customer_id = uuid.uuid4()
            customer = (await db.execute(text(
                "SELECT id FROM site_customers WHERE tenant_id = :tid AND phone_e164 = :p"
            ), {"tid": row.tid, "p": phone})).first()
            if customer is None:
                await db.execute(text(
                    "INSERT INTO site_customers (id, phone_e164, verified_at, last_seen_at)"
                    " VALUES (:id, :p, now(), now())"
                ), {"id": customer_id, "p": phone})
            else:
                customer_id = customer.id
                await db.execute(text(
                    "UPDATE site_customers SET verified_at = COALESCE(verified_at, now()),"
                    " last_seen_at = now(), updated_at = now() WHERE id = :id"
                ), {"id": customer_id})
            # D7: a verified sign-in also claims this customer's past guest
            # orders - every order of this site whose phone resolves to the
            # verified number and that no customer holds yet. Idempotent, and it
            # never takes an order away from another customer.
            await claim_orders(db, customer_id, phone)
            # D4: the verified visitor is signed in. The token is generated here,
            # only its hash is stored, and it rides in a cookie scoped to the site.
            token = secrets.token_urlsafe(32)
            await db.execute(text(
                "INSERT INTO site_customer_sessions"
                " (id, customer_id, token_hash, expires_at)"
                " VALUES (:id, :cid, :h, now() + make_interval(secs => :ttl))"
            ), {"id": uuid.uuid4(), "cid": customer_id, "h": _token_hash(token),
                "ttl": _SESSION_TTL_SECONDS})
            await db.commit()
            res = _back(back, "ok")
            res.set_cookie(
                _cookie_name(slug),
                token,
                max_age=_SESSION_TTL_SECONDS,
                path=SESSION_COOKIE_PATH,
                httponly=True,
                samesite="lax",
                secure=secure_cookie(request),
            )
            # The code is used: the code step has nothing left to say. A session cookie an earlier
            # release left on the site's pages goes too, so the browser holds this one only.
            res.delete_cookie(code_cookie_name(slug), path=_pages_path(request, slug), httponly=True, samesite="lax",
                              secure=secure_cookie(request))
            res.delete_cookie(_cookie_name(slug), path=f"/site/{slug}", httponly=True, samesite="lax",
                              secure=secure_cookie(request))
            return res

        await db.execute(text(
            "UPDATE site_customer_codes SET attempts = attempts + 1,"
            " used_at = CASE WHEN attempts + 1 >= :cap THEN now() ELSE used_at END,"
            " code_plain = CASE WHEN attempts + 1 >= :cap THEN NULL ELSE code_plain END"
            " WHERE id = :id"
        ), {"id": pending.id, "cap": _CODE_ATTEMPTS})
        await db.commit()
        return _back(back, "bad")
    finally:
        current_tenant_id.set(None)


@router.post("/account/{slug}/{page_path}/signout")
async def account_signout(slug: str, page_path: str, request: Request,
                          db: AsyncSession = Depends(get_db)):
    """Sign out: delete this session's row and clear the cookie. A visitor without
    a cookie still gets the same redirect - the answer never says whether a
    session existed."""
    host, back = await _gate(slug, page_path, request, None)
    read = await _read_form(request)
    if read is None:
        return back
    values, honeypot = read
    if honeypot or set(values) - _POST_KEYS_SIGNOUT:
        return back

    row = await _activation_or_404(db, host, slug, page_path)
    token = request.cookies.get(_cookie_name(slug))
    try:
        await bind_tenant(db, row.tid)
        if isinstance(token, str) and token:
            await db.execute(text(
                "DELETE FROM site_customer_sessions WHERE tenant_id = :tid AND token_hash = :h"
            ), {"tid": row.tid, "h": _token_hash(token)})
            await db.commit()
        res = _back(back, "out")
        _clear_session(res, slug, request)
        return res
    finally:
        current_tenant_id.set(None)


@router.post("/account/{slug}/{page_path}/delete")
async def account_delete(slug: str, page_path: str, request: Request,
                         db: AsyncSession = Depends(get_db)):
    """The visitor deletes their own account (platform/site/customer_delete.py), then is signed
    out. Only from the confirmation step's POST (`confirm=yes`); the page never deletes on load.
    The account is the session cookie's, in this site's workspace, never one named by the form.
    Without a session it answers like signing out."""
    host, back = await _gate(slug, page_path, request, "delete")
    read = await _read_form(request)
    if read is None:
        return back
    values, honeypot = read
    if honeypot or set(values) - _POST_KEYS_DELETE or values.get("confirm") != "yes":
        return back

    row = await _activation_or_404(db, host, slug, page_path)
    try:
        await bind_tenant(db, row.tid)
        visitor = await _visitor(db, request, slug)
        marker = "out"
        if visitor:
            from app.platform.audit.service import log as audit_log
            from app.platform.site.customer_delete import delete_customer

            counts = await delete_customer(db, row.tid, visitor["customer_id"])
            if counts is not None:
                await audit_log(db, "site_customer", "delete", None, None, visitor["customer_id"], counts,
                                "العميل حذف حسابه من الموقع")
                marker = "deleted"
            await db.commit()
        res = _back(back, marker)
        _clear_session(res, slug, request)
        res.delete_cookie(code_cookie_name(slug), path=_pages_path(request, slug), httponly=True, samesite="lax",
                          secure=secure_cookie(request))
        return res
    finally:
        current_tenant_id.set(None)


@router.post("/account/{slug}/{page_path}/address/save")
async def account_address_save(slug: str, page_path: str, request: Request,
                               db: AsyncSession = Depends(get_db)):
    """Create or edit one address for the signed-in visitor (design D8).

    No id means create, an owned id means edit; the first address a visitor saves
    becomes their default. A visitor without a session gets the same redirect as
    any other answer - the page, not this route, says what happened."""
    host, back = await _gate(slug, page_path, request, "address_save")
    read = await _read_form(request)
    if read is None:
        return back
    values, honeypot = read
    if honeypot or set(values) - _POST_KEYS_ADDRESS:
        return back

    row = await _activation_or_404(db, host, slug, page_path)
    try:
        await bind_tenant(db, row.tid)
        visitor = await _visitor(db, request, slug)
        if visitor is None:
            await db.commit()
            return _back(back, "addr_out")
        label = (values.get("label") or "").strip()[:40]
        recipient = (values.get("recipient") or "").strip()
        address = (values.get("address") or "").strip()
        phone = normalize_phone(values.get("phone"), row)
        if not recipient or len(recipient) > 120 or not address or len(address) > 500 or phone is None:
            await db.commit()
            return _back(back, "addr_bad")

        posted_id = values.get("id") or ""
        if posted_id:
            target = _address_id(posted_id)
            if target is None:
                await db.commit()
                return _back(back, "addr_bad")
            saved = (await db.execute(text(
                "UPDATE site_customer_addresses SET label = :l, recipient_name = :r,"
                " phone_e164 = :p, address_text = :a, updated_at = now()"
                " WHERE id = :id AND customer_id = :c RETURNING id"
            ), {"l": label, "r": recipient, "p": phone, "a": address,
                "id": target, "c": visitor["customer_id"]})).first()
            if saved is None:
                await db.commit()
                return _back(back, "addr_bad")
        else:
            count = (await db.execute(text(
                "SELECT count(*) AS n FROM site_customer_addresses WHERE tenant_id = :tid AND customer_id = :c"
            ), {"tid": row.tid, "c": visitor["customer_id"]})).first()
            if count is not None and int(count.n) >= _ADDRESS_MAX:
                await db.commit()
                return _back(back, "addr_full")
            await db.execute(text(
                "INSERT INTO site_customer_addresses"
                " (id, customer_id, label, recipient_name, phone_e164, address_text, is_default)"
                " VALUES (:id, :c, :l, :r, :p, :a, :d)"
            ), {"id": uuid.uuid4(), "c": visitor["customer_id"], "l": label,
                "r": recipient, "p": phone, "a": address,
                "d": count is None or int(count.n) == 0})
        await db.commit()
        return _back(back, "addr_ok")
    finally:
        current_tenant_id.set(None)


@router.post("/account/{slug}/{page_path}/address/delete")
async def account_address_delete(slug: str, page_path: str, request: Request,
                                 db: AsyncSession = Depends(get_db)):
    """Delete one address. When it carried the default marker the oldest remaining
    address takes it, so a visitor is never left without a default."""
    host, back = await _gate(slug, page_path, request, "address_delete")
    read = await _read_form(request)
    if read is None:
        return back
    values, honeypot = read
    if honeypot or set(values) - _POST_KEYS_ADDRESS_ID:
        return back

    row = await _activation_or_404(db, host, slug, page_path)
    try:
        await bind_tenant(db, row.tid)
        visitor = await _visitor(db, request, slug)
        target = _address_id(values.get("id"))
        if visitor is None:
            await db.commit()
            return _back(back, "addr_out")
        if target is None:
            await db.commit()
            return _back(back, "addr_bad")
        gone = (await db.execute(text(
            "DELETE FROM site_customer_addresses WHERE id = :id AND customer_id = :c"
            " RETURNING is_default"
        ), {"id": target, "c": visitor["customer_id"]})).first()
        if gone is None:
            await db.commit()
            return _back(back, "addr_bad")
        if gone.is_default:
            await db.execute(text(
                "UPDATE site_customer_addresses SET is_default = true"
                " WHERE id = (SELECT id FROM site_customer_addresses WHERE tenant_id = :tid AND customer_id = :c"
                " ORDER BY created_at NULLS LAST, id LIMIT 1)"
            ), {"tid": row.tid, "c": visitor["customer_id"]})
        await db.commit()
        return _back(back, "addr_ok")
    finally:
        current_tenant_id.set(None)


@router.post("/account/{slug}/{page_path}/address/default")
async def account_address_default(slug: str, page_path: str, request: Request,
                                  db: AsyncSession = Depends(get_db)):
    """Move the default marker. The clear runs before the set so the one-default
    index is never asked to hold two rows at once."""
    host, back = await _gate(slug, page_path, request, "address_default")
    read = await _read_form(request)
    if read is None:
        return back
    values, honeypot = read
    if honeypot or set(values) - _POST_KEYS_ADDRESS_ID:
        return back

    row = await _activation_or_404(db, host, slug, page_path)
    try:
        await bind_tenant(db, row.tid)
        visitor = await _visitor(db, request, slug)
        target = _address_id(values.get("id"))
        if visitor is None:
            await db.commit()
            return _back(back, "addr_out")
        if target is None:
            await db.commit()
            return _back(back, "addr_bad")
        await db.execute(text(
            "UPDATE site_customer_addresses SET is_default = false"
            " WHERE tenant_id = :tid AND customer_id = :c AND is_default"
        ), {"tid": row.tid, "c": visitor["customer_id"]})
        moved = (await db.execute(text(
            "UPDATE site_customer_addresses SET is_default = true, updated_at = now()"
            " WHERE id = :id AND customer_id = :c RETURNING id"
        ), {"id": target, "c": visitor["customer_id"]})).first()
        await db.commit()
        return _back(back, "addr_ok" if moved is not None else "addr_bad")
    finally:
        current_tenant_id.set(None)


@router.post("/account/{slug}/{page_path}/wishlist/add")
async def account_wishlist_add(slug: str, page_path: str, request: Request,
                               db: AsyncSession = Depends(get_db)):
    """Save one product for later (design D9).

    The product has to be exposable on this site right now, checked through the
    same consent-checked reader the cart uses, so an unconsented or unavailable
    product is saved nowhere and answers like any other post. A second save of
    the same product changes nothing."""
    host, back = await _gate(slug, page_path, request, "wishlist_add")
    read = await _read_form(request)
    if read is None:
        return back
    values, honeypot = read
    if honeypot or set(values) - _POST_KEYS_WISHLIST:
        return back

    row = await _activation_or_404(db, host, slug, page_path)
    try:
        await bind_tenant(db, row.tid)
        visitor = await _visitor(db, request, slug)
        target = _address_id(values.get("product"))
        if visitor is None:
            await db.commit()
            return _back(back, "wish_out")
        if target is None:
            await db.commit()
            return _back(back, "wish_bad")
        if await exposable_name(db, row.tid, target) is None:
            await db.commit()
            return _back(back, "wish_bad")
        count = (await db.execute(text(
            "SELECT count(*) AS n FROM site_customer_wishlist_items WHERE tenant_id = :tid AND customer_id = :c"
        ), {"tid": row.tid, "c": visitor["customer_id"]})).first()
        if count is not None and int(count.n) >= WISHLIST_LIMIT:
            await db.commit()
            return _back(back, "wish_full")
        await db.execute(text(
            "INSERT INTO site_customer_wishlist_items (id, customer_id, product_id)"
            " VALUES (:id, :c, :p) ON CONFLICT DO NOTHING"
        ), {"id": uuid.uuid4(), "c": visitor["customer_id"], "p": target})
        await db.commit()
        return _back(back, "wish_ok")
    finally:
        current_tenant_id.set(None)


@router.post("/account/{slug}/{page_path}/wishlist/remove")
async def account_wishlist_remove(slug: str, page_path: str, request: Request,
                                  db: AsyncSession = Depends(get_db)):
    """Drop one product from the wishlist. Removing something that is not there is
    the same answer as removing something that is, so the post says nothing about
    what the visitor has saved."""
    host, back = await _gate(slug, page_path, request, "wishlist_remove")
    read = await _read_form(request)
    if read is None:
        return back
    values, honeypot = read
    if honeypot or set(values) - _POST_KEYS_WISHLIST:
        return back

    row = await _activation_or_404(db, host, slug, page_path)
    try:
        await bind_tenant(db, row.tid)
        visitor = await _visitor(db, request, slug)
        target = _address_id(values.get("product"))
        if visitor is None:
            await db.commit()
            return _back(back, "wish_out")
        if target is None:
            await db.commit()
            return _back(back, "wish_bad")
        await db.execute(text(
            "DELETE FROM site_customer_wishlist_items"
            " WHERE tenant_id = :tid AND customer_id = :c AND product_id = :p"
        ), {"tid": row.tid, "c": visitor["customer_id"], "p": target})
        await db.commit()
        return _back(back, "wish_ok")
    finally:
        current_tenant_id.set(None)
