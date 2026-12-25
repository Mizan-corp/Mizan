"""«النهارده في موقعك»: what the published site brought in, for the owner (ADR-017 addendum A1).

`GET /site/simple/today` reads, newest first, what visitors left on the site: website orders,
Help Desk service requests, contact-form messages and repair-tracking lookups. It is a read-only
aggregation over the records the ERP already keeps, and each kind follows the permission of the
screen that already shows it:

| Kind | Record | Seen with | Acted on with (existing endpoint) |
| --- | --- | --- | --- |
| order | `StorefrontOrder` | `site.orders` (Website > orders) | `POST /site/orders/{id}/status` |
| request | `HelpdeskEnquiry` | `helpdesk:view`, Help Desk active | `PATCH /helpdesk/enquiries/{id}/status` (`helpdesk:manage`) |
| message | `SiteFormSubmission` | `site.messages` (Website > messages) | `POST /site/forms/submissions/{id}/read` |
| tracking | `SiteMaintenanceLookup` + its request | `site.orders` (Website > maintenance) | none (look only) |

A kind the user may not see is reported as `allowed: false` with no rows and no counts.

The window is the last seven days, plus anything still waiting on the owner however old (a pending
order, a new request, an unread message), at most 40 rows a kind. "New" means arrived after the
user's own last visit: `POST /site/simple/today/seen {"at"}` moves that marker forward (never back).
It is the only thing this file writes, one StoreSetting row per user
(`site.simple_today_seen.<user id hex>`); there is no new table.
"""
from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.auth.models.user import User
from app.platform.tenancy.context import current_tenant_id
from app.platform.settings.countries import money
from app.platform.site.order_names import english_today, line_arabic, line_english, zone_english

from .kit import whatsapp_digits

router = APIRouter(prefix="/today")

WINDOW_DAYS = 7
PER_KIND = 40
SEEN_PREFIX = "site.simple_today_seen."

# One tap moves an order to its next visible stage (the workspace's stages of website orders,
# ERP-GAPS G3), never to a cancelled one. Only a delivery goes out for delivery.
PICKUP_SKIPS = "out_for_delivery"


def next_order_step(status: str, delivery_type: str | None, stages: list[dict] | None = None) -> str | None:
    """The stage one tap moves the order to; None once it is closed or at the last stage."""
    from app.framework.stages import CLOSED, declared

    stages = stages if stages is not None else declared("website_order", None)
    ids = [st["id"] for st in stages]
    if status not in ids or stages[ids.index(status)]["kind"] in CLOSED:
        return None
    for st in stages[ids.index(status) + 1:]:
        if st.get("hidden") or st["kind"] == "cancelled":
            continue
        if st["id"] == PICKUP_SKIPS and (delivery_type or "delivery") != "delivery":
            continue
        return st["id"]
    return None


def stage_names(stages: list[dict], known: tuple[str, ...] | None = None) -> dict[str, dict]:
    """The stages the screen can't name in its own words: the ones the workspace renamed
    (Settings › Stages), and those of an activity's set the screen doesn't know (`known`: the
    ids it has words for; the website orders' statuses by default)."""
    if known is None:
        from app.activities.general.modules.storefront.service import ORDER_STATUSES as known

    return {st["id"]: {"name": st["name"], "name_en": st["name_en"]} for st in stages
            if st["id"] not in known or st.get("declared", {}).get("name", st["name"]) != st["name"]}


def order_path(status: str, delivery_type: str | None, stages: list[dict]) -> list[str]:
    """The stages one tap after another takes the order through, from where it is."""
    path, at = [], status
    while (at := next_order_step(at, delivery_type, stages)) is not None and at not in path:
        path.append(at)
    return path


def wa_digits(phone: str | None) -> str | None:
    """Digits for https://wa.me/<digits>, or None when the number is too short to be one.

    Visitors type Arabic-Indic digits too; they count as their ASCII twins. Then the kit's own
    rule applies (an Egyptian mobile written locally gets its country code)."""
    ascii_digits = []
    for ch in phone or "":
        if ch == "+":
            ascii_digits.append(ch)
        elif ch.isdigit():
            try:
                ascii_digits.append(str(int(ch)))
            except ValueError:
                continue
    digits = whatsapp_digits("".join(ascii_digits))
    return digits if digits and 8 <= len(digits) <= 15 else None


def customer_lang(*texts: str | None) -> str | None:
    """The language the customer wrote in: Arabic or English letters, whichever there are more of.
    Orders, requests and messages record no page language, so their own words decide; None when
    they hold no letters at all (the screen then uses the site's first language)."""
    arabic = latin = 0
    for text in texts:
        for ch in text or "":
            if "\u0600" <= ch <= "\u06ff":
                arabic += 1
            elif ch.isascii() and ch.isalpha():
                latin += 1
    if not arabic and not latin:
        return None
    return "ar" if arabic >= latin else "en"


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _is_new(at: datetime | None, since: datetime | None) -> bool:
    return bool(at) and (since is None or at > since)


def _tenant() -> uuid.UUID:
    tid = current_tenant_id.get()
    if tid is None:
        raise HTTPException(400, "لا توجد مساحة عمل مرتبطة")
    return tid


async def require_today(db: AsyncSession = Depends(get_db),
                        user: User = Depends(require_perm("site.orders", "site.messages", "helpdesk:view"))) -> User:
    """Anyone who may see at least one kind, in a workspace with the Simple Studio on."""
    from app.platform.site.simple_flag import simple_studio_enabled
    if not await simple_studio_enabled(db):
        raise HTTPException(404, "غير متاح")
    return user


def _seen_key(user: User) -> str:
    if not getattr(user, "id", None):
        raise HTTPException(422, "لازم تكون داخل بحسابك")
    return SEEN_PREFIX + uuid.UUID(str(user.id)).hex


def _parse_seen(value: str | None) -> datetime | None:
    try:
        at = datetime.fromisoformat(json.loads(value)["at"]) if value else None
    except (TypeError, ValueError, KeyError):
        return None
    if at is not None and at.tzinfo is None:
        at = at.replace(tzinfo=UTC)
    return at


async def last_seen(db: AsyncSession, tid: uuid.UUID, user: User) -> datetime | None:
    from app.platform.settings.models import StoreSetting
    if not getattr(user, "id", None):
        return None
    value = await db.scalar(select(StoreSetting.value).where(StoreSetting.tenant_id == tid,
                                                             StoreSetting.key == _seen_key(user)))
    return _parse_seen(value)


async def _stage_notes(db: AsyncSession, orders) -> dict[uuid.UUID, str]:
    """The note the team left when each order moved into the stage it is in now (a cancel's
    reason, a step back's why), one query for the page of orders."""
    from app.framework.stages import StageEvent

    if not orders:
        return {}
    rows = (await db.execute(
        select(StageEvent.record_id, StageEvent.to_stage, StageEvent.internal_note, StageEvent.public_note)
        .where(StageEvent.record == "website_order", StageEvent.record_id.in_([o.id for o in orders]))
        .order_by(StageEvent.record_id, StageEvent.created_at.desc(), StageEvent.id.desc())
        .distinct(StageEvent.record_id))).all()
    status = {o.id: o.status for o in orders}
    return {r.record_id: r.internal_note or r.public_note for r in rows
            if r.to_stage == status.get(r.record_id) and (r.internal_note or r.public_note)}


def _order(o, since, stages: list[dict], names: dict[str, dict], stage_note: str | None = None,
           english=({}, {}, {})) -> dict:
    from app.framework.stages import CLOSED

    # Both names of each line and of the zone (E1-06); the screen shows its language's.
    lines = [{"name": line_arabic(i, english), "name_en": line_english(i, english[0]), "qty": i.quantity}
             for i in (o.items or [])]
    path = order_path(o.status, o.delivery_type, stages)
    at = next((st for st in stages if st["id"] == o.status), None)
    return {
        "kind": "order", "id": str(o.id), "ref": o.order_number, "at": _iso(o.created_at),
        "new": _is_new(o.created_at, since), "status": o.status,
        "next": path[0] if path else None,
        # The next taps' stages, and the names the screen must use for any it can't name itself.
        "path": path, "names": names,
        "waiting": at is not None and at["kind"] not in CLOSED,
        # Money as its exact decimal text ("265.00"), never a JSON number (sf5).
        "amount": money.exact(o.total_amount or 0), "payment": o.payment_method, "paid": o.payment_status == "paid",
        # What the total is made of when a delivery fee applies (ADR-020 P2-D4).
        "subtotal": money.exact(o.subtotal or 0), "fee": money.exact(o.delivery_fee or 0),
        "zone": getattr(o, "zone_name", None),
        "zone_en": zone_english(o, english[1]),
        "name": o.customer_name or "", "phone": o.customer_phone or "", "wa": wa_digits(o.customer_phone),
        # The customer's own note from the checkout, and the team's note on the latest move.
        "address": o.delivery_address, "note": o.notes, "stage_note": stage_note, "lines": lines,
        "delivery": o.delivery_type or "delivery",
        "lang": customer_lang(o.customer_name, o.delivery_address, o.notes),
    }


def _request(r, since, can_act: bool) -> dict:
    nxt = "contacted" if r.status == "new" else None
    return {
        "kind": "request", "id": str(r.id), "ref": r.reference, "at": _iso(r.created_at),
        "new": _is_new(r.created_at, since), "status": r.status, "next": nxt if can_act else None,
        "waiting": r.status == "new",
        "name": r.name or "", "phone": r.phone or "", "wa": wa_digits(r.phone),
        "service": r.service_name or "", "note": r.note or "",
        "lang": customer_lang(r.name, r.note),
    }


def _message(s, slug, since) -> dict:
    payload = s.payload if isinstance(s.payload, dict) else {}
    phone = payload.get("phone") or ""
    return {
        "kind": "message", "id": str(s.id), "ref": None, "at": _iso(s.created_at),
        "new": _is_new(s.created_at, since), "status": "read" if s.read_at else "unread",
        "next": None if s.read_at else "read", "waiting": s.read_at is None,
        "name": payload.get("name") or "", "phone": phone, "wa": wa_digits(phone),
        "email": payload.get("email") or "", "message": payload.get("message") or "", "page": slug,
        "lang": customer_lang(payload.get("name"), payload.get("message")),
    }


def _tracking(lookup, req, times: int, since, names: dict[str, dict] | None = None) -> dict:
    # The request's repair ticket stage; `names` holds the shop's names for the stages the
    # screen's own words (the standard ladder's) can't name.
    step_key = req.stage or "received"
    return {
        "kind": "tracking", "id": str(lookup.id), "ref": req.tracking_code, "at": _iso(lookup.created_at),
        "new": _is_new(lookup.created_at, since), "status": step_key, "next": None, "waiting": False,
        "name": req.customer_name or "", "phone": req.customer_phone or "", "wa": wa_digits(req.customer_phone),
        "device": req.device_label or "", "times": times, "request_id": str(req.id),
        "lang": customer_lang(req.customer_name), "names": names or {},
    }


async def _count(db, stmt) -> int:
    return int(await db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)


async def today(db: AsyncSession, user: User, *, with_items: bool = True, now: datetime | None = None) -> dict:
    from app.framework.activation import get_active_modules
    from app.platform.permissions.access import can

    tid = _tenant()
    now = now or datetime.now(UTC)
    start = now - timedelta(days=WINDOW_DAYS)
    seen = await last_seen(db, tid, user)
    since = seen or start
    orders, messages, design = can(user, "site.orders"), can(user, "site.messages"), can(user, "site.design")
    modules = set(await get_active_modules(db))
    helpdesk = "helpdesk" in modules and can(user, "helpdesk:view")
    sections: dict[str, dict] = {}
    items: list[dict] = []

    if orders:
        from app.activities.general.modules.storefront.models import StorefrontOrder as O
        from app.framework.stages import CLOSED, stages_for

        stages = await stages_for(db, "website_order")
        open_ids = [st["id"] for st in stages if st["kind"] not in CLOSED]
        base = select(O.id).where(O.tenant_id == tid)
        sections["orders"] = {"allowed": True, "can_act": True,
                              "new": await _count(db, base.where(O.created_at > since)),
                              "waiting": await _count(db, base.where(O.status == stages[0]["id"]))}
        if with_items:
            rows = (await db.execute(select(O).where(O.tenant_id == tid, or_(O.created_at >= start, O.status.in_(open_ids)))
                                     .order_by(O.created_at.desc()).limit(PER_KIND))).scalars().all()
            names = stage_names(stages)
            moved = await _stage_notes(db, rows)
            english = await english_today(db, rows)
            items += [_order(o, since, stages, names, moved.get(o.id), english) for o in rows]
    else:
        sections["orders"] = {"allowed": False}

    if helpdesk:
        from app.activities.general.modules.helpdesk.models import HelpdeskEnquiry as E
        can_act = can(user, "helpdesk:manage")
        base = select(E.id).where(E.tenant_id == tid)
        sections["requests"] = {"allowed": True, "can_act": can_act,
                                "new": await _count(db, base.where(E.created_at > since)),
                                "waiting": await _count(db, base.where(E.status == "new"))}
        if with_items:
            rows = (await db.execute(select(E).where(E.tenant_id == tid, or_(E.created_at >= start, E.status == "new"))
                                     .order_by(E.created_at.desc(), E.id).limit(PER_KIND))).scalars().all()
            items += [_request(r, since, can_act) for r in rows]
    else:
        sections["requests"] = {"allowed": False, "module": "helpdesk" in modules}

    if messages:
        from app.platform.site.models import SiteFormSubmission as F
        from app.platform.site.models import SitePage
        base = select(F.id).where(F.tenant_id == tid)
        sections["messages"] = {"allowed": True, "can_act": True,
                                "new": await _count(db, base.where(F.created_at > since)),
                                "waiting": await _count(db, base.where(F.read_at.is_(None)))}
        if with_items:
            rows = (await db.execute(select(F, SitePage.slug).join(SitePage, SitePage.id == F.page_id)
                                     .where(F.tenant_id == tid, or_(F.created_at >= start, F.read_at.is_(None)))
                                     .order_by(F.created_at.desc()).limit(PER_KIND))).all()
            items += [_message(s, slug, since) for s, slug in rows]
    else:
        sections["messages"] = {"allowed": False}

    if orders:
        from app.platform.site.models import SiteMaintenanceLookup as L
        from app.platform.site.models import SiteMaintenanceRequest as R
        looked = select(L.request_id).where(L.tenant_id == tid, L.created_at > since).distinct()
        sections["tracking"] = {"allowed": True, "can_act": False, "new": await _count(db, looked), "waiting": 0}
        if with_items:
            rows = (await db.execute(select(L, R).join(R, R.id == L.request_id)
                                     .where(L.tenant_id == tid, L.created_at >= start)
                                     .order_by(L.created_at.desc()).limit(PER_KIND * 5))).all()
            latest: dict[uuid.UUID, tuple] = {}
            times: dict[uuid.UUID, int] = {}
            for lookup, req in rows:
                times[req.id] = times.get(req.id, 0) + 1
                latest.setdefault(req.id, (lookup, req))
            names: dict[str, dict] = {}
            if latest:
                from app.framework.stages import stages_for
                from app.platform.site.models import MAINTENANCE_STEPS

                names = stage_names(await stages_for(db, "repair_ticket"), (*MAINTENANCE_STEPS, "cancelled"))
            items += [_tracking(lk, rq, times[rq.id], since, names) for lk, rq in list(latest.values())[:PER_KIND]]
    else:
        sections["tracking"] = {"allowed": False}

    suggestions = []
    if design:
        # «فورم التواصل مفيهوش خانة موبايل: ضيفها؟» (contact_phone.py), for whoever can fix it.
        from app.platform.site.models import SitePage

        from . import contact_phone
        pages = (await db.execute(select(SitePage).where(SitePage.tenant_id == tid, SitePage.kind == "page",
                                                         SitePage.status != "archived"))).scalars().all()
        found = contact_phone.survey(pages)
        if found is not None:
            suggestions.append({"id": "contact_phone", **found})

    items.sort(key=lambda i: i["at"] or "", reverse=True)
    return {"now": now.isoformat(), "since": _iso(seen), "window_days": WINDOW_DAYS,
            "sections": sections, "items": items if with_items else None, "suggestions": suggestions}


class SeenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    at: datetime


async def mark_seen(db: AsyncSession, user: User, at: datetime, *, now: datetime | None = None) -> dict:
    """Move the user's own "last visit" marker forward to `at` (the `now` of the list they saw),
    never past the server's clock and never back."""
    from sqlalchemy.dialects.postgresql import insert

    from app.platform.settings.models import StoreSetting

    tid = _tenant()
    key = _seen_key(user)
    now = now or datetime.now(UTC)
    if at.tzinfo is None:
        at = at.replace(tzinfo=UTC)
    at = min(at, now)
    before = await last_seen(db, tid, user)
    if before is not None and before >= at:
        return {"since": _iso(before)}
    value = json.dumps({"at": at.isoformat()})
    await db.execute(insert(StoreSetting).values(tenant_id=tid, key=key, value=value)
                     .on_conflict_do_update(constraint="uq_store_settings_tenant_key", set_={"value": value}))
    await db.commit()
    return {"since": at.isoformat()}


@router.get("")
async def get_today(items: bool = Query(default=True), db: AsyncSession = Depends(get_db),
                    user: User = Depends(require_today)):
    """What the site brought in, newest first, and the counts since this user's last visit."""
    return await today(db, user, with_items=items)


@router.post("/seen")
async def post_seen(data: SeenIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_today)):
    return await mark_seen(db, user, data.at)
