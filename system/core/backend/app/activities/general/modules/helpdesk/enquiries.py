"""Website enquiries: a visitor's request for a service, as Help Desk work intake.

The parent reading (2026-12-05): a request from a published site is an enquiry,
not an order. It carries who asked, how to reach them, which published service
they picked and what they want. It has no price, no line items, no payment and
no order row: the offering's starting amount is a presentation floor on the site
and is never copied here as a payable total.

Dedupe: the same phone asking for the same service inside a short window is one
enquiry. The visitor gets the same success page either way, so a retry or a
double tap never shows them an error and never leaves the merchant two identical
rows to call. Matching uses the single site-wide phone rule
(app/platform/site/phone_match.py): the digits, last ten.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.platform.site.phone_match import PHONE_TAIL_DIGITS, phone_digits

from .models import HelpdeskEnquiry

# Long enough to absorb a reload, a double tap or a slow retry; short enough that
# a genuine second request the same day still lands.
DEDUPE_WINDOW_MINUTES = 30

NAME_MAX = 120
PHONE_MAX = 40
NOTE_MAX = 2000
SERVICE_NAME_MAX = 256

# Native enquiry states. An enquiry is worked by a person, so the module never
# invents a booking, dispatch or invoicing state for it.
STATUSES = ("new", "contacted", "closed")


def project(row: HelpdeskEnquiry) -> dict:
    return {
        "id": str(row.id),
        "reference": row.reference,
        "name": row.name,
        "phone": row.phone,
        "service_id": str(row.offering_id) if row.offering_id else None,
        "service_name": row.service_name,
        "note": row.note,
        "status": row.status,
        "source": row.source,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "work_source": row.work_source,
        "work_reference": row.work_reference,
    }


async def offering_names(db, tenant_id, rows) -> dict[str, dict]:
    """The offerings these enquiries picked, by id: {"name": ..., "name_en": ...}.

    service_name is what the visitor read on the page (Arabic or English, whichever
    page they were on). The ERP reads the offering's own names next to it so a person
    sees the service in the ERP's language. An offering that was since removed simply
    has no entry and the screen keeps the stored name.
    """
    from .models import HelpdeskOffering
    ids = {r.offering_id for r in rows if r.offering_id is not None}
    if not ids:
        return {}
    found = (await db.execute(select(HelpdeskOffering.id, HelpdeskOffering.name, HelpdeskOffering.name_en)
             .where(HelpdeskOffering.tenant_id == tenant_id, HelpdeskOffering.id.in_(ids)))).all()
    return {str(oid): {"name": name or "", "name_en": name_en or ""} for oid, name, name_en in found}


def reference_for(enquiry_id: uuid.UUID) -> str:
    """A short human reference the merchant can read over the phone."""
    return "ENQ-" + enquiry_id.hex[:10].upper()


def validate_enquiry(*, name, phone, note="", service_name=""):
    """The input rules for one enquiry, with no database access and no write.

    create_enquiry calls this before it touches the database, so the rules cannot drift
    from what a stored enquiry actually accepted. The public request route's validate-only
    path calls the same function to answer "would this be accepted?" without storing
    anything. Returns the cleaned values; raises ValueError on anything it refuses, and the
    message names the field it is about ("phone too short").
    """
    name = (name or "").strip()
    if not name:
        raise ValueError("name required")
    if len(name) > NAME_MAX:
        raise ValueError("name too long")
    phone = (phone or "").strip()
    if len(phone) > PHONE_MAX:
        raise ValueError("phone too long")
    tail = phone_digits(phone)
    if not tail:
        raise ValueError("phone too short")
    note = (note or "").strip()
    if len(note) > NOTE_MAX:
        raise ValueError("note too long")
    service_name = (service_name or "").strip()
    if len(service_name) > SERVICE_NAME_MAX:
        raise ValueError("service name too long")
    if len(tail) != PHONE_TAIL_DIGITS:  # defensive: phone_digits contract
        raise ValueError("phone too short")
    return name, phone, tail, note, service_name


async def create_enquiry(db, *, tenant_id, name, phone, note="", offering_id=None,
                         service_name="", page_id=None, block_id=None,
                         source="website", now=None):
    """Store one enquiry, or replay the identical one already open.

    Returns (row, replayed). Raises ValueError on input the caller should have
    validated: a blank name, a phone too short to match on, an over-long field.
    The caller owns authorization; this only writes.
    """
    if tenant_id is None:
        raise ValueError("tenant required")
    name, phone, tail, note, service_name = validate_enquiry(
        name=name, phone=phone, note=note, service_name=service_name)

    moment = now or datetime.now(timezone.utc)
    window_start = moment - timedelta(minutes=DEDUPE_WINDOW_MINUTES)
    prior_query = select(HelpdeskEnquiry).where(
        HelpdeskEnquiry.tenant_id == tenant_id,
        HelpdeskEnquiry.phone_tail == tail,
        HelpdeskEnquiry.created_at >= window_start,
    )
    if offering_id is None:
        prior_query = prior_query.where(HelpdeskEnquiry.offering_id.is_(None))
    else:
        prior_query = prior_query.where(HelpdeskEnquiry.offering_id == offering_id)
    prior = (await db.execute(
        prior_query.order_by(HelpdeskEnquiry.created_at.desc()).limit(1))).scalars().first()
    if prior is not None:
        return prior, True

    enquiry_id = uuid.uuid4()
    row = HelpdeskEnquiry(
        id=enquiry_id,
        tenant_id=tenant_id,
        reference=reference_for(enquiry_id),
        name=name,
        phone=phone,
        phone_tail=tail,
        offering_id=offering_id,
        service_name=service_name,
        note=note,
        status="new",
        source=source,
        page_id=page_id,
        block_id=block_id,
        created_at=moment,
    )
    db.add(row)
    await db.flush()
    return row, False


# Status changes are a person recording what they did. Nothing here creates a
# booking, a work order or an invoice: the enquiry only moves along this map.
TRANSITIONS = {"new": ("contacted", "closed"), "contacted": ("closed",), "closed": ()}


class TransitionRefused(Exception):
    """The requested status is not reachable from the current one."""


def apply_transition(row: HelpdeskEnquiry, target: str) -> str | None:
    """Move row to target. Returns the previous status, or None when it already
    sits there (a repeated click is a no-op, never a second audit entry)."""
    if target not in ("contacted", "closed"):
        raise TransitionRefused("unknown status")
    if row.status == target:
        return None
    if target not in TRANSITIONS.get(row.status, ()):
        raise TransitionRefused(f"{row.status} -> {target}")
    previous = row.status
    row.status = target
    return previous


async def create_work_from_enquiry(db, *, user, enquiry_id, operation_id, unit_id, category):
    """Turn one enquiry into a property request through the existing work intake.

    The request starts open, with zero cost and no dispatch, exactly like any other
    request made there. Its text is built here from the stored enquiry, never taken
    from the caller. An enquiry gets at most one request: asking again returns the
    one already linked. The caller owns the permission and feature checks.
    """
    from fastapi import HTTPException
    from .intake import create_property_request
    from .schemas import PropertyRequestCreate
    row = (await db.execute(select(HelpdeskEnquiry).where(
        HelpdeskEnquiry.id == enquiry_id, HelpdeskEnquiry.tenant_id == user.tenant_id)
        .with_for_update())).scalars().first()
    if row is None:
        raise HTTPException(404, "Enquiry not found")
    if row.work_id:
        return {"source_module": row.work_source, "source_id": row.work_id,
                "reference": row.work_reference, "enquiry": project(row), "replayed": True}
    if row.status == "closed":
        raise HTTPException(409, "A closed enquiry cannot start new work.")
    lines = [f"{row.reference}"]
    if row.service_name:
        lines.append(row.service_name)
    if row.note:
        lines.append(row.note)
    payload = PropertyRequestCreate(
        operation_id=operation_id, unit_id=unit_id, category=category,
        description="\n".join(lines)[:5000], reported_by=f"{row.name} {row.phone}"[:128])
    result = await create_property_request(db, user=user, payload=payload)
    row.work_source = result["source_module"]
    row.work_id = result["source_id"]
    row.work_reference = result["reference"]
    from app.platform.audit.models import AuditLog
    import json
    db.add(AuditLog(tenant_id=user.tenant_id, action_type="work_request", entity_type="helpdesk_enquiry",
                    entity_id=row.id, user_id=user.id, user_name=user.full_name,
                    details=json.dumps({"reference": row.reference, "work_source": row.work_source,
                                        "work_reference": row.work_reference})))
    return {**result, "enquiry": project(row)}
