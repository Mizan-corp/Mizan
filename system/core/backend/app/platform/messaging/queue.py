"""The queue: which message each order and device calls for now, and what became of it (README.md).

A module calls `offer` after a record of its changes. The queue keeps no name, number or text: they
are read from the record when the message is shown or sent, so what waits is always true of it.
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.framework import samples
from app.framework.messages import LANGS, Message, Messages, Ready, source_of, sources
from app.platform.audit.service import log
from app.platform.messaging import consent, providers
from app.platform.messaging.models import OPEN, CustomerMessage
from app.platform.settings import countries
from app.platform.settings.branding import upsert_setting
from app.platform.settings.models import StoreSetting
from app.platform.settings.shop_name import shop_of
from app.platform.tenancy.context import bound_tenant_id

logger = logging.getLogger("mizan.messaging")

SETTING_KEY = "messages.on"
NEWER = "newer"  # skipped: the record moved on before anyone sent it
DROPPED = "dropped"  # skipped: someone of the team chose not to send it
SHOWN = 200  # the most the list of waiting messages holds


# ── What to say ──────────────────────────────────────────────────────────────────────────────

async def written(db: AsyncSession, source: Messages, ready: dict[uuid.UUID, Ready]) -> dict[uuid.UUID, dict]:
    """The messages ready to send about each record, in both languages, as the screens show them."""
    country = await countries.workspace_country(db)
    answers, sample = await consent.of(db, [r.phone for r in ready.values()]), await samples.among(db, ready)
    out = {}
    for record_id, r in ready.items():  # nobody is written to from a sample: its number may be somebody's
        number = None if str(record_id) in sample else consent.key(r.phone, country)
        said = [m for m in (source.get(i) for i in r.says) if m is not None]
        out[record_id] = {
            "whatsapp": number[1:] if number else None, "sample": str(record_id) in sample, "lang": r.lang, "suggested": said[0].id if said else None,
            "consent": answers.get(r.phone),
            "items": [{"id": m.id, "name": m.name, "name_en": m.name_en, "text": m.text("ar", r.values),
                       "text_en": m.text("en", r.values)} for m in said]}
    return out


# ── The shop's switches ──────────────────────────────────────────────────────────────────────

async def _choices(db: AsyncSession) -> dict[str, bool]:
    stored = await db.scalar(select(StoreSetting.value).where(
        StoreSetting.tenant_id == bound_tenant_id(), StoreSetting.key == SETTING_KEY))
    return json.loads(stored) if stored else {}


async def switches(db: AsyncSession) -> list[dict]:
    """Every message that can be queued, whether it is, and how it reads to a customer."""
    chosen = await _choices(db)
    shop = {lang: (await shop_of(db, lang))["name"] for lang in LANGS}
    return [{"id": m.id, "record": s.record, "group": s.title, "group_en": s.title_en, "name": m.name, "name_en": m.name_en,
             "on": chosen.get(m.id, m.on), "says": {lang: m.text(lang, {lang: {**s.sample[lang], "shop": shop[lang]}}) for lang in LANGS}}
            for s in await sources(db) for m in s.messages if m.on is not None]


async def switch(db: AsyncSession, message_id: str, on: bool, user) -> bool:
    """Queue this message from now on, or don't. What already waits stays. False: no such message."""
    now = next((m["on"] for m in await switches(db) if m["id"] == message_id), None)
    if now is None:
        return False
    await upsert_setting(db, SETTING_KEY, json.dumps({**await _choices(db), message_id: on}))
    if now != on:
        await log(db, "settings", "change", user.id, user.full_name, changes={f"messaging.{message_id}": {"from": now, "to": on}})
    return True


# ── The queue ────────────────────────────────────────────────────────────────────────────────

def _once(message: Message, record_id: uuid.UUID, ready: Ready) -> str:
    """A message goes once for a record, however often the record comes back to it."""
    return ":".join(filter(None, (message.id, str(record_id), ready.about)))


async def offer(db: AsyncSession, record: str, row) -> None:
    """Queue what `row`, an order or a ticket, calls for now, and drop what waited about where it was before. Runs in the
    caller's transaction and never fails it: an order is never lost to a message."""
    await db.flush()  # the row itself, which gets its id here: its own failure is the caller's, not ours to hide
    try:
        async with db.begin_nested():
            await _offer(db, record, row.id)
    except Exception as e:
        logger.warning("Could not queue a customer's message about a %s: %s", record, type(e).__name__)


async def _offer(db: AsyncSession, record: str, record_id: uuid.UUID) -> None:
    if await samples.among(db, [record_id]):
        return
    source = await source_of(db, record)
    ready = (await source.ready(db, [record_id])).get(record_id) if source else None
    message = source.get(ready.says[0]) if ready and ready.says else None
    once = _once(message, record_id, ready) if message else ""
    M = CustomerMessage
    await db.execute(update(M).where(M.tenant_id == bound_tenant_id(), M.record == record, M.record_id == record_id,
                                     M.status.in_(OPEN), M.once != once).values(status="skipped", reason=NEWER))
    if message is None or not (await _choices(db)).get(message.id, message.on):
        return
    if consent.key(ready.phone, await countries.workspace_country(db)) is None:
        return
    provider = await providers.provider_of(db)
    answer = (await consent.of(db, [ready.phone])).get(ready.phone)
    if (answer is None and provider.needs_yes) or (answer and not answer["agreed"]):
        return
    fresh = {"provider": provider.id, "status": "queued", "reason": None, "version": message.version,
             "expires_at": datetime.now(UTC) + message.lasts}
    # Already sent, or already waiting: nothing to add. Dropped when the record moved on, and it is back.
    row = (await db.execute(
        insert(M).values(tenant_id=bound_tenant_id(), record=record, record_id=record_id, message=message.id, once=once, **fresh)
        .on_conflict_do_update(index_elements=[M.tenant_id, M.once], set_=fresh,
                               where=(M.status == "skipped") & (M.reason == NEWER))
        .returning(M), execution_options={"populate_existing": True})).scalar_one_or_none()
    if row is not None:
        _apply(row, await provider.take(db, message, ready))
        await db.flush()


def _apply(row: CustomerMessage, outcome: providers.Outcome) -> None:
    row.status, row.reason, row.next_try_at = outcome.status, outcome.reason, outcome.next_try_at
    row.provider_ref = outcome.ref or row.provider_ref
    if outcome.cost is not None:
        row.cost, row.currency = outcome.cost, outcome.currency
    if outcome.status == "sent":
        row.sent_at = datetime.now(UTC)


async def open_to(db: AsyncSession, source: Messages, user, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """Those of a source's records this person may open."""
    return await source.open_to(db, user, ids) if source.open_to and ids else set(ids)


async def waiting(db: AsyncSession, allowed: list[Messages], user, record_id: uuid.UUID | None = None) -> list[dict]:
    """What waits for one tap from `user` about the records of `allowed` (or about one), the oldest first. Each is checked against its
    record as it is now: one that expired, is no longer true, or whose customer has since said no, is left out."""
    M = CustomerMessage
    rows = (await db.execute(select(M).where(
        M.tenant_id == bound_tenant_id(), M.status == "waiting", M.expires_at > datetime.now(UTC),
        M.record.in_([s.record for s in allowed]), *([M.record_id == record_id] if record_id else [])).order_by(M.created_at, M.id).limit(SHOWN))).scalars().all()
    sample = await samples.among(db, [r.record_id for r in rows])
    rows = [r for r in rows if str(r.record_id) not in sample]
    if not rows:
        return []
    country, found = await countries.workspace_country(db), []
    for source in allowed:
        mine = [r for r in rows if r.record == source.record]
        ids = await open_to(db, source, user, list({r.record_id for r in mine}))
        ready = await source.ready(db, list(ids)) if ids else {}
        answers = await consent.of(db, [r.phone for r in ready.values()])
        for row in mine:
            r, message = ready.get(row.record_id), source.get(row.message)
            if r is None or message is None or message.id not in r.says or row.once != _once(message, row.record_id, r):
                continue
            number, answer = consent.key(r.phone, country), answers.get(r.phone)
            if number is None or (answer and not answer["agreed"]):
                continue
            found.append({
                "id": row.id, "record": row.record, "record_id": row.record_id, "message": message.id, "name": message.name,
                "name_en": message.name_en, "text": message.text("ar", r.values), "text_en": message.text("en", r.values),
                "whatsapp": number[1:], "lang": r.lang, "customer": r.customer, "ref": r.ref, "link": r.link,
                "since": row.created_at})
    return sorted(found, key=lambda m: (m["since"], m["id"]))


async def drop(db: AsyncSession, row: CustomerMessage, user) -> None:
    """Someone of the team won't send this one. It doesn't come back; one already sent stays sent."""
    M = CustomerMessage
    await db.execute(update(M).where(M.tenant_id == bound_tenant_id(), M.id == row.id, M.status.in_(OPEN)).values(
        status="skipped", reason=DROPPED, user_id=user.id, user_name=user.full_name))


async def opened(db: AsyncSession, source: Messages, record_id: uuid.UUID, message_id: str, lang: str, user) -> bool:
    """Someone of the team opened WhatsApp with this message written, from any screen: it no longer waits.
    False when there is no such record or message in the workspace."""
    ready = (await source.ready(db, [record_id])).get(record_id) if await open_to(db, source, user, [record_id]) else None
    message = source.get(message_id)
    if ready is None or message is None or lang not in LANGS:
        return False
    now, M = datetime.now(UTC), CustomerMessage
    done = {"provider": providers.ONE_TAP.id, "status": "sent", "reason": None, "lang": lang, "version": message.version,
            "user_id": user.id, "user_name": user.full_name, "sent_at": now}
    await db.execute(
        insert(M).values(tenant_id=bound_tenant_id(), record=source.record, record_id=record_id, message=message.id,
                         once=_once(message, record_id, ready), expires_at=now + message.lasts, **done)
        # One a provider already delivered stays as the provider left it.
        .on_conflict_do_update(index_elements=[M.tenant_id, M.once], set_=done, where=M.status.notin_(("delivered", "read"))))
    return True
