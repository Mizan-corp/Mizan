"""Payments recorded by the platform's staff, undoing one, and free periods.

Until online payment is live, a shop pays by agreement: InstaPay, a wallet, a bank transfer or cash. Recording
it makes the invoice an online payment would have made and runs the same activation (subscriptions.py), so
renewals, reminders, the read-only date, receipts and the owner's panel follow it with nothing special.

A free period ("complimentary until ...") is an invoice too, of 0: so it has an end like any other, a payment
made during it starts where it ends, and a plan paid for comes back by itself when the free one is over
(apply_due_plan_changes).
"""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.catalog.plans import DATA
from app.core.exceptions import ConflictError
from app.platform.billing.models import BillingInvoice
from app.platform.billing.plans import PLANS_CONFIG, get_plan_limits
from app.platform.billing.services.subscriptions import (PAID_PLANS, activate_invoice, credit_note, months_days, new_ref,
                                                         paid_until, period_quote)
from app.platform.licensing.services.licences import ensure_licence, get_licence, is_on_premise
from app.platform.tenancy import clock
from app.platform.tenancy.models import Tenant

METHODS = ("instapay", "wallet", "bank_transfer", "cash")
COMPLIMENTARY = "complimentary"
SETUP = "setup"
MAX_MONTHS = 36


def list_price(plan: str, months: int) -> float | None:
    """What `months` of a plan cost by the plans file: full years at the yearly price, the rest by the
    month. None for a plan sold by agreement."""
    cfg = PLANS_CONFIG[plan]
    if not cfg["price_monthly_egp"]:
        return None
    return float(cfg["price_annual_egp"] * (months // 12) + cfg["price_monthly_egp"] * (months % 12))


async def lock(db: AsyncSession, tenant_id: uuid.UUID) -> Tenant | None:
    """The workspace, held until the caller commits: two payments never start on the same day by mistake."""
    return await db.scalar(select(Tenant).where(Tenant.id == tenant_id).with_for_update().execution_options(populate_existing=True))


def _running(tenant_id: uuid.UUID, now: datetime):
    return select(BillingInvoice).where(BillingInvoice.tenant_id == tenant_id, BillingInvoice.status == "paid",
                                        BillingInvoice.period_end > now)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _moment(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


# ── Undo ─────────────────────────────────────────────────────────────────────────────────────────

async def snapshot(db: AsyncSession, tenant_id: uuid.UUID) -> dict | None:
    """A workspace's plan and paid time as they are now, before a payment changes them."""
    t = await db.get(Tenant, tenant_id)
    if t is None:
        return None
    lic = await get_licence(db, t.id) if is_on_premise(t) else None
    running = (await db.scalars(_running(t.id, datetime.now(UTC)))).all()
    return {"plan": t.plan, "status": t.status, "limits": t.limits, "trial_ends_at": _iso(t.trial_ends_at),
            "paid_until": _iso(t.paid_until), "licence_until": _iso(lic.valid_until) if lic else None,
            "periods": [{"id": str(i.id), "end": _iso(i.period_end), "notes": i.notes} for i in running]}


async def refuse_void(db: AsyncSession, invoice: BillingInvoice) -> str | None:
    """Why this payment can't be undone, or None. The panel shows it beside the button."""
    if invoice.status != "paid":
        return "Only a paid invoice can be voided"
    if (invoice.payment_gateway_ref or "").startswith("paymob"):
        return "Paid online: refund it at Paymob"
    if invoice.months == 0:  # one-off items alone changed no plan and no date
        return None
    if invoice.undo is None:
        return "Recorded before payments could be voided"
    later = await db.scalar(select(BillingInvoice.invoice_ref).where(
        BillingInvoice.tenant_id == invoice.tenant_id, BillingInvoice.status == "paid", BillingInvoice.id != invoice.id,
        BillingInvoice.created_at > invoice.created_at, func.coalesce(BillingInvoice.months, 1) != 0).order_by(
        BillingInvoice.created_at.desc()).limit(1))
    return f"Void {later} first: it came after this one" if later else None


async def void(db: AsyncSession, invoice: BillingInvoice, reason: str) -> Tenant | None:
    """Undo a recorded payment: the invoice stays, void, and the workspace goes back to the plan and the
    dates it had. Only the last one, so nothing is left hanging on it. The caller commits."""
    tenant = await lock(db, invoice.tenant_id)
    await db.refresh(invoice, with_for_update=True)
    if refusal := await refuse_void(db, invoice):
        raise ConflictError(refusal)
    invoice.status, invoice.voided_at, invoice.void_reason = "void", datetime.now(UTC), reason
    if invoice.months == 0 or tenant is None:
        return tenant
    was = invoice.undo
    for old in was["periods"]:
        row = await db.get(BillingInvoice, uuid.UUID(old["id"]))
        if row is not None and row.status == "paid":
            row.period_end, row.notes = _moment(old["end"]), old["notes"]
    tenant.plan, tenant.limits = was["plan"], was["limits"]
    tenant.trial_ends_at, tenant.paid_until = _moment(was["trial_ends_at"]), _moment(was["paid_until"])
    if tenant.status != "suspended":
        tenant.status = was["status"]
    if was["licence_until"] and is_on_premise(tenant):
        lic = await ensure_licence(db, tenant)
        lic.valid_until = _moment(was["licence_until"])
    return tenant


# ── A payment ────────────────────────────────────────────────────────────────────────────────────

async def quote(db: AsyncSession, tenant: Tenant, *, plan: str, months: int, amount: float | None = None) -> dict:
    """What `months` of `plan` cost by the list, and when they would run if recorded now."""
    price = list_price(plan, months)
    paid = amount if amount is not None else (price or 0.0)
    return {"plan": plan, "months": months, "list_price_egp": price,
            **await period_quote(db, tenant, plan=plan, amount=paid, days=months_days(months))}


async def setup_state(db: AsyncSession, tenant_id: uuid.UUID) -> dict:
    """The setup fee, and what the launch offer has given: `free_used` of the first shops."""
    offer = DATA["setup"]
    rows = (await db.execute(select(BillingInvoice.tenant_id, BillingInvoice.items).where(
        BillingInvoice.status == "paid", BillingInvoice.items != []))).all()
    setups = [(tid, i) for tid, items in rows for i in items if i["key"] == SETUP]
    return {"price_egp": offer["price_egp"], "first_shops_free": offer["first_shops_free"],
            "free_used": len({tid for tid, i in setups if not i["amount_egp"]}),
            "already": any(tid == tenant_id for tid, _ in setups)}


def _received_at(day: date, now: datetime) -> datetime:
    """The day the money came, at noon; today's is now."""
    return now if day == clock.today() else datetime.combine(day, time(12), clock.TZ).astimezone(UTC)


async def record_payment(db: AsyncSession, tenant_id: uuid.UUID, *, key: uuid.UUID, plan: str | None, months: int, amount: float,
                         setup: dict | None, method: str, reference: str | None, received_on: date,
                         note: str | None) -> tuple[BillingInvoice, bool]:
    """A payment that arrived: `months` of `plan` for `amount`, and the setup fee if one was paid
    ({"amount_egp", "reason"}). With no plan it is the setup alone and changes no plan and no date.
    Returns (the paid invoice, whether it is new): `key` is made once per form, so a second press finds the
    first payment. The caller commits."""
    tenant = await lock(db, tenant_id)
    done = await db.get(BillingInvoice, key)
    if done is not None:
        if done.tenant_id != tenant_id:
            raise ConflictError("Open the form again: this one was used for another workspace")
        return done, False
    if tenant.status == "suspended":
        raise ConflictError("This workspace is suspended: reactivate it first, then record the payment")
    if reference:
        twice = await db.scalar(select(BillingInvoice.invoice_ref).where(
            BillingInvoice.status == "paid", BillingInvoice.payment_method == method,
            func.lower(BillingInvoice.payment_gateway_ref) == reference.lower()).limit(1))
        if twice:
            raise ConflictError(f"This reference is already recorded, on {twice}")
    now = datetime.now(UTC)
    items = [{"key": SETUP, "amount_egp": float(setup["amount_egp"]), "reason": setup.get("reason")}] if setup else []
    invoice = BillingInvoice(
        id=key, tenant_id=tenant.id, invoice_ref=new_ref(now), plan=plan or tenant.plan,
        billing_cycle="annual" if months == 12 else "monthly", months=months, items=items,
        amount_egp=round(amount + sum(i["amount_egp"] for i in items), 2), payment_method=method, status="pending",
        period_start=now, created_at=now, notes=note)
    received = _received_at(received_on, now)
    if not months:
        invoice.status, invoice.paid_at, invoice.payment_gateway_ref = "paid", received, reference
        db.add(invoice)
        await db.flush()
        return invoice, True

    # An online checkout left open is abandoned, as when the owner starts another.
    await db.execute(update(BillingInvoice).where(
        BillingInvoice.tenant_id == tenant.id, BillingInvoice.status == "pending",
        BillingInvoice.payment_method == "paymob").values(status="cancelled"))
    q = await period_quote(db, tenant, plan=plan, amount=amount, days=months_days(months))
    invoice.period_start, invoice.period_end = q["period_start"], q["period_end"]
    invoice.notes = "\n".join(x for x in (credit_note(tenant, q), note) if x) or None
    db.add(invoice)
    await db.flush()
    await activate_invoice(db, invoice, reference=reference, received_at=received)
    if not reference:
        invoice.payment_gateway_ref = None
    return invoice, True


# ── A plan without a payment ─────────────────────────────────────────────────────────────────────

async def _end_free_periods(db: AsyncSession, tenant_id: uuid.UUID, now: datetime) -> None:
    for old in (await db.scalars(_running(tenant_id, now).where(BillingInvoice.payment_method == COMPLIMENTARY))).all():
        old.period_end = max(old.period_start, now)


async def give_free_period(db: AsyncSession, tenant: Tenant, *, plan: str, until: date, reason: str) -> BillingInvoice:
    """`plan` for nothing, to the end of `until`. It replaces an earlier free period; time that was paid for stays
    and runs on after it. The caller locked the workspace, and commits."""
    now = datetime.now(UTC)
    # The day's last second, not the next midnight: every screen, email and licence prints the end as a date.
    end = (clock.day_start(until + timedelta(days=1)) - timedelta(seconds=1)).astimezone(UTC)
    paid = (await db.scalars(_running(tenant.id, now).where(BillingInvoice.payment_method != COMPLIMENTARY))).all()
    for inv in paid:
        if PAID_PLANS.index(inv.plan) > PAID_PLANS.index(plan):
            raise ConflictError(f"It paid for a bigger plan until {clock.local_date(inv.period_end)} ({inv.invoice_ref})")
        if inv.plan == plan and inv.period_end >= end:
            raise ConflictError(f"It already paid for this plan until {clock.local_date(inv.period_end)} ({inv.invoice_ref})")
    before = await snapshot(db, tenant.id)
    await _end_free_periods(db, tenant.id, now)
    invoice = BillingInvoice(
        id=uuid.uuid4(), tenant_id=tenant.id, invoice_ref=new_ref(now), plan=plan, billing_cycle="monthly", months=None,
        items=[], amount_egp=0.0, payment_method=COMPLIMENTARY, status="paid", paid_at=now, period_start=now,
        period_end=end, created_at=now, notes=reason, undo=before)
    db.add(invoice)
    await db.flush()
    tenant.plan, tenant.limits, tenant.trial_ends_at = plan, get_plan_limits(plan), None
    tenant.paid_until = await paid_until(db, tenant.id)
    if tenant.status != "suspended":
        tenant.status = "active"
    if is_on_premise(tenant):
        lic = await ensure_licence(db, tenant)
        lic.valid_until = tenant.paid_until
    return invoice


async def back_to_trial(db: AsyncSession, tenant: Tenant, *, days: int) -> None:
    """A trial from now. Not while there is time it paid for: void the payment instead. The caller locked the
    workspace, and commits."""
    now = datetime.now(UTC)
    paid = await db.scalar(_running(tenant.id, now).where(BillingInvoice.payment_method != COMPLIMENTARY).limit(1))
    if paid is not None:
        raise ConflictError(f"It paid until {clock.local_date(paid.period_end)}: void {paid.invoice_ref} if that was a mistake")
    await _end_free_periods(db, tenant.id, now)
    tenant.plan, tenant.limits, tenant.paid_until = "trial", get_plan_limits("trial"), None
    tenant.trial_ends_at = now + timedelta(days=days)
    if tenant.status == "expired":
        tenant.status = "active"
