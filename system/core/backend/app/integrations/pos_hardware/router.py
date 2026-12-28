"""API router for POS Hardware & Thermal Printing module."""
from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import require_perm
from app.db.base import get_db
from app.activities.general.modules.sales.routes.documents import Lang
from app.activities.general.modules.sales.services import receipts
from app.platform.auth.models.user import User
from app.platform.printing.roll import DEFAULT_WIDTH, FOOTER_NOTE, HEADER_NOTE, own_note
from app.integrations.pos_hardware.models import PosHardwareProfile

router = APIRouter(prefix="/modules/pos_hardware", tags=["pos-hardware"])

# The receipt printer's settings belong to the counter: whoever sells reads them, the POS and the
# settings change them (they used to need a sign-in only).
READ = require_perm("pos", "sales", "settings")
WRITE = require_perm("pos", "settings")


class HardwareProfileSchema(BaseModel):
    workstation_name: str = "كاشير رئيسي (Workstation 1)"
    printer_type: str = "browser_thermal"
    printer_ip: str | None = None
    printer_port: int = 9100
    paper_width: Literal["80mm", "58mm"] = DEFAULT_WIDTH
    auto_print: bool = True
    cash_drawer_pulse: bool = True
    show_tax_qr: bool = True
    header_note: str | None = Field(HEADER_NOTE, max_length=500)
    footer_note: str | None = Field(None, max_length=500)


@router.get("/config")
async def get_hardware_config(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(READ),
) -> dict[str, Any]:
    """Retrieve active POS hardware profile for current tenant."""
    stmt = select(PosHardwareProfile).order_by(PosHardwareProfile.is_default.desc()).limit(1)
    res = await db.execute(stmt)
    profile = res.scalar_one_or_none()

    if not profile:
        # Create default
        profile = PosHardwareProfile(
            workstation_name="كاشير رئيسي (Workstation 1)",
            printer_type="browser_thermal",
            paper_width=DEFAULT_WIDTH,
            auto_print=True,
            cash_drawer_pulse=True,
            show_tax_qr=True,
            header_note=HEADER_NOTE,
            is_default=True,
        )
        db.add(profile)
        await db.commit()
        await db.refresh(profile)

    return {
        "id": str(profile.id),
        "workstation_name": profile.workstation_name,
        "printer_type": profile.printer_type,
        "printer_ip": profile.printer_ip,
        "printer_port": profile.printer_port,
        "paper_width": profile.paper_width,
        "auto_print": profile.auto_print,
        "cash_drawer_pulse": profile.cash_drawer_pulse,
        "show_tax_qr": profile.show_tax_qr,
        "header_note": profile.header_note,
        "footer_note": own_note(profile.footer_note, profile.updated_at > profile.created_at),
        "footer_suggestion": FOOTER_NOTE,  # one tap in the form writes it; it never prints by itself
        "is_default": profile.is_default,
    }


@router.put("/config")
async def update_hardware_config(
    payload: HardwareProfileSchema,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(WRITE),
) -> dict[str, Any]:
    """Update active POS hardware profile for current tenant."""
    stmt = select(PosHardwareProfile).order_by(PosHardwareProfile.is_default.desc()).limit(1)
    res = await db.execute(stmt)
    profile = res.scalar_one_or_none()

    if not profile:
        profile = PosHardwareProfile(**payload.model_dump(), is_default=True)
        db.add(profile)
    else:
        for k, v in payload.model_dump().items():
            setattr(profile, k, v)
    # Saved by someone, the defaults included: a new shop's printer step is done (tenancy/first_steps.py).
    profile.updated_at = datetime.now(UTC)

    await db.commit()
    await db.refresh(profile)
    return {
        "status": "success",
        "message": "تم حفظ إعدادات عتاد نقاط البيع بنجاح",
        "config": {
            "id": str(profile.id),
            "workstation_name": profile.workstation_name,
            "paper_width": profile.paper_width,
            "auto_print": profile.auto_print,
            "cash_drawer_pulse": profile.cash_drawer_pulse,
            "show_tax_qr": profile.show_tax_qr,
            "header_note": profile.header_note,
            "footer_note": profile.footer_note,
        },
    }


class PreviewRequest(HardwareProfileSchema):
    lang: Lang = "ar"


@router.post("/test-print")
async def generate_test_print(
    payload: PreviewRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(WRITE),
) -> dict[str, str]:
    """The receipt these settings would print (saved or not), with sample lines: the settings screen
    shows it and prints it."""
    html = await receipts.sample(db, width=payload.paper_width, lang=payload.lang, notes=(payload.header_note, payload.footer_note),
                                 cashier=user.full_name or user.username or "")
    return {"paper_width": payload.paper_width, "html": html}
