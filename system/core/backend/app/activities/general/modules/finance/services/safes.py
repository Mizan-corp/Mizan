"""Safes (خزنات): balances change only here, under a row lock, with a transaction logged.

Amounts are Decimal end to end (money is never a float). Callers commit.
"""
import json
import uuid
from datetime import datetime
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.finance.services import accounts
from app.activities.general.modules.finance.services.wallets import record_wallet_tx
from app.framework.events import notify
from app.platform.audit.service import changed, log as audit_log


async def _lock_safe(db: AsyncSession, safe_id: uuid.UUID) -> dict:
    safe = (await db.execute(text("SELECT * FROM safes WHERE id = :id FOR UPDATE"), {"id": safe_id})).mappings().fetchone()
    if not safe:
        raise HTTPException(404, "الخزنة غير موجودة")
    return dict(safe)


async def _post(db: AsyncSession, safe_id: uuid.UUID, tx_type: str, delta: Decimal, note: str, user_id,
                ref_type: str | None = None, ref_id: uuid.UUID | None = None, row: uuid.UUID | None = None,
                at: datetime | None = None) -> Decimal:
    """Apply delta (+ in, - out) to a locked safe and log it (now, or `at`) with the document it belongs to
    (ref_type/ref_id), under the id `row` when whoever asks needs it; returns the new balance."""
    new_balance = (await db.execute(
        text("UPDATE safes SET balance = balance + :d WHERE id = :id RETURNING balance"), {"d": delta, "id": safe_id}
    )).scalar_one()
    await db.execute(text("""
        INSERT INTO safe_transactions (id, safe_id, tx_type, amount, balance_after, note, created_by, ref_type, ref_id, created_at)
        VALUES (:id, :sid, :type, :amt, :bal, :note, :uid, :rtype, :rid, COALESCE(CAST(:at AS timestamptz), now()))
    """), {"id": row or uuid.uuid4(), "at": at, "sid": safe_id, "type": tx_type, "amt": abs(delta), "bal": new_balance, "note": note, "uid": user_id,
           "rtype": ref_type, "rid": ref_id})
    return new_balance


DEFAULT_SAFE_NAME = "الخزينة الرئيسية"
INACTIVE = "الخزنة موقوفة"
PERSON = "person"  # the type of the safe of somebody who holds the shop's cash


async def ensure_default_safe(db: AsyncSession, tenant_id: uuid.UUID) -> uuid.UUID | None:
    """A new workspace's main safe (balance 0), so expenses and receipts have somewhere to come
    from and go to from the first day. Nothing when the workspace already has a safe (the demo
    data brings its own). Returns the new safe's id."""
    await db.flush()
    if await db.scalar(text("SELECT 1 FROM safes WHERE tenant_id = :t LIMIT 1"), {"t": tenant_id}):
        return None
    return (await db.execute(text("""
        INSERT INTO safes (id, tenant_id, name, location, safe_type, balance, is_active)
        VALUES (gen_random_uuid(), :t, :n, NULL, 'permanent', 0, true) RETURNING id
    """), {"t": tenant_id, "n": DEFAULT_SAFE_NAME})).scalar_one()


async def create_safe(db: AsyncSession, user, name: str, location: str | None, safe_type: str, warehouse_id: uuid.UUID | None = None) -> dict:
    await accounts.branch_given(db, user, {}, {"warehouse_id": warehouse_id})
    row = (await db.execute(text("""
        INSERT INTO safes (id, tenant_id, name, location, safe_type, balance, is_active, warehouse_id)
        VALUES (gen_random_uuid(), :t, :name, :loc, :type, 0, true, :branch) RETURNING *
    """), {"t": user.tenant_id, "name": name.strip(), "loc": location, "type": safe_type, "branch": warehouse_id})).mappings().one()
    await audit_log(db, "safe", "create", user.id, user.full_name, row["id"], {"safe": row["name"]})
    return dict(row)


async def update_safe(db: AsyncSession, safe_id: uuid.UUID, changes: dict, user) -> dict:
    """Change only the fields given; the balance changes only through movements."""
    safe = await _lock_safe(db, safe_id)
    if safe["safe_type"] == PERSON:
        raise HTTPException(409, "دي فلوس مع شخص بالاسم، واسمه بييجي من فريق المتجر")
    changes = {k: v for k, v in changes.items() if k in ("name", "location", "safe_type", "warehouse_id")}
    if "name" in changes:
        if changes["name"] is None:
            raise HTTPException(400, "اسم الخزنة مطلوب")
        changes["name"] = changes["name"].strip()
    if changes.get("safe_type", safe["safe_type"]) is None:
        changes.pop("safe_type")
    if not changes:
        return safe
    moved = await accounts.branch_given(db, user, safe, changes)
    if what := {**changed(safe, {k: v for k, v in changes.items() if k != "warehouse_id"}), **moved}:
        await audit_log(db, "safe", "update", user.id, user.full_name, safe_id, {"safe": safe["name"], **what})
    sets = ", ".join(f"{k} = :{k}" for k in changes)
    return dict((await db.execute(text(f"UPDATE safes SET {sets} WHERE id = :id RETURNING *"),
                                  {**changes, "id": safe_id})).mappings().one())


async def set_active(db: AsyncSession, safe_id: uuid.UUID, active: bool, user) -> dict:
    """Stop or resume a safe. A safe holding money can't be stopped: move its balance first."""
    safe = await _lock_safe(db, safe_id)
    if not active and Decimal(str(safe["balance"])) != 0:
        raise HTTPException(409, f"لا يمكن إيقاف خزنة رصيدها {safe['balance']} ج.م. حوّل الرصيد أو اسحبه أولاً")
    if safe["is_active"] != active:
        await audit_log(db, "safe", "activate" if active else "stop", user.id, user.full_name, safe_id, {"safe": safe["name"]})
    return dict((await db.execute(text("UPDATE safes SET is_active = :a WHERE id = :id RETURNING *"),
                                  {"a": active, "id": safe_id})).mappings().one())


def _active(safe: dict) -> dict:
    if not safe["is_active"]:
        raise HTTPException(400, INACTIVE)
    return safe


async def transfer_from_wallet(db: AsyncSession, wallet_id: uuid.UUID, safe_id: uuid.UUID, amount: Decimal,
                               note: str | None, user, movement_id: uuid.UUID | None = None) -> None:
    """Move money from a payment wallet into a safe. The wallet's row is `movement_id`."""
    wallet = (await db.execute(text("SELECT * FROM payment_wallets WHERE id = :id FOR UPDATE"), {"id": wallet_id})).mappings().fetchone()
    if not wallet:
        raise HTTPException(404, "المحفظة غير موجودة")
    if not wallet["is_active"]:
        raise HTTPException(400, "المحفظة موقوفة")
    if Decimal(wallet["balance"]) < amount:
        raise HTTPException(400, f"رصيد المحفظة غير كافٍ ({wallet['balance']} ج.م)")
    safe = _active(await _lock_safe(db, safe_id))
    await record_wallet_tx(db, wallet_id, -amount, "safe_transfer", safe_id,
                           note or f"تحويل إلى خزنة {safe['name']}", user.id, id=movement_id)
    balance = await _post(db, safe_id, "deposit", amount, note or f"تحويل من {wallet['name']}", user.id)
    await audit_log(db, "safe", "transfer", user.id, user.full_name, safe_id,
                    {"amount": str(amount), "wallet": wallet["name"], "safe": safe["name"],
                     **changed(safe, {"balance": balance})}, note)


async def deposit(db: AsyncSession, safe_id: uuid.UUID, amount: Decimal, user, *, shift_id=None, warehouse_id=None,
                  received_by_id=None, notes: str | None = None, movement_id: uuid.UUID | None = None,
                  income: bool = False) -> dict:
    """A cash deposit into a safe, with its numbered document archived. `shift_id` is for the
    shift flows only (the cash comes out of that shift's drawer); the branch and the receiver must
    be the workspace's. The deposit's row is `movement_id` when it is given."""
    safe = _active(await _lock_safe(db, safe_id))
    tid = safe["tenant_id"]
    wh_name = ""
    if warehouse_id:
        wh_name = (await db.execute(text("SELECT name FROM warehouses WHERE id = :id AND tenant_id = :t"),
                                    {"id": warehouse_id, "t": tid})).scalar()
        if wh_name is None:
            raise HTTPException(404, "الفرع غير موجود")
    received_by_name = ""
    if received_by_id:
        received_by_name = (await db.execute(text("SELECT full_name FROM users WHERE id = :id AND tenant_id = :t AND is_active"),
                                             {"id": received_by_id, "t": tid})).scalar()
        if received_by_name is None:
            raise HTTPException(404, "المستلم غير موجود في مساحة العمل")
    from app.platform.archive.numbering import next_number

    doc_number = await next_number(db, "DEP")  # counted per workspace (PLAT-6)

    await db.execute(text("""
        INSERT INTO safe_deposits
            (id, safe_id, shift_id, warehouse_id, amount, received_by, received_by_name,
             deposited_by, deposited_by_name, notes, doc_number, income)
        VALUES (COALESCE(:id, gen_random_uuid()), :sid, :shift, :wh, :amt, :recv, :recv_name, :dep, :dep_name, :notes, :doc, :income)
    """), {"id": movement_id, "sid": safe_id, "shift": shift_id, "wh": warehouse_id, "amt": amount, "recv": received_by_id,
           "recv_name": received_by_name, "dep": user.id, "dep_name": user.full_name, "notes": notes or "", "doc": doc_number, "income": income})
    await _post(db, safe_id, "deposit", amount, notes or "", user.id)

    await db.execute(text("""
        INSERT INTO archived_documents (id, doc_number, doc_type, amount, created_by, metadata)
        VALUES (gen_random_uuid(), :doc, 'safe_deposit', :amt, :uid, cast(:meta as jsonb))
    """), {"doc": doc_number, "amt": amount, "uid": user.id, "meta": json.dumps({
        "safe_name": safe["name"] or "", "warehouse": wh_name, "received_by": received_by_name,
        "deposited_by": user.full_name, "notes": notes or "",
    })})
    return {"doc_number": doc_number, "amount": float(amount), "safe": safe["name"], "received_by": received_by_name}


async def withdraw(db: AsyncSession, safe_id: uuid.UUID, amount: Decimal, note: str | None, user,
                   movement_id: uuid.UUID | None = None) -> Decimal:
    safe = _active(await _lock_safe(db, safe_id))
    if Decimal(safe["balance"]) < amount:
        raise HTTPException(400, f"رصيد الخزنة غير كافٍ ({safe['balance']} ج.م)")
    balance = await _post(db, safe_id, "withdraw", -amount, note or "", user.id, row=movement_id)
    await audit_log(db, "safe", "withdraw", user.id, user.full_name, safe_id,
                    {"amount": str(amount), "safe": safe["name"], **changed(safe, {"balance": balance})}, note)
    return balance


async def strict_balance(db: AsyncSession) -> bool:
    """The finance setting `strict_safe_balance` (on unless the workspace turned it off): an
    expense can't take a safe below zero."""
    from app.framework.loader import registry

    try:
        value = (await registry.get_settings(db, "finance"))["values"].get("strict_safe_balance", True)
    except KeyError:
        return True
    if isinstance(value, str):
        return value.strip().lower() not in ("false", "0", "no", "off")
    return bool(value)


async def pay_expense(db: AsyncSession, safe_id: uuid.UUID, amount: Decimal, note: str, user_id,
                      expense_id: uuid.UUID | None = None, *, allow_overdraft: bool = False) -> Decimal:
    """Money out of a safe for an approved expense. A stopped safe pays nothing; a balance short of
    the amount is refused unless the workspace turned `strict_safe_balance` off (the caller passes
    `allow_overdraft`)."""
    safe = _active(await _lock_safe(db, safe_id))
    if not allow_overdraft and Decimal(safe["balance"]) < amount:
        raise HTTPException(400, f"رصيد الخزنة غير كافٍ ({safe['balance']} ج.م) لصرف المصروف "
                                 f"({amount} ج.م). أودع المبلغ أولاً أو اختر مصدرًا آخر")
    return await _post(db, safe_id, "withdraw", -amount, note, user_id, "expense", expense_id)


async def pay_out(db: AsyncSession, safe_id: uuid.UUID, amount: Decimal, note: str, user_id, *,
                  ref_type: str, ref_id: uuid.UUID | None, allow_overdraft: bool = False) -> Decimal:
    """Money out of a safe for a document (supplier payment, salaries, advance…). Refuses an
    overdraft: cash that isn't in the safe can't be paid out of it (`allow_overdraft`, as in pay_expense)."""
    safe = await _lock_safe(db, safe_id)
    if not safe["is_active"]:
        raise HTTPException(400, "الخزنة موقوفة")
    if not allow_overdraft and Decimal(safe["balance"]) < amount:
        raise HTTPException(400, f"رصيد الخزنة غير كافٍ ({safe['balance']} ج.م)")
    return await _post(db, safe_id, "withdraw", -amount, note, user_id, ref_type, ref_id)


async def take_in(db: AsyncSession, safe_id: uuid.UUID, amount: Decimal, note: str, user_id, *,
                  ref_type: str, ref_id: uuid.UUID | None, at: datetime | None = None) -> Decimal:
    """Money into a safe for a document (customer receipt, reversed payment…), now or `at`."""
    safe = await _lock_safe(db, safe_id)
    if not safe["is_active"]:
        raise HTTPException(400, "الخزنة موقوفة")
    return await _post(db, safe_id, "deposit", amount, note, user_id, ref_type, ref_id, at=at)


async def held_by(db: AsyncSession, tenant_id: uuid.UUID, holder_id: uuid.UUID) -> uuid.UUID:
    """The safe of somebody who holds the shop's cash, made the first time. What is in it is the shop's until it is put in a safe,
    spent, or taken by the owner for himself."""
    name = await db.scalar(text("SELECT full_name FROM users WHERE id = :u AND tenant_id = :t AND is_active"), {"u": holder_id, "t": tenant_id})
    if name is None:
        raise HTTPException(404, "الشخص ده مش موجود في فريق المتجر")
    person = {"t": tenant_id, "n": name, "u": holder_id}
    theirs = text("""UPDATE safes SET is_active = true, name = :n
                      WHERE id = (SELECT id FROM safes WHERE tenant_id = :t AND holder_id = :u ORDER BY created_at, id LIMIT 1) RETURNING id""")
    if found := await db.scalar(theirs, person):
        return found
    # Two closings may name the same person for the first time at once: the second waits here, then finds what the first made.
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"held_by:{tenant_id}:{holder_id}"})
    if found := await db.scalar(theirs, person):
        return found
    # Names no index: one that isn't there is an error, and another release may have a different one.
    await db.execute(text("""INSERT INTO safes (id, tenant_id, name, safe_type, holder_id, balance, is_active)
                             VALUES (gen_random_uuid(), :t, :n, 'person', :u, 0, true) ON CONFLICT DO NOTHING"""), person)
    return await db.scalar(theirs, person)


async def hold(db: AsyncSession, shift, amount: Decimal, holder_id: uuid.UUID, user, notes: str | None = None) -> dict:
    """What somebody took out of a drawer when its shift closed, by name: a deposit of that shift's, into their own safe."""
    safe_id, movement_id = await held_by(db, shift.tenant_id, holder_id), uuid.uuid4()
    out = await deposit(db, safe_id, amount, user, shift_id=shift.id, warehouse_id=shift.warehouse_id, received_by_id=holder_id, notes=notes,
                        movement_id=movement_id)
    await audit_log(db, "safe", "hold", user.id, user.full_name, safe_id,
                    {"amount": str(amount), "doc_number": out["doc_number"], "safe": out["safe"]}, notes, branch_id=shift.warehouse_id)
    await notify("safe.deposited", db, movement_id=movement_id, safe_id=safe_id, amount=amount, shift_id=shift.id,
                 note=f"{out['doc_number']} مع {out['safe']}", user_id=user.id)
    return {**out, "safe_id": safe_id}


async def move(db: AsyncSession, from_id: uuid.UUID, to_id: uuid.UUID, amount: Decimal, note: str | None, user, settles: uuid.UUID | None = None) -> uuid.UUID:
    """Cash carried from one safe to another: what somebody held, put in the safe. `settles`: the shift it answers for (`settle_held`).
    Returns the row it left the first by."""
    if from_id == to_id:
        raise HTTPException(400, "اختار خزنة تانية")
    locked = {i: _active(await _lock_safe(db, i)) for i in sorted((from_id, to_id))}  # one order, so two moves never wait for each other
    source, into = locked[from_id], locked[to_id]
    if Decimal(source["balance"]) < amount:
        raise HTTPException(400, f"«{source['name']}» معاه {source['balance']} ج.م بس" if source["safe_type"] == PERSON
                            else f"رصيد الخزنة غير كافٍ ({source['balance']} ج.م)")
    movement, row = uuid.uuid4(), uuid.uuid4()
    ref = ("held_safe", settles) if settles else ("safe_move", movement)
    await _post(db, from_id, "withdraw", -amount, note or f"تحويل إلى {into['name']}", user.id, *ref, row=row)
    balance = await _post(db, to_id, "deposit", amount, note or f"تحويل من {source['name']}", user.id, *ref)
    await audit_log(db, "safe", "move", user.id, user.full_name, to_id,
                    {"amount": str(amount), "from_safe": source["name"], "safe": into["name"], **changed(into, {"balance": balance})}, note)
    await notify("safe.moved", db, movement_id=row, from_safe_id=from_id, safe_id=to_id, amount=amount, note=note, user_id=user.id)
    return row


async def settle_held(db: AsyncSession, shift, holder_id: uuid.UUID, amount: Decimal, to: str, user, safe_id: uuid.UUID | None = None) -> uuid.UUID:
    """The owner says where a closing's cash went, when the one named says he never received it. Nothing is undone: it leaves that
    person's safe today, into a safe, back into the branch's drawer, or as a shortage of that shift (`held_shortages`).
    The shift is locked first, as whoever decides on its shortage locks it: neither goes by what the other is changing.
    Returns the row it left that person's safe by; a call for each part when it is split."""
    await db.execute(text("SELECT 1 FROM shifts WHERE id = :s FOR UPDATE"), {"s": shift.id})
    held, left = (await db.execute(text("""
        SELECT s.id, (SELECT COALESCE(SUM(d.amount), 0) FROM safe_deposits d WHERE d.shift_id = :s AND d.safe_id = s.id)
                   - (SELECT COALESCE(SUM(x.amount), 0) FROM safe_transactions x
                       WHERE x.safe_id = s.id AND x.ref_id = :s AND x.ref_type IN ('held_safe', 'held_drawer', 'held_shortage') AND x.tx_type = 'withdraw')
          FROM safes s WHERE s.tenant_id = :t AND s.holder_id = :u
         ORDER BY 2 DESC, s.created_at LIMIT 1  -- of theirs, the one this shift's cash went into
    """), {"t": shift.tenant_id, "u": holder_id, "s": shift.id})).one_or_none() or (None, 0)
    if held is None:
        raise HTTPException(404, "الشخص ده مش معاه فلوس للمحل")
    if amount > left:
        raise HTTPException(409, f"الباقي باسمه من الوردية دي {left} ج.م بس")
    if to == "safe":
        if safe_id is None:
            raise HTTPException(400, "اختار الخزنة")
        return await move(db, held, safe_id, amount, None, user, settles=shift.id)
    note = {"drawer": "رجعت لدرج الوردية", "shortage": "عجز على الوردية"}[to]
    safe, row = _active(await _lock_safe(db, held)), uuid.uuid4()
    if Decimal(safe["balance"]) < amount:
        raise HTTPException(400, f"«{safe['name']}» معاه {safe['balance']} ج.م بس")
    await _post(db, held, "withdraw", -amount, note, user.id, f"held_{to}", shift.id, row=row)
    await audit_log(db, "safe", f"held_{to}", user.id, user.full_name, held, {"amount": str(amount), "safe": safe["name"]}, branch_id=shift.warehouse_id)
    await notify("safe.held_settled", db, movement_id=row, safe_id=held, amount=amount, to=to, shift=shift, name=safe["name"], user_id=user.id)
    return row


async def held_settled(db: AsyncSession, tenant_id: uuid.UUID, shift_ids: list[uuid.UUID]) -> dict[uuid.UUID, list]:
    """shift → each settlement of its cash (`settle_held`): id, to, amount, at, by (a user's name), who (was named as having it), their
    holder_id, as a deduction isn't decided by whoever's word it rests on, and note, which names the safe it went to."""
    out: dict[uuid.UUID, list] = {}
    for r in (await db.execute(text("""
        SELECT x.ref_id AS shift_id, x.id, substr(x.ref_type, 6) AS "to", x.amount, x.created_at AS at, u.full_name AS by, s.name AS who, s.holder_id, x.note
          FROM safe_transactions x JOIN safes s ON s.id = x.safe_id LEFT JOIN users u ON u.id = x.created_by
         WHERE x.tenant_id = :t AND x.ref_type IN ('held_safe', 'held_drawer', 'held_shortage') AND x.tx_type = 'withdraw' AND x.ref_id = ANY(:ids)
         ORDER BY x.created_at
    """), {"t": tenant_id, "ids": shift_ids})).mappings():
        out.setdefault(r["shift_id"], []).append(dict(r))
    return out


async def held_shortages(db: AsyncSession, tenant_id: uuid.UUID, shift_ids: list[uuid.UUID]) -> dict[uuid.UUID, list]:
    """Of those, what became a shortage of the shift."""
    rows = {shift: [r for r in each if r["to"] == "shortage"] for shift, each in (await held_settled(db, tenant_id, shift_ids)).items()}
    return {shift: each for shift, each in rows.items() if each}
