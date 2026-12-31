"""Pharmacy & Medication Dispensing: business logic.

A prescription's number is the doctor's own, from his pad: two doctors' "1" are two prescriptions, so a number is never refused.
The same number of the same doctor is said: to the cashier before the money is taken, and in the list of prescriptions.
"""
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.imports.values import normalize_name, to_ascii_digits
from app.platform.tenancy.context import bound_tenant_id


def rx_number(typed) -> str:
    """A prescription's number as it is kept: Latin digits, nothing around it."""
    return to_ascii_digits(str(typed or "")).strip()


def _same(number, doctor) -> tuple[str, str] | None:
    """What two prescriptions have in common when they may be one written twice; None when no doctor is on it."""
    who = normalize_name(doctor)
    return (rx_number(number), who) if who.strip("—- ") else None


async def _standing(db: AsyncSession, numbers) -> dict:
    """The prescriptions with these numbers whose invoice wasn't cancelled, oldest first, by `_same`."""
    rows = (await db.execute(text("""
        SELECT rx.id, rx.rx_number, rx.doctor_name, s.invoice_number, COALESCE(s.created_at, rx.dispensed_at) AS at
          FROM pharmacy_prescriptions rx LEFT JOIN sales s ON s.id = rx.sale_id AND s.tenant_id = rx.tenant_id
         WHERE rx.tenant_id = :t AND translate(btrim(rx.rx_number), '٠١٢٣٤٥٦٧٨٩', '0123456789') = ANY(:numbers)
           AND (s.id IS NULL OR s.status <> 'cancelled')
         ORDER BY rx.dispensed_at, rx.id"""), {"t": bound_tenant_id(), "numbers": sorted(numbers)})).mappings().all()
    out: dict = {}
    for r in rows:
        if key := _same(r["rx_number"], r["doctor_name"]):
            out.setdefault(key, []).append(r)
    return out


async def used_before(db: AsyncSession, number: str, doctor: str) -> dict | None:
    """The last prescription of this doctor with this number: its invoice and when. None when there is none."""
    key = _same(number, doctor)
    had = (await _standing(db, {key[0]})).get(key) if key and key[0] else None
    return {"invoice_number": had[-1]["invoice_number"], "at": had[-1]["at"]} if had else None


async def with_repeats(db: AsyncSession, rows: list[dict]) -> list[dict]:
    """The list's rows, each with `repeats`: the prescription before it with the same number and doctor, or None."""
    had = await _standing(db, {rx_number(r["rx_number"]) for r in rows})
    for r in rows:
        same = had.get(_same(r["rx_number"], r["doctor_name"]), [])
        at = next((i for i, x in enumerate(same) if x["id"] == r["id"]), 0)
        r["repeats"] = {"invoice_number": same[at - 1]["invoice_number"], "at": same[at - 1]["at"]} if at else None
    return rows
