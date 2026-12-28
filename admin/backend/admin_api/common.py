"""Helpers shared by the admin routers."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import HTTPException, Request
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.client_ip import client_ip
from app.platform.tenancy.models import PlatformAuditLog, Tenant
from app.platform.auth.models.staff import PlatformStaff


async def bypass_rls(db: AsyncSession) -> None:
    """Admin reads span every workspace. The setting is transaction-local, so
    call it again after any commit before reading tenant-scoped tables."""
    await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))


async def get_tenant(db: AsyncSession, tenant_id: uuid.UUID) -> Tenant:
    tenant = await db.get(Tenant, tenant_id)
    if not tenant:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return tenant


async def record(
    db: AsyncSession,
    actor: PlatformStaff,
    action: str,
    *,
    tenant_id: uuid.UUID | None = None,
    request: Request | None = None,
    **details: Any,
) -> None:
    """Append to the platform audit log and commit.

    The workspace name is stored with the entry so the log stays readable
    after a workspace is renamed or deleted."""
    await bypass_rls(db)
    if tenant_id and "workspace_name" not in details:
        details["workspace_name"] = await db.scalar(select(Tenant.name).where(Tenant.id == tenant_id))
    db.add(PlatformAuditLog(
        id=uuid.uuid4(),
        platform_user_id=actor.id,
        tenant_id=tenant_id,
        action=action,
        ip_address=client_ip(request) if request and request.client else None,
        user_agent=request.headers.get("user-agent") if request else None,
        details={k: v for k, v in details.items() if v is not None},
    ))
    await db.commit()


async def tenant_names(db: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    rows = (await db.execute(select(Tenant.id, Tenant.name).where(Tenant.id.in_(ids)))).all()
    return dict(rows)


async def staff_names(db: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    """Who did it, for the audit log. Staff who were removed keep their name."""
    ids = {i for i in ids if i}
    if not ids:
        return {}
    rows = (await db.execute(select(PlatformStaff.id, PlatformStaff.full_name).where(PlatformStaff.id.in_(ids)))).all()
    return dict(rows)


async def invoice_out(db: AsyncSession, i) -> dict:
    """A billing invoice as the panel lists it."""
    from app.platform.billing.services.payments import refuse_void

    cant_void = await refuse_void(db, i) if i.status == "paid" else None
    return {"ref": i.invoice_ref, "plan": i.plan, "cycle": i.billing_cycle, "months": i.months, "items": i.items or [],
            "amount_egp": i.amount_egp, "status": i.status, "method": i.payment_method,
            "reference": i.payment_gateway_ref, "paymob": (i.payment_gateway_ref or "").startswith("paymob-order:"),
            "created_at": iso(i.created_at), "paid_at": iso(i.paid_at), "period_start": iso(i.period_start),
            "period_end": iso(i.period_end), "notes": i.notes, "voided_at": iso(i.voided_at), "void_reason": i.void_reason,
            "cant_void": cant_void,
            # The plan and end date that voiding it goes back to; None when it can't be voided or changed neither.
            "back_to": ({"plan": i.undo["plan"], "until": i.undo["paid_until"] if i.undo["plan"] != "trial" else i.undo["trial_ends_at"]}
                        if i.status == "paid" and i.undo and not cant_void else None)}


def iso(value) -> str | None:
    return value.isoformat() if value else None


def days_until(moment) -> int:
    """Whole days until a moment: rounded up while ahead (1.2 days → 2), and
    counted in completed days once past (−1.2 days → −1)."""
    from datetime import UTC, datetime

    seconds = (moment - datetime.now(UTC)).total_seconds()
    return int(-(-seconds // 86400)) if seconds >= 0 else -int(-seconds // 86400)
