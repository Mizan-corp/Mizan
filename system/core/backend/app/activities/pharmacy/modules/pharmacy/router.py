"""Pharmacy: the formulary, batches, prescriptions and the controlled-drug register.

One system with the rest of the ERP (ADR-006 phase 4): a drug is a product with the inventory
pharmacy variant's fields (scientific name, form, strength, prescription, controlled); its stock
is kept in batches (the `batches` module); dispensing is a sale made at the POS (pharmacy
variant), which records the prescription and the controlled-drug log. The pharmacy's older own
tables (pharmacy_drugs, pharmacy_batches) are kept read-only; v63 moved their data here.
"""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.services.stock import lock_balances
from app.activities.pharmacy.modules.batches import service as batches
from app.activities.pharmacy.modules.batches.router import LOT_NOT_FOUND
from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.audit.service import log as audit_log
from app.platform.permissions.branches import must_change, readable
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id

router = APIRouter(prefix="/pharmacy", tags=["Pharmacy Module"])

DRUG_SQL = """
    SELECT p.id, p.name AS trade_name, p.code, p.barcode, p.retail_price AS unit_price, p.unit,
           p.extra->>'scientific_name' AS scientific_name, p.extra->>'dosage_form' AS dosage_form,
           p.extra->>'strength' AS strength,
           COALESCE((p.extra->>'requires_prescription')::boolean, false) AS requires_prescription,
           COALESCE((p.extra->>'is_controlled')::boolean, false) AS is_controlled,
           COALESCE((SELECT sum(l.qty) FROM batches_lots l WHERE l.product_id = p.id AND l.status = 'active'
                     AND (l.expiry_date >= CAST(:today AS date)
                          OR l.expiry_date IS NULL AND NOT COALESCE((p.extra->>'is_controlled')::boolean, false))), 0) AS sellable_qty,
           COALESCE((SELECT sum(b.qty) FROM stock_balances b WHERE b.product_id = p.id), 0) AS stock_qty,
           (SELECT min(l.expiry_date) FROM batches_lots l WHERE l.product_id = p.id AND l.qty > 0
                AND l.expiry_date >= CAST(:today AS date)) AS nearest_expiry
    FROM products p WHERE p.tenant_id = :tid
"""


class CreateDrugRequest(BaseModel):
    trade_name: str = Field(min_length=1, max_length=256)
    scientific_name: str = ""
    dosage_form: str | None = None
    strength: str = ""
    code: str | None = None
    barcode: str | None = None
    unit_price: Decimal = Field(default=Decimal("0"), ge=0)
    is_controlled: bool = False
    requires_prescription: bool = False


@router.get("/summary")
async def summary(db: AsyncSession = Depends(get_db), user=Depends(require_perm("inventory", "pos"))):
    """The page's counts; batches and prescriptions of the branches its lists show the user. `undated_*`: what the
    expired and the expiring say nothing of."""
    today = clock.today()
    params = {"tid": bound_tenant_id(), "today": today, "midnight": clock.day_start(today)}
    scope = await readable(db, user)
    lots, sold = scope.sql("warehouse_id", params), scope.sql("s.warehouse_id", params)
    row = (await db.execute(text(f"""
        SELECT
          (SELECT count(*) FROM products WHERE tenant_id = :tid AND is_active AND extra ? 'scientific_name') AS drugs,
          (SELECT count(*) FROM products WHERE tenant_id = :tid AND is_active AND (extra->>'requires_prescription')::boolean) AS prescription_only,
          (SELECT count(*) FROM products WHERE tenant_id = :tid AND is_active AND (extra->>'is_controlled')::boolean) AS controlled,
          (SELECT count(*) FROM batches_lots WHERE tenant_id = :tid AND qty > 0 AND expiry_date < CAST(:today AS date){lots}) AS expired_batches,
          (SELECT count(*) FROM batches_lots WHERE tenant_id = :tid AND qty > 0 AND expiry_date >= CAST(:today AS date)
                AND expiry_date <= CAST(:today AS date) + 90{lots}) AS expiring_batches,
          (SELECT count(*) FROM pharmacy_prescriptions rx LEFT JOIN sales s ON s.id = rx.sale_id
                WHERE rx.tenant_id = :tid AND rx.dispensed_at >= :midnight AND (rx.sale_id IS NULL OR (true{sold}))) AS prescriptions_today
    """), params)).mappings().one()
    return {**row, **await batches.undated_totals(db, scope)}


@router.get("/drugs")
async def list_drugs(search: str | None = None, db: AsyncSession = Depends(get_db),
                     _=Depends(require_perm("inventory", "pos"))):
    """The formulary: products with drug details, their sellable stock and nearest expiry."""
    where = " AND p.is_active AND (p.extra ? 'scientific_name' OR p.extra ? 'requires_prescription')"
    params: dict = {"tid": bound_tenant_id(), "today": clock.today()}
    if search:
        where += " AND (p.name ILIKE :s OR p.extra->>'scientific_name' ILIKE :s OR p.barcode = :b OR p.code ILIKE :s)"
        params.update(s=f"%{search}%", b=search)
    rows = (await db.execute(text(DRUG_SQL + where + " ORDER BY p.name LIMIT 300"), params)).mappings().all()
    return [dict(r) for r in rows]


@router.post("/drugs", status_code=201)
async def create_drug(data: CreateDrugRequest, db: AsyncSession = Depends(get_db), user=Depends(require_perm("inventory"))):
    """A new drug is a product (in the 'أدوية' category) with the pharmacy's product fields."""
    from app.activities.general.modules.inventory.schemas.product import ProductCreate
    from app.activities.general.modules.inventory.services.products import create_product

    sub_id = await _drug_subcategory(db)
    extra = {"scientific_name": data.scientific_name, "dosage_form": data.dosage_form, "strength": data.strength,
             "requires_prescription": data.requires_prescription or data.is_controlled,
             "is_controlled": data.is_controlled}
    product = await create_product(db, ProductCreate(
        subcategory_id=sub_id, name=data.trade_name.strip(), code=data.code or None, barcode=data.barcode or None,
        retail_price=data.unit_price, extra={k: v for k, v in extra.items() if v not in ("", None)},
    ), user)
    return {"id": str(product.id), "trade_name": product.name}


async def _drug_subcategory(db: AsyncSession) -> uuid.UUID:
    sub = await db.scalar(text("""
        SELECT s.id FROM subcategories s JOIN categories c ON c.id = s.category_id
        WHERE s.tenant_id = :tid AND c.name = 'أدوية' ORDER BY s.name LIMIT 1
    """), {"tid": bound_tenant_id()})
    if sub:
        return sub
    cat = await db.scalar(text("SELECT id FROM categories WHERE tenant_id = :tid AND name = 'أدوية'"), {"tid": bound_tenant_id()})
    if not cat:
        cat = await db.scalar(text("INSERT INTO categories (id, name) VALUES (gen_random_uuid(), 'أدوية') RETURNING id"))
    return await db.scalar(text(
        "INSERT INTO subcategories (id, category_id, name) VALUES (gen_random_uuid(), :c, 'عام') RETURNING id"), {"c": cat})


@router.get("/drugs/{product_id}/alternatives")
async def alternatives(product_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                       _=Depends(require_perm("inventory", "pos"))):
    """Other products with the same scientific name (same active ingredient), cheapest first."""
    base = (await db.execute(text(DRUG_SQL + " AND p.id = :id"), {"tid": bound_tenant_id(), "id": product_id, "today": clock.today()})).mappings().first()
    if not base:
        raise HTTPException(404, "الدواء غير موجود")
    if not base["scientific_name"]:
        return {"drug": dict(base), "alternatives": []}
    rows = (await db.execute(text(DRUG_SQL + """
        AND p.is_active AND p.id <> :id AND lower(p.extra->>'scientific_name') = lower(:sci)
        ORDER BY p.retail_price
    """), {"tid": bound_tenant_id(), "id": product_id, "sci": base["scientific_name"], "today": clock.today()})).mappings().all()
    return {"drug": dict(base), "alternatives": [dict(r) for r in rows]}


@router.get("/batches")
async def list_batches(db: AsyncSession = Depends(get_db), user=Depends(require_perm("inventory", "pos"))):
    """Batches with stock in the branches the user reads, soonest expiry first (the batches module's data)."""
    params = {"tid": bound_tenant_id(), "today": clock.today()}
    theirs = (await readable(db, user)).sql("l.warehouse_id", params)
    rows = (await db.execute(text(f"""
        SELECT l.id, l.product_id, p.name AS trade_name, p.extra->>'scientific_name' AS scientific_name,
               l.warehouse_id, w.name AS warehouse_name, l.batch_number, l.expiry_date, l.qty AS quantity_on_hand,
               l.unit_cost AS purchase_cost, l.status, (l.expiry_date - CAST(:today AS date)) AS days_left
        FROM batches_lots l JOIN products p ON p.id = l.product_id JOIN warehouses w ON w.id = l.warehouse_id
        WHERE l.tenant_id = :tid AND l.qty > 0{theirs} ORDER BY l.expiry_date NULLS LAST, p.name LIMIT 500
    """), params)).mappings().all()
    return [dict(r) for r in rows]


class LotDate(BaseModel):
    """`qty`: how many of them are of this batch, all when left out. `seen`: how many the screen showed."""
    batch_number: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    expiry_date: date
    qty: Decimal | None = Field(None, gt=0, max_digits=14, decimal_places=3)
    seen: Decimal


@router.get("/batches/undated")
async def undated(search: str = Query("", max_length=100), page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
                  warehouse_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db), user=Depends(require_perm("inventory", "pos"))):
    """The medicines in stock with no expiry date (a count finds them so), in the branches the user reads."""
    return await batches.undated(db, await readable(db, user, warehouse_id), search, page, page_size)


@router.post("/batches/{lot_id}/date")
async def write_date(lot_id: uuid.UUID, data: LotDate, db: AsyncSession = Depends(get_db), user=Depends(require_perm("inventory"))):
    """Writes the batch number and the expiry date of goods that have none, all of them or some."""
    found = (await db.execute(text("SELECT l.warehouse_id, l.product_id, p.name FROM batches_lots l JOIN products p ON p.id = l.product_id "
                                   "WHERE l.id = :l AND l.tenant_id = :t"), {"l": lot_id, "t": bound_tenant_id()})).one_or_none()
    if found is None:
        raise HTTPException(404, LOT_NOT_FOUND)
    await must_change(db, user, found.warehouse_id, missing=LOT_NOT_FOUND, what="التشغيلة دي")
    await lock_balances(db, found.warehouse_id, [found.product_id])  # as a sale does before it takes from the batches
    lot = await batches.locked(db, lot_id)
    if lot is None:
        raise HTTPException(404, LOT_NOT_FOUND)
    into, left = await batches.write_date(db, lot, data.batch_number, data.expiry_date, data.qty, data.seen)
    await audit_log(db, "batch", "date", user.id, user.full_name, found.product_id,
                    {"product": found.name, "batch_number": into.batch_number, "expiry_date": data.expiry_date.isoformat(), "qty": str(data.seen - left)},
                    branch_id=found.warehouse_id)
    await db.commit()
    return {"id": str(into.id), "batch_number": into.batch_number, "expiry_date": data.expiry_date, "left": left}


@router.post("/batches", status_code=410)
async def receive_batch(_=Depends(require_perm("inventory"))):
    """Removed (phase C): it put bought stock in with a free-text supplier, no payable and no ledger
    entry. A batch from a supplier is received on its purchase order (batch number and expiry per
    line); stock already on the shelf when the workspace starts is opening stock (inventory screen)."""
    raise HTTPException(410, "استلام تشغيلة من مورد يُسجَّل الآن باستلام أمر الشراء من شاشة المشتريات (رقم التشغيلة "
                             "وتاريخ الصلاحية لكل سطر): يُضاف المبلغ إلى حساب المورد ويُرحَّل المخزون إلى الدفاتر. "
                             "رصيد البداية يُسجَّل كرصيد افتتاحي من شاشة المخزون")


@router.get("/prescriptions")
async def list_prescriptions(limit: int = Query(200, le=1000), db: AsyncSession = Depends(get_db),
                             user=Depends(require_perm("pos", "sales"))):
    """Prescriptions dispensed, newest first, with the invoice that dispensed them: those of the branches
    the user reads. One dispensed in the clinic has no invoice, and the clinic's records name no branch."""
    params = {"tid": bound_tenant_id(), "n": limit}
    theirs = (await readable(db, user)).sql("s.warehouse_id", params)
    rows = (await db.execute(text(f"""
        SELECT rx.id, rx.rx_number, rx.patient_name, rx.patient_national_id, rx.doctor_name, rx.doctor_license,
               rx.total_amount, rx.status, rx.dispensed_at, rx.sale_id, s.invoice_number
        FROM pharmacy_prescriptions rx LEFT JOIN sales s ON s.id = rx.sale_id
        WHERE rx.tenant_id = :tid AND (rx.sale_id IS NULL OR (true{theirs})) ORDER BY rx.dispensed_at DESC LIMIT :n
    """), params)).mappings().all()
    return [dict(r) for r in rows]


@router.post("/prescriptions")
@router.post("/prescriptions/dispense")
async def dispense_moved():
    """Dispensing is a sale now, so stock, cash and finance stay in one system (ADR-006 phase 4)."""
    raise HTTPException(410, "الصرف يتم الآن من نقطة البيع: أضف الدواء للفاتورة وأدخل بيانات الروشتة")


@router.get("/controlled")
@router.get("/controlled-log")
async def controlled_register(limit: int = Query(300, le=2000), db: AsyncSession = Depends(get_db),
                              user=Depends(require_perm("inventory", "pos"))):
    """The controlled-drug register: every dispense with patient, prescriber and batch, in the branches
    the user reads (a row from before the POS dispensed has no invoice, so no branch)."""
    params = {"tid": bound_tenant_id(), "n": limit}
    theirs = (await readable(db, user)).sql("s.warehouse_id", params)
    rows = (await db.execute(text(f"""
        SELECT c.id, c.logged_at, COALESCE(p.name, d.trade_name) AS trade_name, c.batch_number, c.quantity,
               c.patient_name, c.patient_national_id, c.prescriber_doctor, c.doctor_license, c.transaction_type,
               c.notes, s.invoice_number
        FROM pharmacy_controlled_logs c
        LEFT JOIN products p ON p.id = c.product_id
        LEFT JOIN pharmacy_drugs d ON d.id = c.drug_id
        LEFT JOIN sales s ON s.id = c.sale_id
        WHERE c.tenant_id = :tid AND (c.sale_id IS NULL OR (true{theirs})) ORDER BY c.logged_at DESC LIMIT :n
    """), params)).mappings().all()
    return [dict(r) for r in rows]
