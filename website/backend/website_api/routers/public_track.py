"""Visitor repair tracking: the POST lookup of the maintenance block (design D4).

Same trust boundary as the cart and form endpoints: the exact host must match the
configured PUBLIC_SITE_HOST, an enabled site_activation row must exist for the exact
(host, slug, page_path) triple, the page must be published and its published tree
must contain a maintenance_track block, only the activation host's own origin may
submit, the body is length-capped, a honeypot answers bots with the not-found answer,
and posts are rate-limited per (client IP, host, slug) at the checkout's shape
(5 posts / 60 s, in-memory, per instance).

The visitor posts a tracking code and the phone number the merchant booked the device
under. The phone is reduced to digits and compared exactly. Wrong code, wrong phone
and malformed input all produce the SAME 303 back to the page (?trn=1): no oracle about
which half failed. A correct pair writes a one-time, five-minute lookup row and
redirects with ?tr=<token> (the database keeps only the token's SHA-256), so the code
and the phone never appear in a URL, a log or browser history. The block renderer
(next slice) reads the result through consume_lookup, which spends the token: a
refreshed or shared link shows nothing.

Nothing but the public minimum ever leaves: device label, the step it reached on the
workspace's repair ticket stages as visitors see them (position, total and name), public
note and the last update date. Customer name, phone, internal note and every other column
stay on the server.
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
from app.framework import stages as S
from app.platform.tenancy.context import bind_tenant, bound_tenant_id, current_tenant_id

from .. import ratelimit
from ..limits import TooMany, until_next
from .public_pages import _SLUG_RE, _activation, _not_found, _public_host, _workspace_gate

router = APIRouter(tags=["Public site maintenance tracking"])

BLOCK_TYPE = "maintenance_track"

_TRACK_RATE_WINDOW_SECONDS = 60
_TRACK_RATE_MAX_REQUESTS = 5
_track_hits = BoundedHits()

# A lookup posts a code and a phone: well under 1 KB.
_MAX_BODY_BYTES = 2048
_POST_KEYS = {"code", "phone"}
_CODE_RE = re.compile(r"^MNT-[0-9A-HJKMNP-TV-Z]{8}$")
_PHONE_MIN_DIGITS = 3
_PHONE_MAX_CHARS = 32
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")
_TOKEN_TTL_SECONDS = 300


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


def _digits(value: str) -> str:
    """Arabic-Indic and Persian digits count as their ASCII twins."""
    out = []
    for ch in value:
        if ch.isdigit():
            try:
                out.append(str(int(ch)))
            except ValueError:
                continue
    return "".join(out)


def _has_block(node) -> bool:
    if isinstance(node, dict):
        if node.get("type") == BLOCK_TYPE:
            return True
        return any(_has_block(c) for c in (node.get("children") or []))
    return False


def public_view(stages: list[dict], stage: str, cancelled: bool, device_label: str, public_note,
                updated_at, tracking_code: str | None = None) -> dict:
    """The only shape a visitor ever receives (D4). The step is the workspace's repair ticket
    stages as visitors see them (app/framework/stages.py): the rail's steps, the one reached,
    and the name of the stage they read (renamed in Settings › Stages, or the activity's own).
    The ticket's code, which the visitor typed, tells two devices apart."""
    rail = S.rail(stages, stage)
    shown = S.for_customer(stages, stage)
    cancelled = cancelled or rail["cancelled"]
    position = next((i + 1 for i, st in enumerate(rail["steps"]) if st["current"]), None)
    return {
        "device_label": device_label,
        "tracking_code": tracking_code,
        "step_key": "cancelled" if cancelled else (shown["id"] if shown else stage),
        "step_name": shown["name"] if shown else None,
        "step_name_en": shown["name_en"] if shown else None,
        "step_position": None if cancelled else position,
        "step_total": len(rail["steps"]),
        "public_note": public_note or None,
        "updated_on": updated_at.date().isoformat() if updated_at else None,
    }


async def consume_lookup(db: AsyncSession, token) -> dict | None:
    """Spend a one-time result token and return the public view, or None.

    Must run with the tenant already bound. The conditional UPDATE is what makes the
    token single-use under concurrency; an expired, spent, unknown or malformed token
    is the same None."""
    if not isinstance(token, str) or not _TOKEN_RE.fullmatch(token):
        return None
    spent = (await db.execute(text(
        "UPDATE site_maintenance_lookups SET used_at = now()"
        " WHERE tenant_id = :tid AND token_hash = :h AND used_at IS NULL AND expires_at > now()"
        " RETURNING request_id"
    ), {"tid": bound_tenant_id(), "h": _token_hash(token)})).first()
    if spent is None:
        return None
    row = (await db.execute(text(
        "SELECT tracking_code, stage, cancelled_at, device_label, public_note, updated_at, created_at"
        " FROM site_maintenance_requests WHERE id = :id"
    ), {"id": spent.request_id})).first()
    if row is None:
        return None
    return public_view(await S.stages_for(db, "repair_ticket"), row.stage, row.cancelled_at is not None,
                       row.device_label, row.public_note, row.updated_at or row.created_at, row.tracking_code)


@router.post("/track/{slug}/{page_path}")
async def track_lookup(slug: str, page_path: str, request: Request,
                       db: AsyncSession = Depends(get_db)):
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
    track_key = f"track:{client}:{host}:{slug}"
    if not await ratelimit.allow(track_key, _TRACK_RATE_WINDOW_SECONDS, _TRACK_RATE_MAX_REQUESTS,
                                 lambda: _track_rate_ok(f"{client}:{host}:{slug}")):
        raise TooMany(slug, page_path, until_next(_TRACK_RATE_WINDOW_SECONDS))

    lang = request.query_params.get("lang")
    lang_part = f"lang={lang}" if isinstance(lang, str) and _SLUG_RE.fullmatch(lang) else ""

    def back_to(extra: str) -> RedirectResponse:
        q = "&".join(p for p in (extra, lang_part) if p)
        return RedirectResponse(f"/site/{slug}/{page_path}" + (f"?{q}" if q else ""),
                                status_code=303)

    not_found = back_to("trn=1")

    received = bytearray()
    async for chunk in request.stream():
        received.extend(chunk)
        if len(received) > _MAX_BODY_BYTES:
            raise _not_found()
    request._body = bytes(received)
    try:
        posted = await request.form()
    except Exception:
        return not_found
    if posted.get("website"):
        return not_found

    keys = [k for k, _ in posted.multi_items() if k != "website"]
    if len(set(keys)) != len(keys) or set(keys) != _POST_KEYS:
        return not_found
    code_raw, phone_raw = posted.get("code"), posted.get("phone")
    if not isinstance(code_raw, str) or not isinstance(phone_raw, str):
        return not_found
    code = code_raw.strip().upper()
    phone = _digits(phone_raw[:_PHONE_MAX_CHARS])
    if not _CODE_RE.fullmatch(code) or len(phone) < _PHONE_MIN_DIGITS:
        return not_found

    row = await _activation(db, host, slug, page_path)
    if row is None or row.tstatus != "active":
        raise _not_found()

    try:
        await bind_tenant(db, row.tid)
        page = (await db.execute(text(
            "SELECT id, published_tree FROM site_pages"
            " WHERE tenant_id = :tid AND slug = :p AND status = 'published' AND published_tree IS NOT NULL"
        ), {"tid": row.tid, "p": page_path})).first()
        if page is None or not _has_block(page.published_tree):
            raise _not_found()
        req = (await db.execute(text(
            "SELECT id, customer_phone FROM site_maintenance_requests"
            " WHERE tenant_id = :tid AND tracking_code = :c"
        ), {"tid": row.tid, "c": code})).first()
        if req is None or not secrets.compare_digest(
                _digits(req.customer_phone).encode(), phone.encode()):
            return not_found
        token = secrets.token_urlsafe(32)
        await db.execute(text(
            "INSERT INTO site_maintenance_lookups (tenant_id, token_hash, request_id, expires_at)"
            " VALUES (:tid, :h, :rid, now() + (:ttl * interval '1 second'))"
        ), {"tid": row.tid, "h": _token_hash(token), "rid": req.id, "ttl": _TOKEN_TTL_SECONDS})
        await db.commit()
        return back_to(f"tr={token}")
    finally:
        current_tenant_id.set(None)
