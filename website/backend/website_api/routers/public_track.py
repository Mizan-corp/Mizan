"""Visitor repair tracking: the POST lookup of the maintenance block (design D4).

Same trust boundary as the cart and form endpoints: the exact host must match the
configured PUBLIC_SITE_HOST, an enabled site_activation row must exist for the exact
(host, slug, page_path) triple, the page must be published and its published tree
must contain a maintenance_track block, only the activation host's own origin may
submit, the body is length-capped, a honeypot answers bots with the not-found answer,
and posts are rate-limited per (client IP, host, slug) at the checkout's shape
(5 posts / 60 s, in-memory, per instance).

The visitor posts a tracking code and the phone number the record was booked under. The
module that owns the record answers (app/framework/tracking.py: today, repair tickets). Wrong code, wrong phone
and malformed input all produce the SAME 303 back to the page (?trn=1): no oracle about
which half failed. A correct pair writes a one-time, five-minute lookup row and
redirects with ?tr=<token> (the database keeps only the token's SHA-256), so the code
and the phone never appear in a URL, a log or browser history. The block renderer
(next slice) reads the result through consume_lookup, which spends the token: a
refreshed or shared link shows nothing.

Nothing but the public minimum ever leaves, and the module builds it (a repair ticket's
device label, the step it reached and its name, the public note, the last update date).
Customer name, phone, internal note and every other column stay on the server.
"""
import hashlib
import re
import secrets
import time

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.client_ip import client_ip
from app.core.ratelimit import BoundedHits
from app.db.base import get_db
from app.framework import tracking
from app.platform.site.tracking import has_block as _has_block
from app.platform.tenancy.context import bind_tenant, bound_tenant_id, current_tenant_id

from .. import ratelimit
from ..limits import TooMany, until_next
from .public_pages import _SLUG_RE, _activation, _not_found, _public_host, _workspace_gate

router = APIRouter(tags=["Public site maintenance tracking"])


_TRACK_RATE_WINDOW_SECONDS = 60
_TRACK_RATE_MAX_REQUESTS = 5
_track_hits = BoundedHits()

# A lookup posts a code and a phone: well under 1 KB.
_MAX_BODY_BYTES = 2048
_POST_KEYS = {"code", "phone"}
_PHONE_MIN_DIGITS = 3
_PHONE_MAX_CHARS = 32
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")
_TOKEN_TTL_SECONDS = 300
# Answering a price: the page the token was drawn on may stay open while the customer thinks.
_ANSWER_TTL_SECONDS = 1800
_ANSWERS = ("approved", "declined")
# What a token's `record` says it is for, after the record itself: the answer to the price a result
# showed, and the result shown after an answer (which isn't another look-up).
_PRICE, _ANSWERED = ".price", ".answered"


def _track_rate_ok(key: str) -> bool:
    now = time.monotonic()
    hits = [t for t in _track_hits.get(key, []) if now - t < _TRACK_RATE_WINDOW_SECONDS]
    if len(hits) >= _TRACK_RATE_MAX_REQUESTS:
        _track_hits[key] = hits
        return False
    hits.append(now)
    _track_hits[key] = hits
    return True


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


async def _issue(db: AsyncSession, record: str, record_id, ttl: int) -> str:
    """A one-time token to `record_id`; only its hash is stored."""
    token = secrets.token_urlsafe(32)
    await db.execute(text(
        "INSERT INTO site_track_tokens (tenant_id, token_hash, record, record_id, expires_at)"
        " VALUES (:tid, :h, :rec, :rid, now() + (:ttl * interval '1 second'))"
    ), {"tid": bound_tenant_id(), "h": _token_hash(token), "rec": record, "rid": record_id, "ttl": ttl})
    return token


async def _spend(db: AsyncSession, token, answers: bool):
    """The row of a one-time token, spent, or None. The conditional UPDATE is what makes the token
    single-use under concurrency; an expired, spent, unknown or malformed token is the same None, and
    so is a token to a result where one to an answer is asked for (or the other way round)."""
    if not isinstance(token, str) or not _TOKEN_RE.fullmatch(token):
        return None
    return (await db.execute(text(
        "UPDATE site_track_tokens SET used_at = now()"
        " WHERE tenant_id = :tid AND token_hash = :h AND used_at IS NULL AND expires_at > now()"
        " AND (record LIKE :price) = :answers RETURNING record, record_id"
    ), {"tid": bound_tenant_id(), "h": _token_hash(token), "price": f"%{_PRICE}", "answers": answers})).first()


async def consume_lookup(db: AsyncSession, token) -> dict | None:
    """Spend a one-time result token and return the public view, or None.

    Must run with the tenant already bound. A view whose price waits for the customer carries the
    one-time token that answers it (`answer_token`): it names that price, so an answer is to the
    amount this page shows and to no other."""
    spent = await _spend(db, token, answers=False)
    if spent is None:
        return None
    record = spent.record.partition(".")[0]
    owner = await tracking.tracker(db, record)
    view = await owner.visitor_view(db, spent.record_id) if owner is not None else None
    price = (view or {}).get("price")
    if price and price["state"] == "asked" and owner.answer_price is not None:
        view["answer_token"] = await _issue(db, record + _PRICE, price["id"], _ANSWER_TTL_SECONDS)
    return view


async def _find(db: AsyncSession, code: str, phone: str):
    """(record, id) of the record the code and the phone open, in any active module that has one."""
    for owner in await tracking.trackers(db):
        record_id = await owner.find(db, code, phone)
        if record_id is not None:
            return owner.record, record_id
    return None


async def _checked(slug: str, page_path: str, request: Request, kind: str = "track") -> str:
    """The host of a post a visitor of this site's own page may send: the workspace's host, the page's
    origin, a small body, and not too many of its `kind`: a customer who mistyped the code a few times
    can still answer the price they then found."""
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
    client = client_ip(request)
    track_key = f"{kind}:{client}:{host}:{slug}"
    if not await ratelimit.allow(track_key, _TRACK_RATE_WINDOW_SECONDS, _TRACK_RATE_MAX_REQUESTS,
                                 lambda: _track_rate_ok(track_key)):
        raise TooMany(slug, page_path, until_next(_TRACK_RATE_WINDOW_SECONDS))
    return host


def _back_to(slug: str, page_path: str, request: Request):
    """extra query -> the redirect to the tracking page, in the language it was read in."""
    lang = request.query_params.get("lang")
    lang_part = f"lang={lang}" if isinstance(lang, str) and _SLUG_RE.fullmatch(lang) else ""

    def back_to(extra: str) -> RedirectResponse:
        q = "&".join(p for p in (extra, lang_part) if p)
        return RedirectResponse(f"/site/{slug}/{page_path}" + (f"?{q}" if q else ""),
                                status_code=303)
    return back_to


async def _posted(request: Request, expected: set[str]) -> dict[str, str] | None:
    """The form's text fields when they are exactly `expected`, each once; None otherwise (or when the
    honeypot is filled)."""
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
    if posted.get("website"):
        return None
    keys = [k for k, _ in posted.multi_items() if k != "website"]
    if len(set(keys)) != len(keys) or set(keys) != expected or any(not isinstance(posted.get(k), str) for k in keys):
        return None
    return {k: posted.get(k) for k in keys}


async def _tracking_page(db: AsyncSession, host: str, slug: str, page_path: str):
    """Bind the workspace of the live page the form was on; the page must hold the tracking block. The
    caller clears the binding."""
    row = await _activation(db, host, slug, page_path)
    if row is None or row.tstatus != "active":
        raise _not_found()
    await bind_tenant(db, row.tid)
    page = (await db.execute(text(
        "SELECT id, published_tree FROM site_pages"
        " WHERE tenant_id = :tid AND slug = :p AND status = 'published' AND published_tree IS NOT NULL"
    ), {"tid": row.tid, "p": page_path})).first()
    if page is None or not _has_block(page.published_tree):
        raise _not_found()


@router.post("/track/{slug}/{page_path}")
async def track_lookup(slug: str, page_path: str, request: Request,
                       db: AsyncSession = Depends(get_db)):
    host = await _checked(slug, page_path, request)
    back_to = _back_to(slug, page_path, request)
    not_found = back_to("trn=1")
    posted = await _posted(request, _POST_KEYS)
    if posted is None:
        return not_found
    code = posted["code"].strip().upper()
    phone = tracking.digits(posted["phone"][:_PHONE_MAX_CHARS])
    if not tracking.is_code(code) or len(phone) < _PHONE_MIN_DIGITS:
        return not_found

    try:
        await _tracking_page(db, host, slug, page_path)
        found = await _find(db, code, phone)
        if found is None:
            return not_found
        token = await _issue(db, *found, _TOKEN_TTL_SECONDS)
        await db.commit()
        return back_to(f"tr={token}")
    finally:
        current_tenant_id.set(None)


@router.post("/track/{slug}/{page_path}/answer")
async def answer_price(slug: str, page_path: str, request: Request,
                       db: AsyncSession = Depends(get_db)):
    """The customer approves or declines the price their result showed. Its one-time token is the only
    authority: it names that exact price. A price that changed since isn't answered; the page then shows
    the new one and asks about it. A token spent or out of time sends them back to the look-up."""
    host = await _checked(slug, page_path, request, "track-answer")
    back_to = _back_to(slug, page_path, request)
    expired = back_to("tre=1")
    posted = await _posted(request, {"token", "answer"})
    if posted is None or posted["answer"] not in _ANSWERS:
        return expired

    try:
        await _tracking_page(db, host, slug, page_path)
        spent = await _spend(db, posted["token"], answers=True)
        record = spent.record.partition(".")[0] if spent is not None else ""
        owner = await tracking.tracker(db, record) if record else None
        done = (await owner.answer_price(db, spent.record_id, posted["answer"])
                if owner is not None and owner.answer_price is not None else None)
        if done is None:
            return expired
        record_id, taken = done
        token = await _issue(db, record + _ANSWERED, record_id, _TOKEN_TTL_SECONDS)
        await db.commit()
        return back_to(f"tr={token}" + ("" if taken else "&trc=1"))
    finally:
        current_tenant_id.set(None)
