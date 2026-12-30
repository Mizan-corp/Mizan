"""An amount owed to someone, made by a module: a doctor's share of a visit, a technician's of a repair, a
courier's fee. The module calls these inside its own transaction; they never commit, and who may is its route's
to check.

`owe` raises what we owe a person (a supplier record), and is an expense of the day and branch it belongs to,
with accounting on or off. No money moves: he is paid as suppliers are (service.record_supplier_transaction).
"""
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.finance.services.categories import Category, of_module
from app.activities.general.modules.finance.services.periods import first_open_day
from app.core.exceptions import BusinessError, ConflictError, NotFoundError
from app.dependencies import require_open_period
from app.framework.events import notify
from app.platform.audit.service import changed, log as audit_log
from app.platform.tenancy.clock import TZ, local_date, now, today
from app.platform.tenancy.context import bound_tenant_id

# The supplier type of someone a module owes and nobody buys from: buying never offers him.
PERSON = "person"
MAX_AMOUNT = Decimal("999999999999")
_CENT = Decimal("0.01")


@dataclass(frozen=True)
class Owed:
    id: uuid.UUID
    day: date  # the day it counts on: the one asked for, or the first open day after it
    already: bool  # this record's line was there before this call


async def save_person(db: AsyncSession, name: str, *, phone: str | None = None, person: uuid.UUID | None = None) -> uuid.UUID:
    """Someone a module will owe. Made once for its record, which keeps the id; called again with that id when his
    name or phone changes."""
    params = {"name": name.strip()[:128], "phone": (phone or "").strip()[:32] or None, "type": PERSON, "tid": bound_tenant_id()}
    if person is None:
        return await db.scalar(text("INSERT INTO suppliers (id, tenant_id, name, phone, type) "
                                    "VALUES (gen_random_uuid(), :tid, :name, :phone, :type) RETURNING id"), params)
    found = await db.scalar(text("UPDATE suppliers SET name = :name, phone = :phone WHERE tenant_id = :tid AND id = :id AND type = :type "
                                 "RETURNING id"), {**params, "id": person})
    if found is None:
        raise NotFoundError("الشخص غير موجود")
    return found


async def owe(db: AsyncSession, person: uuid.UUID, amount: Decimal, user, *, module: str, record: uuid.UUID, on: date,
              category: Category, branch: uuid.UUID, note: str) -> Owed:
    """We owe `person` this amount for the module's record, one line per record: the same call again gets the first
    line back, and other figures are refused. Below zero he is owed less, down to him owing us (a return, under a
    record id of its own): a line is never edited. `on` is the day of the cost, today or earlier. If its month is
    closed the line goes on the first open day, and says which day it is for."""
    amount = _amount(amount)
    name = await db.scalar(text("SELECT name FROM suppliers WHERE id = :id FOR UPDATE"), {"id": person})
    if name is None:
        raise NotFoundError("الشخص غير موجود")
    if first := await _line_of(db, module, record):
        return _same(first, person, amount)

    if on > today():
        raise BusinessError("المبلغ بيتسجل على يومه لما ييجي، مش قبله")
    day = await first_open_day(db, on)
    if day is None:
        await require_open_period(db, user)  # this month is closed too: refused as any other money is
        raise BusinessError("مفيش شهر مفتوح يتسجل فيه المبلغ")
    if not await db.scalar(text("SELECT 1 FROM warehouses WHERE id = :id AND is_active"), {"id": branch}):
        raise NotFoundError("الفرع غير موجود أو موقوف")
    note = note.strip()[:900]
    line = (await db.execute(text("""
        INSERT INTO supplier_transactions (id, tenant_id, supplier_id, amount, type, notes, created_by, created_at,
                                           from_module, from_record, category_id, warehouse_id)
        VALUES (gen_random_uuid(), :tid, :person, :amount, :type, :notes, :user, :at, :module, :record, :category, :branch)
        ON CONFLICT (tenant_id, from_module, from_record) WHERE from_module IS NOT NULL DO NOTHING
        RETURNING *
    """), {"tid": bound_tenant_id(), "person": person, "amount": abs(amount), "type": "debit" if amount > 0 else "credit",
           "notes": note if day == on else f"{note} (عن يوم {on:%d/%m/%Y}، شهره مقفول)", "user": user.id,
           "at": now() if day == today() else datetime.combine(day, time(12), tzinfo=TZ), "module": module, "record": record,
           "category": await of_module(db, category), "branch": branch})).mappings().first()
    if line is None:  # the same record, for someone else, at this very moment
        return _same(await _line_of(db, module, record), person, amount)

    balance = await db.scalar(text("UPDATE suppliers SET balance = balance + :amount WHERE id = :id RETURNING balance"),
                              {"amount": amount, "id": person})
    await audit_log(db, "supplier", "owe", user.id, user.full_name, person,
                    {"supplier": name, "amount": str(amount), **changed({"balance": balance - amount}, {"balance": balance})}, note)
    await notify("supplier.owed", db, line=dict(line), day=day, user_id=user.id)
    return Owed(line["id"], day, already=False)


def _amount(amount) -> Decimal:
    try:
        amount = Decimal(str(amount)).quantize(_CENT)
    except InvalidOperation:
        raise BusinessError("المبلغ غير صحيح") from None
    if not amount or abs(amount) > MAX_AMOUNT:
        raise BusinessError("المبلغ مينفعش يكون صفر")
    return amount


async def _line_of(db: AsyncSession, module: str, record: uuid.UUID):
    return (await db.execute(text("SELECT * FROM supplier_transactions WHERE tenant_id = :tid AND from_module = :module AND from_record = :record"),
                             {"tid": bound_tenant_id(), "module": module, "record": record})).mappings().first()


def _same(line, person: uuid.UUID, amount: Decimal) -> Owed:
    signed = line["amount"] if line["type"] == "debit" else -line["amount"]
    if line["supplier_id"] != person or signed != amount:
        raise ConflictError(f"المستحق ده اتسجّل قبل كده بمبلغ {signed}، ومش بيتغير: سجّل الفرق في سطر لوحده")
    return Owed(line["id"], local_date(line["created_at"]), already=True)
