"""Visitor form submissions: the POST side of the form block (contact-form V1).

Same trust boundary as the visitor pages (public_pages.py): the exact host must
match the configured PUBLIC_SITE_HOST, an enabled site_activation row must exist
for the exact (host, slug, page_path) triple, and the page must be published.
On top of that the node id must resolve to an actual form block inside the
page's published tree - the URL path alone never authorizes a write - and the
posted keys must be exactly the fields that block had enabled, each length-capped
at the renderer's own limits. A hidden honeypot field ("website") answers bots
with a fake success and stores nothing.

A form that shows both a phone and an email field takes either one: at least one
must be given, and a phone that is given must be one the shop can call back
(countries/phone.py: a landline or a number from abroad will do, "123" won't).
Otherwise the visitor goes back to the form with ?form_error=<node>, reads what to
fix at the field, and finds what they wrote still there (checkout_cookie.py). A
form without a phone field keeps the email required.

A `form` section of a page built from sections (ADR-021, PLAN M1-23c) posts here too, named by its section id:
its fields, their rules and what is kept are app/platform/site/form_posts.py's. What a visitor has to correct
comes back as the same page, 422, with each problem at its field and every word kept, since a redirect would
lose what they wrote; a form that was sent answers 303 as above. The runtime's `forms` module asks for JSON and
gets {"sent": true} or {"errors": {field: problem}}.

Anonymous rate limit: a stricter fixed window than the page route, keyed per
(client IP, host, page, node). In-memory, so per-instance on serverless; it
blunts abuse, it is not a global quota.
"""
import re
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.client_ip import client_ip
from app.core.ratelimit import BoundedHits
from app.db.base import get_db
from app.framework.manifest import PAGE_LANGUAGE, PAGE_NODE_ID
from app.platform.settings import countries
from app.platform.settings.countries import phone as country_phone
from app.platform.site import addresses, arrivals, form_posts
from app.platform.site.models import SiteFormSubmission
from app.platform.site.sections.kinds import SECTION_ID
from app.platform.tenancy.context import bind_tenant, current_tenant_id

from .. import checkout_cookie, ratelimit
from ..limits import TooMany, until_next
from .public_pages import (_SECTION_HEADERS, _SLUG_RE, _activation, _not_found, _page_languages, _public_host,
                           _workspace_gate, _workspace_label, section_page, wants_json)

router = APIRouter(tags=["Public site forms"])

_FORM_RATE_WINDOW_SECONDS = 60
_FORM_RATE_MAX_REQUESTS = 10
_form_hits = BoundedHits()

# A rendered form posts a few short fields: under ~2.5 KB. Anything larger is
# not a visitor message; the bound is enforced on the declared length before
# the body is read at all.
_MAX_BODY_BYTES = 16384
# A `form` section may ask for more: twelve fields, two thousand letters in the long ones.
_SECTION_BODY_BYTES = 65536

# Server-side caps mirror the rendered maxlengths; email's is the RFC 5321
# address limit, the rest are the block schema's own content caps.
_FIELD_CAPS = {"name": 120, "email": 254, "phone": 40, "message": 2000}
# What a refused form shows again of what the visitor typed; `node` says which form of the page it was.
TYPED_LIMITS = {"node": 32, **_FIELD_CAPS}
_EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]+$")


def _form_rate_ok(key: str) -> bool:
    now = time.monotonic()
    hits = [t for t in _form_hits.get(key, []) if now - t < _FORM_RATE_WINDOW_SECONDS]
    if len(hits) >= _FORM_RATE_MAX_REQUESTS:
        _form_hits[key] = hits
        return False
    hits.append(now)
    _form_hits[key] = hits
    return True


def _find_form(node, node_id: str):
    """The form block with this id anywhere in the published tree, or None."""
    if isinstance(node, dict):
        if node.get("type") == "form" and node.get("id") == node_id:
            return node
        for child in node.get("children") or []:
            found = _find_form(child, node_id)
            if found is not None:
                return found
    return None


def _enabled_fields(form_node: dict) -> list[str]:
    """Exactly the payload keys the rendered form can post: name/phone only when
    the block's desktop settings (the visitor route's single render) show them,
    email unless field_email is explicitly false, and message always."""
    settings = (form_node.get("settings") or {}).get("desktop") or {}
    fields = []
    if settings.get("field_name"):
        fields.append("name")
    if settings.get("field_email") is not False:
        fields.append("email")
    if settings.get("field_phone"):
        fields.append("phone")
    fields.append("message")
    return fields


def _form_content(tree, section_id: str) -> dict | None:
    """The content of this page's section of that id, in its type's current shape, when it is one a visitor posts."""
    from app.platform.site.documents import is_schema2
    from app.platform.site.sections import registry
    from app.platform.site.sections.validate import upgrade_section

    if not is_schema2(tree):
        return None
    found = next((s for s in tree.get("sections") or [] if isinstance(s, dict) and s.get("id") == section_id), None)
    kind = registry().types.get(found.get("type")) if found else None
    return upgrade_section(kind, found).get("content") or {} if kind and "sent" in kind.states else None


async def _section_form(db: AsyncSession, request: Request, row, posted, slug: str, page_path: str, section_id: str,
                        asked: str | None):
    page = (await db.execute(text(
        "SELECT id, slug, is_home, COALESCE(published_titles, titles) AS titles, published_tree FROM site_pages"
        " WHERE tenant_id = :tid AND slug = :p AND kind = 'page' AND status = 'published' AND published_tree IS NOT NULL"
    ), {"tid": row.tid, "p": page_path})).first()
    from website_api.tryout import in_new_look, tried_site
    tried = await tried_site(db, request, row, _public_host(request), slug) if page is not None else None
    page = in_new_look(tried, request, page, page_path)
    content = _form_content(page.published_tree, section_id) if page is not None else None
    if content is None:
        raise _not_found()
    keys = [k for k, _ in posted.multi_items() if k != "website"]
    if len(set(keys)) != len(keys) or set(keys) - {f["id"] for f in form_posts.fields_of(content)} \
            or not all(isinstance(posted.get(k), str) for k in keys):
        raise HTTPException(400, "Invalid form submission")

    languages = await _page_languages(db, page)
    lang = asked if asked in languages[1:] else None
    here = f"/site/{slug}" + ("" if page.is_home else f"/{page_path}") + (f"?lang={lang}" if lang else "")
    payload, state = form_posts.read(content, {k: posted.get(k) for k in keys}, country=getattr(row, "country", None))
    if state.errors:
        if wants_json(request):
            return JSONResponse({"errors": dict(state.errors)}, 422)
        if _workspace_label(_public_host(request)) == slug:
            # The form posts to its route's own address; the page's links are the shop's clean ones.
            request.scope[addresses.CLEAN] = addresses.clean_location(here, slug)
        html = await section_page(db, request, row, page, slug, page_path, lang=lang, at_root=bool(page.is_home),
                                  forms={section_id: state}, tried=tried)
        return HTMLResponse(html, 422, headers=_SECTION_HEADERS)

    submission = SiteFormSubmission(page_id=page.id, block_id=section_id, payload=payload)
    db.add(submission)
    await arrivals.tell(db, row.tid, "message", submission)
    await db.commit()
    if wants_json(request):
        return JSONResponse({"sent": True})
    # The message that says so has the focus, wherever on the page it is.
    return RedirectResponse(f"{here}{'&' if lang else '?'}form_sent={section_id}#{section_id}-sent", status_code=303)


@router.post("/forms/{slug}/{page_path}/{node_id}")
async def submit_form(slug: str, page_path: str, node_id: str, request: Request,
                      db: AsyncSession = Depends(get_db)):
    host = _public_host(request)
    _workspace_gate(host, slug)
    if not _SLUG_RE.fullmatch(slug) or not _SLUG_RE.fullmatch(page_path):
        raise _not_found()
    in_section = SECTION_ID.fullmatch(node_id) is not None
    if not in_section and not PAGE_NODE_ID.fullmatch(node_id):
        raise _not_found()
    # Cross-site POST boundary (CSP's form-action limits where OUR pages post;
    # it says nothing about who posts TO us). A browser form post always sends
    # Origin; a cross-site forgery carries the attacker's origin. Only the
    # activation host's own origin may submit. An absent Origin (curl, privacy
    # strips) still faces the rate limit, honeypot and exact-key validation.
    origin = request.headers.get("origin")
    if origin is not None and origin.strip().lower() not in (
            f"https://{host}", f"http://{host}"):
        raise _not_found()
    most = _SECTION_BODY_BYTES if in_section else _MAX_BODY_BYTES
    length = request.headers.get("content-length")
    if length is not None:
        try:
            if int(length) > most:
                raise _not_found()
        except ValueError:
            raise _not_found() from None
    client = client_ip(request)
    visitor_key = f"{client}:{host}:{slug}:{page_path}:{node_id}"
    if not await ratelimit.allow(visitor_key, _FORM_RATE_WINDOW_SECONDS, _FORM_RATE_MAX_REQUESTS,
                                 lambda: _form_rate_ok(visitor_key)):
        raise TooMany(slug, page_path, until_next(_FORM_RATE_WINDOW_SECONDS))

    lang = request.query_params.get("lang")
    lang_suffix = ""
    if isinstance(lang, str) and PAGE_LANGUAGE.fullmatch(lang):
        lang_suffix = f"&lang={lang}"
    # Honeypot and malformed posts get the same redirect a real submission gets:
    # no signal back about what was rejected.
    sent_redirect = RedirectResponse(
        f"/site/{slug}/{page_path}?form_sent={node_id}{lang_suffix}#mz-f-{node_id}-sent", status_code=303)
    if in_section and wants_json(request):
        sent_redirect = JSONResponse({"sent": True})

    # The declared Content-Length above is only a fast pre-read rejection; it
    # can be absent (chunked) or understated. The real cap is enforced on the
    # streamed bytes themselves before the form is parsed.
    received = bytearray()
    async for chunk in request.stream():
        received.extend(chunk)
        if len(received) > most:
            raise _not_found()
    request._body = bytes(received)
    try:
        posted = await request.form()
    except Exception:
        return sent_redirect
    if posted.get("website"):
        return sent_redirect

    row = await _activation(db, host, slug, page_path)
    if row is None or row.tstatus != "active":
        raise _not_found()

    try:
        await bind_tenant(db, row.tid)
        if in_section:
            return await _section_form(db, request, row, posted, slug, page_path, node_id, lang)
        page = (await db.execute(text(
            "SELECT id, is_home, published_tree FROM site_pages"
            " WHERE tenant_id = :tid AND slug = :p AND status = 'published' AND published_tree IS NOT NULL"
        ), {"tid": row.tid, "p": page_path})).first()
        if page is None:
            raise _not_found()
        form_node = _find_form(page.published_tree, node_id)
        if form_node is None:
            raise _not_found()

        allowed = _enabled_fields(form_node)
        # Duplicated keys (email=x&email=y) are not a browser form's doing:
        # refuse them rather than guess which value the visitor meant.
        keys = [k for k, _ in posted.multi_items() if k != "website"]
        if len(set(keys)) != len(keys) or set(keys) != set(allowed):
            raise HTTPException(400, "Invalid form submission")
        either = "phone" in allowed and "email" in allowed
        payload = {}
        for key in allowed:
            value = posted.get(key)
            if not isinstance(value, str):
                raise HTTPException(400, "Invalid form submission")
            value = value.strip()[: _FIELD_CAPS[key]]
            if key == "message" and not value:
                raise HTTPException(400, "Invalid form submission")
            if key == "email" and (value or not either) and not _EMAIL_RE.fullmatch(value):
                raise HTTPException(400, "Invalid form submission")
            payload[key] = value

        clean = _workspace_label(host) is not None

        def back(field: str) -> RedirectResponse:
            answer = RedirectResponse(
                f"/site/{slug}/{page_path}?form_error={node_id}{'&form_field=phone' if field == 'phone' else ''}{lang_suffix}"
                f"#mz-f-{node_id}-{field}", status_code=303)
            where = checkout_cookie.paths(slug, page_path, clean=clean, lang=lang, home=clean and bool(getattr(page, "is_home", False)))
            checkout_cookie.keep(answer, request, {"node": node_id, **payload}, where, checkout_cookie.FORM)
            return answer

        if payload.get("phone"):
            if country_phone.callable_number(payload["phone"], countries.known(getattr(row, "country", None))) is None:
                return back("phone")
        elif either and not payload["email"]:
            return back("email")
        elif "phone" in allowed and not either:
            return back("phone")

        submission = SiteFormSubmission(page_id=page.id, block_id=node_id, payload=payload)
        db.add(submission)
        await arrivals.tell(db, row.tid, "message", submission)
        await db.commit()
        checkout_cookie.wipe(sent_redirect, request, slug, page_path, clean=clean, name=checkout_cookie.FORM)
        return sent_redirect
    finally:
        current_tenant_id.set(None)
