"""POS, pharmacy variant: dispensing is a sale (uses `pharmacy` and `batches`).

before_confirm: a sale with a prescription-only drug needs the prescriber and the patient; a
controlled drug also needs the patient's national ID and the prescriber's licence. A website order, a quotation and a
draft have nowhere to write them: they are refused, and the till sells it.
after_confirm: the prescription is recorded against the sale (numbered if it had no number; a number used before is
no reason to refuse it, modules/pharmacy/service.py), and
each controlled line goes into the controlled-drug log with the batches it came from.
Batches themselves (first expiry first out) come from the inventory pharmacy variant.
"""
import uuid

from fastapi import HTTPException
from sqlalchemy import select

from app.activities.general.modules.inventory.services.small_unit import units_of
from app.activities.pharmacy.modules.pharmacy.service import rx_number
from app.framework import variants
from app.platform.tenancy.clock import today

NEEDS_RX = ("doctor_name", "patient_name")
NEEDS_CONTROLLED = ("patient_national_id", "doctor_license")
LABELS = {"doctor_name": "الطبيب المعالج", "patient_name": "اسم المريض",
          "patient_national_id": "الرقم القومي للمريض", "doctor_license": "رقم ترخيص الطبيب"}


async def _drugs(db, lines) -> dict:
    from app.activities.general.modules.inventory.models.product import Product

    ids = {line.product_id for line in lines}
    rows = (await db.execute(select(Product.id, Product.name, Product.extra).where(Product.id.in_(ids)))).all()
    return {r.id: (r.name, r.extra or {}) for r in rows}


async def before_confirm(db, activity_id=None, sale=None, lines=(), order=None, **_):
    if not variants.setting("pos", "prescription_check", activity_id, True):
        return None
    drugs = await _drugs(db, lines)
    rx = [name for name, extra in drugs.values() if extra.get("requires_prescription") or extra.get("is_controlled")]
    if not rx:
        return None
    controlled = [name for name, extra in drugs.values() if extra.get("is_controlled")]
    given = sale.extra or {}
    needed = NEEDS_RX + (NEEDS_CONTROLLED if controlled else ())
    missing = [LABELS[k] for k in needed if not str(given.get(k) or "").strip()]
    if missing:
        what = "أدوية مراقبة" if controlled else "أدوية تُصرف بروشتة"
        if order is not None or sale.status in ("quotation", "draft"):  # nowhere to write a prescription on those
            what_it_is = f"الطلب {order.order_number}" if order is not None else f"المستند {sale.invoice_number}"
            raise HTTPException(422, f"{what_it_is} فيه {what} ({'، '.join(controlled or rx)}). "
                                     f"بيعها من نقطة البيع بالروشتة، وبعدها الغي {what_it_is}.")
        raise HTTPException(422, f"الفاتورة فيها {what} ({'، '.join(controlled or rx)}): أدخل {'، '.join(missing)}")
    return None


async def after_confirm(db, activity_id=None, sale=None, lines=(), **_):
    from app.activities.pharmacy.modules.pharmacy.models import PharmacyControlledLog, PharmacyPrescription

    drugs = await _drugs(db, lines)
    given = dict(sale.extra or {})
    rx_lines = [line for line in lines if drugs[line.product_id][1].get("requires_prescription")
                or drugs[line.product_id][1].get("is_controlled")]
    typed = rx_number(given.get("rx_number"))
    if not rx_lines and not typed:
        return None
    given["rx_number"] = typed or f"RX-{today():%Y%m%d}-{uuid.uuid4().hex[:4].upper()}"
    if given != sale.extra:
        sale.extra = given
    total = sum(float(line.qty) * float(line.unit_price) - float(line.discount or 0) for line in rx_lines)
    db.add(PharmacyPrescription(
        rx_number=given["rx_number"], patient_name=given.get("patient_name") or "—",
        doctor_name=given.get("doctor_name") or "—", doctor_license=given.get("doctor_license"),
        patient_national_id=given.get("patient_national_id"), total_amount=total, patient_paid=total,
        status="dispensed", sale_id=sale.id,
    ))
    controlled = [line for line in rx_lines if drugs[line.product_id][1].get("is_controlled")]
    units = await units_of(db, [line.product_id for line in controlled])
    for line in controlled:
        batches = (line.extra or {}).get("batches") or [{"batch_number": (line.extra or {}).get("batch_number") or "—",
                                                          "qty": float(line.qty)}]
        for b in batches:
            db.add(PharmacyControlledLog(
                product_id=line.product_id, sale_id=sale.id, batch_number=b.get("batch_number") or "—",
                patient_name=given.get("patient_name") or "—", patient_national_id=given.get("patient_national_id") or "—",
                prescriber_doctor=given.get("doctor_name") or "—", doctor_license=given.get("doctor_license"),
                quantity=int(round(float(b["qty"]))), transaction_type="dispense",
                unit=units[line.product_id].small_unit if line.small or b.get("small") else None,
                notes=f"فاتورة {sale.invoice_number} — روشتة {given['rx_number']}",
            ))
    return given["rx_number"]
