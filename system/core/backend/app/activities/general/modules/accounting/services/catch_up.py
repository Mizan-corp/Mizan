"""Catching the books up (#794): the days that lack entries, what posting one would move, and posting it.

A day is posted whole or not at all, by the rules of every day (posting/later.py). It waits when its month is closed,
and when something on it undoes a record of a day that waits: an entry is never posted without the one it reverses.
What the shop says it entered itself is left out, until it says otherwise.
"""
import hashlib
import json
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.accounting.models import Account, DayByHand
from app.activities.general.modules.accounting.posting import later
from app.activities.general.modules.accounting.services import chart, gap, posting
from app.activities.general.modules.finance.services.periods import closed_through
from app.core.exceptions import BusinessError, ConflictError
from app.platform.auth.models.user import User

CHANGED = "اللي متسجل في اليوم ده اتغيّر بعد ما الأرقام اتعرضت. راجع الأرقام الجديدة وسجّل تاني."
WAITS = "اليوم ده مستني شهر مقفول يتفتح"


class CannotPost(BusinessError):
    """`account`: the stopped one that stands in the way, when that is why."""
    def __init__(self, kind: str, e: BusinessError):
        super().__init__(e.detail)
        self.kind, self.account = kind, getattr(e, "account", None)


@dataclass
class Day:
    day: date
    items: list[gap.Missing] = field(default_factory=list)
    waits_for: date | None = None  # itself in a closed month, or the day in one it can't be posted without
    said_by: str | None = None  # entered by hand, says who and when
    said_at: datetime | None = None


async def days(db: AsyncSession, tenant_id: uuid.UUID) -> list[Day]:
    """Every day with something missing, oldest first. A day can be there twice: what was recorded on it before
    the shop said it entered it, and what reached it after."""
    items = await gap.missing(db, tenant_id)
    if not items:
        return []
    said = {r.day: r for r in (await db.execute(
        select(DayByHand.day, DayByHand.said_at, User.full_name).outerjoin(User, User.id == DayByHand.said_by)
        .where(DayByHand.tenant_id == tenant_id))).all()}
    closed = await closed_through(db, tenant_id)
    out: dict[tuple, Day] = {}
    where: dict[tuple, Day] = {}  # a record's day, for what comes after it
    for m in items:
        word = said.get(m.day)
        by_hand = word is not None and m.at <= word.said_at
        done = where.get(m.first)
        if done is not None and done.said_at:  # what undid something entered by hand is theirs to enter too
            word, by_hand = done, True
        day = out.setdefault((m.day, by_hand), Day(m.day))
        if by_hand:
            day.said_at, day.said_by = word.said_at, word.said_by if isinstance(word, Day) else word.full_name
        elif f"{m.day:%Y-%m}" <= closed:
            day.waits_for = day.waits_for or m.day
        day.items.append(m)
        where[m.kind, m.id] = day
    waiting = True
    while waiting:  # a day that waits holds back the days that undo something of it, or go on from it
        waiting = False
        for day in out.values():
            if day.waits_for or day.said_at:
                continue
            for m in day.items:
                first = where.get(m.first)
                if first is not None and first is not day and first.waits_for:
                    day.waits_for, waiting = first.waits_for, True
                    break
    return sorted(out.values(), key=lambda d: (d.day, d.said_at is not None))


async def overview(db: AsyncSession, tenant_id: uuid.UUID) -> dict:
    found = await days(db, tenant_id)
    since = min((m.at for d in found for m in d.items), default=None)
    by_hand = 0 if since is None else await db.scalar(text("""
        SELECT COUNT(*) FROM acc_entries e WHERE e.tenant_id = :t AND e.source_type = 'manual' AND e.event = 'post' AND e.created_at > :since
          AND NOT EXISTS (SELECT 1 FROM acc_entries r WHERE r.tenant_id = :t AND r.reverses_id = e.id)"""), {"t": tenant_id, "since": since})
    return {"days": [{"day": d.day, "records": dict(Counter(m.kind for m in d.items)), "waits_for": d.waits_for,
                      "said_by": d.said_by, "said_at": d.said_at} for d in found],
            "entries_by_hand": by_hand}


async def _make(db: AsyncSession, tenant_id: uuid.UUID, day: Day, user_id, held: posting.Held) -> tuple[list[dict], str]:
    """Makes the day's entries. Returns what they move each account by, and a token of it. Accounts opened on the way
    get their numbers then, so the token goes by their names."""
    before = set(held.entries)
    _in_use = await later.read_ahead(db, tenant_id, day.items, held)
    for m in day.items:
        try:
            await later.post(db, tenant_id, m, user_id, held)
        except BusinessError as e:
            raise CannotPost(m.kind, e) from e
    moved: dict[uuid.UUID, list[Decimal]] = {}
    for key, (_, lines) in held.entries.items():
        for ln in lines if key not in before else ():
            sides = moved.setdefault(ln.account_id, [Decimal("0"), Decimal("0")])
            sides[0] += ln.debit
            sides[1] += ln.credit
    accounts = (await db.execute(select(Account.id, Account.code, Account.name, Account.name_en).where(
        Account.tenant_id == tenant_id, Account.id.in_(moved)).order_by(Account.code))).all()
    seen = json.dumps([len(day.items), *sorted([a.name, *(f"{side:.2f}" for side in moved[a.id])] for a in accounts)])
    return ([{"code": a.code, "name": a.name, "name_en": a.name_en, "debit": moved[a.id][0], "credit": moved[a.id][1]} for a in accounts],
            hashlib.sha256(seen.encode()).hexdigest()[:32])


async def _open_day(db: AsyncSession, tenant_id: uuid.UUID, on: date) -> tuple[Day | None, list[Day]]:
    found = [d for d in await days(db, tenant_id) if d.said_at is None]
    day = next((d for d in found if d.day == on), None)
    if day is not None and day.waits_for:
        raise ConflictError(WAITS)
    return day, found


async def totals(db: AsyncSession, tenant_id: uuid.UUID, on: list[date], user_id) -> list[dict]:
    """What posting each of these days would move each account by, from the entries themselves: they are made and not written.
    `problem` is what stops a day. Its token goes back with the order to post, so nothing is posted that wasn't shown."""
    found = [d for d in await days(db, tenant_id) if d.said_at is None]
    asked, out, made = [d for d in found if d.day in on], [], set()
    if any(d.waits_for for d in asked):
        raise ConflictError(WAITS)
    point, held = await db.begin_nested(), posting.Held()
    try:
        for day in asked:
            undone = {(m.kind.removesuffix(gap.UNDO), m.id) for m in day.items if m.kind.endswith(gap.UNDO)}
            before = set(held.entries)
            try:
                for m in (m for d in found if d is not day and d.day not in made for m in d.items if (m.kind, m.id) in undone):
                    await later.post(db, tenant_id, m, user_id, held)  # what it undoes of another day, which would be in the books by then
                accounts, token = await _make(db, tenant_id, day, user_id, held)
                made.add(day.day)
                out.append({"day": day.day, "problem": None, "accounts": accounts, "token": token})
            except BusinessError as e:
                held.entries = {k: v for k, v in held.entries.items() if k in before}
                out.append({"day": day.day, "problem": {"kind": getattr(e, "kind", None), "why": e.detail, "account": getattr(e, "account", None)}, "accounts": [], "token": None})
        return out
    finally:
        await point.rollback()  # an account opened on the way


async def post_day(db: AsyncSession, tenant_id: uuid.UUID, on: date, token: str | None, user_id) -> dict:
    """Posts the day in the caller's transaction. One at a time in a workspace: pressed twice, the second finds
    nothing left."""
    await chart._lock(db, f"acc_catch_up:{tenant_id}")
    day, _ = await _open_day(db, tenant_id, on)
    if day is None:
        return {"day": on, "already": True, "records": 0}
    held = posting.Held()
    _, now = await _make(db, tenant_id, day, user_id, held)
    if now != token:
        raise ConflictError(CHANGED)
    await posting.write(db, tenant_id, held)
    return {"day": on, "already": False, "records": len(day.items)}


async def say_by_hand(db: AsyncSession, tenant_id: uuid.UUID, on: list[date], user_id) -> list[date]:
    """The shop entered these days itself: what is recorded on them so far isn't offered again. Returns those that were open."""
    found = {d.day for d in await days(db, tenant_id) if d.said_at is None and d.waits_for is None}
    rows = [{"tenant_id": tenant_id, "day": d, "said_by": user_id} for d in sorted(found & set(on))]
    if rows:
        said = insert(DayByHand).values(rows)
        await db.execute(said.on_conflict_do_update(index_elements=["tenant_id", "day"], set_={"said_by": user_id, "said_at": text("now()")}))
    return [r["day"] for r in rows]


async def take_back(db: AsyncSession, tenant_id: uuid.UUID, on: list[date]) -> list[date]:
    return sorted((await db.execute(delete(DayByHand).where(DayByHand.tenant_id == tenant_id, DayByHand.day.in_(on))
                                    .returning(DayByHand.day))).scalars())
