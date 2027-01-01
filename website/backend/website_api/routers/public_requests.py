"""Visitor service requests: the POST side of the service_request block.

A request from a published site becomes a Help Desk enquiry (work intake), never an
order: it carries who asked, how to reach them, which published service they picked
and a note. It has no price and no payment. Same trust boundary as the contact form
(public_forms.py): exact host, an enabled activation row for the exact
(host, slug, page_path) triple, a published page, and a node id that resolves to a
real service_request block in that page's published tree.

On top of that:
- the chosen service is never trusted from the body: it must be one of the services
  the merchant published for this site, re-read through the Help Desk module's own
  consent-scoped provider on every post;
- the site must have connected-data access on (the same flag the catalogue needs);
- posted keys are exactly name, phone, service, note, each length-capped;
- a hidden honeypot ("website") answers bots with a fake success and stores nothing;
- anonymous rate limits, counted in the database so instances share them (see ratelimit.py;
  an in-memory counter takes over if the database is unreachable): a strict one per
  (client IP, host, page, node) and a looser one per tenant, so one site cannot be
  flooded into Help Desk through many addresses;
- the same phone asking for the same service inside the dedupe window is one
  enquiry (create_enquiry), and the visitor gets the same success page either way;
- a submit may ask to be validated only, by posting validate_only=1 (or "true"). The route
  then runs every check above and the enquiry's own input rules, and answers with the
  outcome as JSON instead of redirecting, storing nothing. It is a test hook, not a
  user-facing feature: a visitor's form never sends the key, and a value it does not
  recognise is refused outright rather than treated as a normal submit.
"""
import time
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.client_ip import client_ip
from app.core.ratelimit import BoundedHits
from app.db.base import get_db
from app.platform.settings import countries
from app.platform.settings.countries import phone as country_phone
from app.framework.manifest import PAGE_LANGUAGE, PAGE_NODE_ID
from app.platform.site import arrivals
from app.platform.tenancy.context import bind_tenant, current_tenant_id

from .. import ratelimit
from ..limits import TooMany, until_next
from .public_pages import (_SLUG_RE, _activation, _not_found, _page_language, _public_host,
                           _workspace_gate)

router = APIRouter(tags=["Public site service requests"])

_RATE_WINDOW_SECONDS = 60
_RATE_MAX_REQUESTS = 5
_TENANT_WINDOW_SECONDS = 3600
_TENANT_MAX_REQUESTS = 60
_hits = BoundedHits()

_MAX_BODY_BYTES = 16384
_FIELD_CAPS = {"name": 120, "phone": 40, "note": 2000}
_KEYS = {"name", "phone", "service", "note"}
# The one posted key that is not a field: a validate-only submit asks for the outcome and
# no record. Only an explicit, recognised value takes that path.
_VALIDATE_ONLY_KEY = "validate_only"
_VALIDATE_ONLY_VALUES = {"1", "true"}


def _rate_ok(key: str, window: int, limit: int) -> bool:
    now = time.monotonic()
    hits = [t for t in _hits.get(key, []) if now - t < window]
    if len(hits) >= limit:
        _hits[key] = hits
        return False
    hits.append(now)
    _hits[key] = hits
    return True


def _find_request_block(node, node_id: str):
    """The service_request block with this id anywhere in the published tree, or None."""
    if isinstance(node, dict):
        if node.get("type") == "service_request" and node.get("id") == node_id:
            return node
        for child in node.get("children") or []:
            found = _find_request_block(child, node_id)
            if found is not None:
                return found
    return None


def _outcome(errors: list, service: str = "") -> JSONResponse:
    """The answer to a validate-only submit: the same findings the form would show, as data.

    200 either way, because the answer is the outcome rather than a failure of the request;
    the caller reads "valid" and, when it is false, the field each problem belongs to.
    """
    body: dict = {"valid": not errors, "errors": errors}
    if service and not errors:
        body["service"] = service
    return JSONResponse(body)


@router.post("/requests/{slug}/{page_path}/{node_id}")
async def submit_request(slug: str, page_path: str, node_id: str, request: Request,
                         db: AsyncSession = Depends(get_db)):
    host = _public_host(request)
    _workspace_gate(host, slug)
    if not _SLUG_RE.fullmatch(slug) or not _SLUG_RE.fullmatch(page_path):
        raise _not_found()
    if not PAGE_NODE_ID.fullmatch(node_id):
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
    visitor_key = f"{client}:{host}:{slug}:{page_path}:{node_id}"
    if not await ratelimit.allow(visitor_key, _RATE_WINDOW_SECONDS, _RATE_MAX_REQUESTS,
                                 lambda: _rate_ok(visitor_key, _RATE_WINDOW_SECONDS, _RATE_MAX_REQUESTS)):
        raise TooMany(slug, page_path, until_next(_RATE_WINDOW_SECONDS))

    lang = request.query_params.get("lang")
    lang_suffix = ""
    if isinstance(lang, str) and PAGE_LANGUAGE.fullmatch(lang):
        lang_suffix = f"&lang={lang}"
    error_redirect = RedirectResponse(
        f"/site/{slug}/{page_path}?form_error={node_id}{lang_suffix}", status_code=303)
    # A phone problem alone: the form says what to write, from the country profile (E1-03).
    phone_redirect = RedirectResponse(
        f"/site/{slug}/{page_path}?form_error={node_id}&form_field=phone{lang_suffix}", status_code=303)
    sent_redirect = RedirectResponse(
        f"/site/{slug}/{page_path}?form_sent={node_id}{lang_suffix}#mz-f-{node_id}-sent", status_code=303)

    received = bytearray()
    async for chunk in request.stream():
        received.extend(chunk)
        if len(received) > _MAX_BODY_BYTES:
            raise _not_found()
    request._body = bytes(received)
    try:
        posted = await request.form()
    except Exception:
        return sent_redirect
    if posted.get("website"):
        return sent_redirect

    row = await _activation(db, host, slug, page_path)
    if row is None or row.tstatus != "active" or not row.allow_data:
        raise _not_found()
    tenant_key = f"tenant:{row.tid}"
    if not await ratelimit.allow(tenant_key, _TENANT_WINDOW_SECONDS, _TENANT_MAX_REQUESTS,
                                 lambda: _rate_ok(tenant_key, _TENANT_WINDOW_SECONDS, _TENANT_MAX_REQUESTS)):
        raise TooMany(slug, page_path, until_next(_TENANT_WINDOW_SECONDS))

    try:
        await bind_tenant(db, row.tid)
        page = (await db.execute(text(
            "SELECT id, titles, published_tree FROM site_pages"
            " WHERE tenant_id = :tid AND slug = :p AND status = 'published' AND published_tree IS NOT NULL"
        ), {"tid": row.tid, "p": page_path})).first()
        if page is None:
            raise _not_found()
        if _find_request_block(page.published_tree, node_id) is None:
            raise _not_found()

        keys = [k for k, _ in posted.multi_items() if k != "website"]
        if len(set(keys)) != len(keys) or set(keys) - {_VALIDATE_ONLY_KEY} != _KEYS:
            raise HTTPException(400, "Invalid request")
        validate_only = False
        if _VALIDATE_ONLY_KEY in keys:
            asked = posted.get(_VALIDATE_ONLY_KEY)
            if not isinstance(asked, str) or asked.strip().lower() not in _VALIDATE_ONLY_VALUES:
                raise HTTPException(400, "Invalid request")
            validate_only = True
        values = {}
        for key in _KEYS:
            value = posted.get(key)
            if not isinstance(value, str):
                raise HTTPException(400, "Invalid request")
            values[key] = value.strip()
        # Mistakes a visitor can fix come back to the form with a message, not a bare 400.
        # A validate-only submit gets the same findings as a list instead.
        problems: list[dict] = []

        def refuse(field: str, error: str) -> None:
            problems.append({"field": field, "error": error})

        for key, cap in _FIELD_CAPS.items():
            if len(values[key]) > cap:
                refuse(key, "too_long")
        if not values["name"]:
            refuse("name", "required")
        if not values["phone"]:
            refuse("phone", "required")
        elif len(values["phone"]) <= _FIELD_CAPS["phone"]:
            # One shape for every way of writing the number, by the workspace's country profile.
            typed = values["phone"]
            values["phone"] = country_phone.normalize(typed, countries.known(getattr(row, "country", None)))
            if values["phone"] is None:
                values["phone"] = typed
                refuse("phone", "invalid")
        offering_id = None
        if not values["service"]:
            refuse("service", "required")
        else:
            try:
                offering_id = uuid.UUID(values["service"])
            except ValueError:
                refuse("service", "invalid")
        if problems:
            if validate_only:
                return _outcome(problems)
            return phone_redirect if {p["field"] for p in problems} == {"phone"} else error_redirect

        from app.activities.general.modules.helpdesk.enquiries import (
            create_enquiry, validate_enquiry)
        from app.activities.general.modules.helpdesk.storefront.provider import helpdesk_providers
        from app.framework.activation import get_active_modules
        from app.framework.storefront_runtime import SourceContext, SourceUnavailable
        # The service is read in the language the visitor was reading the page in, so the
        # enquiry keeps the name they actually picked. offering_id stays on the row, so
        # the ERP can still show the offering in its own language.
        try:
            ctx = SourceContext(row.tid, _page_language(page.titles, lang),
                                frozenset(await get_active_modules(db)),
                                audience="public")
            published = await helpdesk_providers(db)[0].read(ctx, 24)
        except (SourceUnavailable, ValueError):
            raise _not_found() from None
        chosen = next((i for i in published if isinstance(i, dict)
                       and i.get("item_key") == str(offering_id)), None)
        if chosen is None:
            if validate_only:
                return _outcome([{"field": "service", "error": "unknown"}])
            return error_redirect

        # The enquiry's own input rules, the same function create_enquiry runs before it
        # touches the database: a validate-only answer covers exactly what a real submit would.
        try:
            validate_enquiry(name=values["name"], phone=values["phone"],
                             note=values["note"], service_name=str(chosen.get("name") or ""))
        except ValueError as exc:
            if validate_only:
                field, _, rest = str(exc).partition(" ")
                return _outcome([{"field": field, "error": "_".join(rest.split())}])
            return error_redirect
        if validate_only:
            # Everything above is read-only: no enquiry is created and nothing is committed.
            return _outcome([], service=str(chosen.get("name") or ""))

        try:
            enquiry, _replayed = await create_enquiry(
                db, tenant_id=row.tid, name=values["name"], phone=values["phone"],
                note=values["note"], offering_id=offering_id,
                service_name=str(chosen.get("name") or ""), page_id=page.id,
                block_id=node_id, source="website")
        except ValueError:
            return error_redirect
        if not _replayed:
            await arrivals.tell(db, row.tid, "request", enquiry)
        await db.commit()
        # The reference goes only to the submit that created the row. A dedupe replay
        # gets the plain thank-you, so knowing a phone and a service never reads back
        # that an enquiry exists. The first response already gave the visitor theirs.
        if _replayed:
            return sent_redirect
        return RedirectResponse(
            f"/site/{slug}/{page_path}?form_sent={node_id}&ref={enquiry.reference}{lang_suffix}#mz-f-{node_id}-sent",
            status_code=303)
    finally:
        current_tenant_id.set(None)
