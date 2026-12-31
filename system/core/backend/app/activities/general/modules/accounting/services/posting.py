"""The posting service (ADR-014 D1, D7): the only way a journal entry is written.

`post()` checks that the entry balances, that no line is on a group account, and that the month
of its date is open; it is idempotent on (source_type, source_id, event); and it runs in the
caller's transaction (flush, never commit), so a document and its entry are saved together or
not at all. A posted entry is never changed: `reverse()` writes the opposite entry.

Many entries in one transaction are made first and written at its end (`holding`, `write`): every sale of the shop
waits for the row an entry takes its number from, from then to the commit.
"""
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.accounting.models import Entry, Line
from app.activities.general.modules.finance.services.periods import is_closed as period_closed
from app.core.exceptions import BusinessError
from app.platform.tenancy import clock

CENT = Decimal("0.01")
_day: ContextVar[date | None] = ContextVar("accounting_posting_day", default=None)


def today() -> date:
    """The date of an entry posted now: today, or the day `dated()` says."""
    return _day.get() or clock.today()


@contextmanager
def dated(day: date):
    """What is posted inside gets the day it happened on: the rules are the same ones, run later (#794)."""
    token = _day.set(day)
    try:
        yield
    finally:
        _day.reset(token)


@dataclass
class PostLine:
    account_id: uuid.UUID
    debit: Decimal = Decimal("0")
    credit: Decimal = Decimal("0")
    party_type: str | None = None
    party_id: uuid.UUID | None = None
    warehouse_id: uuid.UUID | None = None


class AccountStopped(BusinessError):
    def __init__(self, name: str, name_en: str | None):
        super().__init__(f"الحساب «{name}» موقوف")
        self.account = {"name": name, "name_en": name_en}


@dataclass
class Held:
    """Entries made and not written yet, in order, by (source_type, source_id, event)."""
    entries: dict[tuple, tuple[Entry, list[PostLine]]] = field(default_factory=dict)
    known: dict = field(default_factory=dict)  # what the rules looked up on the way (posting/common.once)
    fit: set = field(default_factory=set)  # the accounts and months found fit to post to

    @contextmanager
    def apart(self):
        """A part with a savepoint of its own: if it is refused, what was made and looked up inside is forgotten too."""
        entries, known, fit = len(self.entries), len(self.known), set(self.fit)
        try:
            yield
        except BaseException:
            for made, before in ((self.entries, entries), (self.known, known)):
                while len(made) > before:
                    made.popitem()
            self.fit = fit
            raise


_held: ContextVar[Held | None] = ContextVar("accounting_posting_held", default=None)


def held() -> Held | None:
    return _held.get()


@contextmanager
def holding(held: Held):
    """Inside, `post` and `reverse` check and make their entries as always, and keep them in `held` instead of writing
    them; `find` finds them there. They have no number until `write`."""
    token = _held.set(held)
    try:
        yield held
    finally:
        _held.reset(token)


def dr(account_id, amount, **kw) -> PostLine:
    return PostLine(account_id, debit=Decimal(str(amount)).quantize(CENT), **kw)


def cr(account_id, amount, **kw) -> PostLine:
    return PostLine(account_id, credit=Decimal(str(amount)).quantize(CENT), **kw)


async def _next_numbers(db: AsyncSession, tenant_id: uuid.UUID, many: int) -> list[str]:
    """The workspace's next entry numbers (ACC-1): its `JE` row of doc_counters is incremented
    with UPDATE … RETURNING, whose row lock (held to the end of the transaction) serialises posts,
    so two posts at once get consecutive numbers and a rolled-back post gives its number back.
    The row is made on the first post after the highest number already used (v107 made it for
    every workspace that had entries); the old MAX(number) scan ran on every post."""
    value = await db.scalar(text(
        "UPDATE doc_counters SET last_value = last_value + :n, updated_at = now() "
        "WHERE tenant_id = :t AND doc_type = 'JE' RETURNING last_value"), {"t": tenant_id, "n": many})
    if value is None:
        start = await db.scalar(text(
            "SELECT COALESCE(MAX(substring(number FROM 4)::bigint), 0) FROM acc_entries "
            "WHERE tenant_id = :t AND number ~ '^JE-[0-9]{1,18}$'"), {"t": tenant_id})
        value = await db.scalar(text(
            "INSERT INTO doc_counters (tenant_id, doc_type, last_value) VALUES (:t, 'JE', :v) "
            "ON CONFLICT (tenant_id, doc_type) DO UPDATE SET last_value = doc_counters.last_value + :n, updated_at = now() "
            "RETURNING last_value"), {"t": tenant_id, "v": int(start) + many, "n": many})
    return [f"JE-{n:06d}" for n in range(int(value) - many + 1, int(value) + 1)]


async def find(db: AsyncSession, tenant_id: uuid.UUID, source_type: str, source_id, event: str) -> Entry | None:
    if (held := _held.get()) and (source_type, source_id, event) in held.entries:
        return held.entries[source_type, source_id, event][0]
    return (await db.execute(select(Entry).where(
        Entry.tenant_id == tenant_id, Entry.source_type == source_type, Entry.source_id == source_id,
        Entry.event == event))).scalar_one_or_none()


async def active_source(db: AsyncSession, tenant_id: uuid.UUID, kind: str, key: str, event: str) -> tuple[Entry | None, uuid.UUID]:
    """For entries that may be posted again after being reversed (the opening entry, a year-end
    closing): the entry of this `kind` and `key` that is still in force (None if there is none), and
    the source id the next one would use. Each round gets its own source id, so a reversal frees
    the document to be posted anew while the same call twice stays idempotent."""
    n = 0
    while True:
        source_id = uuid.uuid5(tenant_id, f"{kind}:{key}:{n}")
        entry = await find(db, tenant_id, kind, source_id, event)
        if entry is None:
            return None, source_id
        if not await db.scalar(text("SELECT 1 FROM acc_entries WHERE tenant_id = :t AND reverses_id = :id"),
                               {"t": tenant_id, "id": entry.id}):
            return entry, source_id
        n += 1


async def post(db: AsyncSession, tenant_id: uuid.UUID, source_type: str, source_id: uuid.UUID, event: str,
               on: date, lines: list[PostLine], memo: str | None = None, warehouse_id: uuid.UUID | None = None,
               user_id: uuid.UUID | None = None, reverses_id: uuid.UUID | None = None,
               allow_closed: bool = False) -> Entry | None:
    """Post one entry. Lines of zero are dropped; nothing at all to post returns None. The same
    (source_type, source_id, event) posted again returns the existing entry. `allow_closed` is for
    the year-end closing entry (D7) only: it is dated the last day of a fiscal year whose months
    are all closed."""
    existing = await find(db, tenant_id, source_type, source_id, event)
    if existing is not None:
        return existing
    lines = [ln for ln in lines if ln.debit or ln.credit]
    if not lines:
        return None
    for ln in lines:
        if ln.debit < 0 or ln.credit < 0 or (ln.debit and ln.credit):
            raise BusinessError("كل سطر في القيد إما مدين أو دائن بمبلغ موجب")
    debit = sum((ln.debit for ln in lines), Decimal("0"))
    credit = sum((ln.credit for ln in lines), Decimal("0"))
    if debit != credit or debit <= 0:
        raise BusinessError(f"القيد غير متوازن: المدين {debit} والدائن {credit}")
    held = _held.get()
    fit = held.fit if held else set()
    ids = {ln.account_id for ln in lines} - fit
    accounts = (await db.execute(text(
        "SELECT id, is_group, active, name, name_en FROM acc_accounts WHERE tenant_id = :t AND id = ANY(:ids)"
    ), {"t": tenant_id, "ids": list(ids)})).all() if ids else []
    if len(accounts) != len(ids):
        raise BusinessError("حساب غير موجود في دليل الحسابات")
    for a in accounts:
        if a.is_group:
            raise BusinessError(f"لا يمكن الترحيل على الحساب التجميعي «{a.name}»")
        if not a.active:
            raise AccountStopped(a.name, a.name_en)
    month = on.strftime("%Y-%m")
    if not allow_closed and month not in fit and await period_closed(db, tenant_id, on):
        raise BusinessError(f"الفترة المحاسبية {on.strftime('%Y-%m')} مغلقة — لا يمكن تسجيل قيود بتاريخ {on.isoformat()}. "
                            "أعد فتح الشهر أولاً (صلاحية إقفال الفترات) أو استخدم تاريخاً في فترة مفتوحة")
    fit |= ids | (set() if allow_closed else {month})
    entry = Entry(id=uuid.uuid4(), tenant_id=tenant_id, number=None if held else (await _next_numbers(db, tenant_id, 1))[0], date=on,
                  source_type=source_type, source_id=source_id, event=event, memo=memo, warehouse_id=warehouse_id,
                  created_by=user_id, reverses_id=reverses_id)
    if held:
        held.entries[source_type, source_id, event] = entry, lines
        return entry
    db.add(entry)
    await db.flush()
    for ln in lines:
        db.add(Line(tenant_id=tenant_id, entry_id=entry.id, account_id=ln.account_id, debit=ln.debit, credit=ln.credit,
                    party_type=ln.party_type, party_id=ln.party_id, warehouse_id=ln.warehouse_id or warehouse_id))
    await db.flush()
    return entry


async def write(db: AsyncSession, tenant_id: uuid.UUID, held: Held) -> None:
    """Writes the entries that were held, in the order they were made. The last thing before the commit: the rows are
    all ready before the numbers are taken."""
    if not held.entries:
        return
    await db.flush()  # what was opened on the way, before the numbers are taken
    made = list(held.entries.values())
    entries = [{"id": e.id, "tenant_id": tenant_id, "date": e.date, "source_type": e.source_type, "source_id": e.source_id,
                "event": e.event, "memo": e.memo, "warehouse_id": e.warehouse_id, "created_by": e.created_by,
                "reverses_id": e.reverses_id} for e, _ in made]
    lines = [{"id": uuid.uuid4(), "tenant_id": tenant_id, "entry_id": e.id, "account_id": ln.account_id, "debit": ln.debit,
              "credit": ln.credit, "party_type": ln.party_type, "party_id": ln.party_id,
              "warehouse_id": ln.warehouse_id or e.warehouse_id} for e, of_it in made for ln in of_it]
    for (entry, _), row, number in zip(made, entries, await _next_numbers(db, tenant_id, len(made)), strict=True):
        entry.number = row["number"] = number
    await db.execute(insert(Entry.__table__), entries)
    await db.execute(insert(Line.__table__), lines)


async def reverse(db: AsyncSession, entry: Entry, on: date | None = None, user_id: uuid.UUID | None = None,
                  memo: str | None = None, allow_closed: bool = False) -> Entry | None:
    """The reversing entry of `entry` (event 'reverse', lines swapped), dated `on` (default
    today). Idempotent: reversing twice returns the first reversal. A source has one reversal: when another of its
    entries took it, this one would stay in the books, so it is refused."""
    kept = (_held.get() or Held()).entries.get((entry.source_type, entry.source_id, entry.event))
    rows = kept[1] if kept else (await db.execute(select(Line).where(Line.entry_id == entry.id))).scalars().all()
    lines = [PostLine(r.account_id, debit=r.credit, credit=r.debit, party_type=r.party_type, party_id=r.party_id,
                      warehouse_id=r.warehouse_id) for r in rows]
    back = await post(db, entry.tenant_id, entry.source_type, entry.source_id, "reverse", on or today(), lines,
                      memo=memo or f"عكس القيد {entry.number}" + (f" — {entry.memo}" if entry.memo else ""),
                      warehouse_id=entry.warehouse_id, user_id=user_id, reverses_id=entry.id,
                      allow_closed=allow_closed)
    if back is not None and back.reverses_id != entry.id:
        raise BusinessError(f"القيد {entry.number or ''} «{entry.memo or ''}» لسه في الدفاتر، ومش هينفع يتعكس: قيد تاني لنفس المستند "
                            "اتعكس قبله. مفيش حاجة اتغيرت. ابعت الرسالة دي للدعم الفني")
    return back


async def reverse_source(db: AsyncSession, tenant_id: uuid.UUID, source_type: str, source_id, event: str,
                         user_id: uuid.UUID | None = None, memo: str | None = None) -> Entry | None:
    """Reverse the entry a document posted, if it posted one (documents from before the ledger
    started have none, and nothing is reversed)."""
    entry = await find(db, tenant_id, source_type, source_id, event)
    if entry is None:
        return None
    return await reverse(db, entry, user_id=user_id, memo=memo)
