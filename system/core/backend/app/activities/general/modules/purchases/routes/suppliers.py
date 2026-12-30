import json
import uuid
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import Page
from app.activities.general.modules.purchases.owed import PERSON
from app.dependencies import get_db, require_perm
from app.framework import idempotency
from app.platform.audit.service import changed, log as audit_log
from app.platform.permissions.access import can
from app.platform.tenancy.context import bound_tenant_id

router = APIRouter(prefix="/suppliers", tags=["suppliers"])

SUPPLIER_NOT_FOUND = "المورد غير موجود"
PERSONAL = ("phone", "email", "address", "tax_id", "notes", "extra")  # the audit trail says they changed, not to what

# What the party is to the workspace: a supplier of goods, the manufacturer itself, a distributor or a
# provider of services (rent, maintenance…).
SupplierType = Literal["supplier", "manufacturer", "distributor", "service"]


class SupplierIn(BaseModel):
    model_config = {"str_strip_whitespace": True}
    name: str = Field(..., min_length=1, max_length=128)
    phone: str | None = Field(None, max_length=32)
    email: str | None = Field(None, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    tax_id: str | None = Field(None, max_length=64)
    address: str | None = Field(None, max_length=500)
    type: SupplierType = "supplier"
    notes: str | None = Field(None, max_length=2000)
    extra: dict | None = None  # custom fields (app/framework/fields.py)

class TxIn(BaseModel):
    amount: Decimal = Field(..., gt=0, le=Decimal("999999999999"))
    type: str  # debit (an amount we owe) / credit (a payment to the supplier)
    reference_doc: str | None = Field(None, max_length=128)
    notes: str | None = Field(None, max_length=1000)
    # A payment (credit) says where the money came from: a safe (or bank account) or a wallet.
    method: str | None = Field(None, max_length=32)
    safe_id: uuid.UUID | None = None
    wallet_id: uuid.UUID | None = None
    client_id: uuid.UUID | None = None  # or the Idempotency-Key header

    @field_validator("type")
    @classmethod
    def validate_type(cls, v):
        if v not in ("debit", "credit"):
            raise ValueError("نوع الحركة يجب أن يكون debit (مستحق للمورد) أو credit (دفعة له)")
        return v

async def _clean_extra(db: AsyncSession, extra: dict | None, current: dict | None = None, partial: bool = False) -> dict:
    """A supplier's custom field values, checked against the workspace's fields."""
    from app.framework.fields import clean_extra
    from app.framework.hooks import workspace_activity

    return await clean_extra(db, "supplier", extra, await workspace_activity(db), current=current, partial=partial)


def _people(user, asked: bool) -> bool:
    """Someone a module owes (owed.py: a doctor's share) isn't a supplier to buy from. Those who pay him ask for him
    by name of the parameter; whoever only buys never sees what he is owed."""
    if asked and not can(user, "finance", "accounting:view"):
        raise HTTPException(403, "المستحقات دي محتاجة صلاحية المالية")
    return asked


def supplier_filters(type: str | None, include_inactive: bool, search: str | None,
             inactive_with_balance: bool = False, people: bool = False) -> tuple[str, dict]:
    """The list's filter. `inactive_with_balance`: only stopped suppliers whose account is not
    settled (what the list's «أرصدة على حسابات موقوفة» line opens). `people`: with those a module owes."""
    if inactive_with_balance:
        where = "NOT is_active AND balance <> 0"
    else:
        where = "true" if include_inactive else "is_active=true"
    params: dict = {"tid": bound_tenant_id()}
    if not people:
        where += f" AND type <> '{PERSON}'"
    if type:
        where += " AND type=:type"
        params["type"] = type
    if search and search.strip():
        where += " AND (name ILIKE :q OR phone ILIKE :q)"
        params["q"] = f"%{search.strip()}%"
    return where, params


@router.get("")
async def list_suppliers(type: SupplierType | None = None, include_inactive: bool = False,
                         inactive_with_balance: bool = False, people: bool = False,
                         search: str | None = Query(None, max_length=128),
                         page: int = Query(1, ge=1), page_size: int = Query(200, ge=1, le=1000),
                         db: AsyncSession = Depends(get_db), user=Depends(require_perm("purchases", "finance", "accounting:view"))):
    """Suppliers with their balances: for purchasing, finance and the ledger's party picker (which
    loads up to 1,000). `search`: part of the name or the phone. `people`: also those a module owes (finance)."""
    from app.framework.fields import masker

    where, params = supplier_filters(type, include_inactive, search, inactive_with_balance, _people(user, people))
    total = (await db.execute(text(f"SELECT COUNT(*) FROM suppliers WHERE tenant_id = :tid AND {where}"), params)).scalar()
    r = await db.execute(text(f"SELECT * FROM suppliers WHERE tenant_id = :tid AND {where} ORDER BY name OFFSET :offset LIMIT :limit"),
                         {**params, "offset": (page - 1) * page_size, "limit": page_size})
    mask = await masker(db, "supplier", user)
    items = [{**row._mapping, "extra": mask(row._mapping["extra"])} for row in r.fetchall()]
    return Page(items=items, total=total, page=page, size=page_size, pages=-( -total // page_size))


@router.get("/summary")
async def suppliers_summary(type: SupplierType | None = None, include_inactive: bool = False, people: bool = False,
                            search: str | None = Query(None, max_length=128),
                            db: AsyncSession = Depends(get_db), user=Depends(require_perm("purchases", "finance", "accounting:view"))):
    """What the supplier list's cards show, over every supplier of the search (not one page).

    `total` counts the suppliers the list shows (active ones unless `include_inactive`). What we owe
    never depends on that: stopping a supplier does not settle their account, so `due_count`,
    `total_payables` and `settled_count` count stopped suppliers too (a stopped supplier with nothing
    open is not counted as settled), and `inactive_with_balance` / `inactive_balance` say how many
    stopped suppliers still have an open balance, and its sum. `owes_us_count` / `owes_us` are the suppliers
    we paid more than we owed, and by how much: they are not settled."""
    where, params = supplier_filters(type, include_inactive, search, people=_people(user, people))
    everyone, _ = supplier_filters(type, True, search, people=people)
    row = (await db.execute(text(f"""
        SELECT (SELECT COUNT(*) FROM suppliers WHERE tenant_id = :tid AND {where}) AS total,
               COUNT(*) FILTER (WHERE balance > 0) AS due_count,
               COALESCE(SUM(balance) FILTER (WHERE balance > 0), 0) AS total_payables,
               COUNT(*) FILTER (WHERE balance = 0 AND (is_active OR :all)) AS settled_count,
               COUNT(*) FILTER (WHERE balance < 0) AS owes_us_count,
               COALESCE(-SUM(balance) FILTER (WHERE balance < 0), 0) AS owes_us,
               COUNT(*) FILTER (WHERE NOT is_active AND balance <> 0) AS inactive_with_balance,
               COALESCE(SUM(balance) FILTER (WHERE NOT is_active AND balance <> 0), 0) AS inactive_balance
        FROM suppliers WHERE tenant_id = :tid AND {everyone}
    """), {**params, "all": include_inactive})).mappings().one()  # noqa: S608
    return dict(row)

@router.post("", status_code=201)
async def create_supplier(data: SupplierIn, db: AsyncSession = Depends(get_db), user=Depends(require_perm("purchases"))):
    payload = data.model_dump()
    payload["extra"] = json.dumps(await _clean_extra(db, payload.get("extra")))
    r = await db.execute(text(
        "INSERT INTO suppliers (id,name,phone,email,tax_id,address,type,notes,balance,extra) VALUES (gen_random_uuid(),:name,:phone,:email,:tax_id,:address,:type,:notes,0,CAST(:extra AS jsonb)) RETURNING id,name,phone,email,tax_id,address,type,balance,notes,extra,created_at"
    ), payload)
    row = dict(r.mappings().one())
    await audit_log(db, "supplier", "create", user.id, user.full_name, row["id"], {"name": row["name"]})
    await db.commit()
    return row

@router.put("/{sid}")
async def update_supplier(sid: uuid.UUID, data: SupplierIn, db: AsyncSession = Depends(get_db), user=Depends(require_perm("purchases"))):
    payload = data.model_dump()
    before = (await db.execute(text("SELECT * FROM suppliers WHERE id=:id AND type<>:person FOR UPDATE"), {"id": sid, "person": PERSON})).mappings().first()
    if before is None:
        raise HTTPException(404, SUPPLIER_NOT_FOUND)
    extra = await _clean_extra(db, payload.get("extra"), current=before["extra"] or {}, partial=data.extra is None)
    if changes := changed(before, {**payload, "extra": extra}, private=PERSONAL):
        await audit_log(db, "supplier", "update", user.id, user.full_name, sid, {"supplier": before["name"], **changes})
    payload["extra"] = json.dumps(extra)
    r = await db.execute(text(
        "UPDATE suppliers SET name=:name,phone=:phone,email=:email,tax_id=:tax_id,address=:address,type=:type,notes=:notes,extra=CAST(:extra AS jsonb) WHERE id=:id RETURNING *"
    ), {**payload, "id": sid})
    row = r.one()
    await db.commit()
    from app.framework.fields import masker

    return {**row._mapping, "extra": (await masker(db, "supplier", user))(row._mapping["extra"])}

@router.delete("/{sid}", status_code=204)
async def delete_supplier(sid: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(require_perm("purchases"))):
    """A supplier with purchases or account movements is never deleted (ADR-014 D4): deactivate it."""
    used = await db.scalar(text("""
        SELECT EXISTS (SELECT 1 FROM purchase_orders WHERE tenant_id = :tid AND supplier_id = :id)
            OR EXISTS (SELECT 1 FROM supplier_transactions WHERE tenant_id = :tid AND supplier_id = :id)
    """), {"tid": bound_tenant_id(), "id": sid})
    if used:
        raise HTTPException(409, "لا يمكن حذف مورد له مشتريات أو حركات حساب. يمكنك إيقافه بدلًا من ذلك")
    # Soft-delete, as before: supplier prices and history may still refer to it.
    await _set_active(db, sid, False, user)


@router.post("/{sid}/deactivate")
async def deactivate_supplier(sid: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(require_perm("purchases"))):
    return await _set_active(db, sid, False, user)


@router.post("/{sid}/activate")
async def activate_supplier(sid: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(require_perm("purchases"))):
    return await _set_active(db, sid, True, user)


async def _set_active(db: AsyncSession, sid: uuid.UUID, active: bool, user) -> dict:
    row = (await db.execute(text("SELECT name, is_active FROM suppliers WHERE id=:id AND type<>:person FOR UPDATE"),
                            {"id": sid, "person": PERSON})).first()
    if row is None:
        raise HTTPException(404, SUPPLIER_NOT_FOUND)
    if row.is_active != active:
        await db.execute(text("UPDATE suppliers SET is_active=:a WHERE id=:id"), {"a": active, "id": sid})
        await audit_log(db, "supplier", "activate" if active else "stop", user.id, user.full_name, sid, {"name": row.name})
    await db.commit()
    return {"id": str(sid), "is_active": active}


@router.get("/{sid}/ledger")
async def supplier_ledger(sid: uuid.UUID, page: int = Query(1, ge=1), page_size: int = Query(100, ge=1, le=500),
                          newest_first: bool = False, db: AsyncSession = Depends(get_db),
                          user=Depends(require_perm("purchases", "finance"))):
    """The supplier's account: invoices, payments, returns and charges in date order, with what we owe
    after each line (over the whole account, so every page is right); {supplier, items, total, pages}.
    Who pays suppliers (`finance`) sees every order's number, anyone else only those of their branches."""
    from app.activities.general.modules.purchases.service import supplier_statement
    from app.platform.permissions.branches import readable

    account = await supplier_statement(db, sid, page, page_size, newest_first, branches=await readable(db, user, also=("finance",)))
    if account["supplier"]["type"] == PERSON and not can(user, "finance"):
        raise HTTPException(404, SUPPLIER_NOT_FOUND)
    return account


@router.post("/{sid}/transactions", status_code=201)
async def add_transaction(sid: uuid.UUID, data: TxIn, db: AsyncSession = Depends(get_db), current_user=Depends(require_perm("finance")),
                          idempotency_key: str | None = Header(None, alias="Idempotency-Key")):
    """debit = an amount we owe (+), credit = a payment to the supplier (−) from a safe or wallet.
    Both move money or what we owe and post to the ledger, so they need `finance` (PUR-1)."""
    from app.activities.general.modules.purchases.service import record_supplier_transaction

    key = idempotency.key_of(idempotency_key, data.client_id)
    if (first := await idempotency.claim(db, "supplier.transaction", key, {"supplier_id": sid, **data.model_dump(exclude={"client_id"})}, current_user.id)) is not None:
        return first
    row = await record_supplier_transaction(db, sid, data.amount, data.type, current_user, reference_doc=data.reference_doc,
                                            notes=data.notes, method=data.method, safe_id=data.safe_id, wallet_id=data.wallet_id)
    result = {"ok": True, "id": str(row["id"])}
    await idempotency.remember(db, "supplier.transaction", key, result)
    await db.commit()
    return result
