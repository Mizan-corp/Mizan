"""The purchase order as a printed document, opened in a browser tab with a print token
(platform/printing/README.md). The addresses under /print are the ones it had before it moved here."""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Response
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.purchases import printing
from app.activities.general.modules.purchases.models.purchase import PurchaseOrder
from app.db.base import get_db
from app.dependencies import get_print_user
from app.platform.auth.models.user import User
from app.platform.printing.fallback import pdf_response
from app.platform.printing.routes import PrintRoute, allow, guard, not_found

router = APIRouter(tags=["purchases"], route_class=PrintRoute)
Lang = Literal["ar", "en"]


async def printed_order(po_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_print_user)) -> uuid.UUID:
    """The order's id, once the user may print it: `purchases`, and its branch."""
    allow(user, ("purchases",), "ليس لديك صلاحية طباعة المشتريات")
    branch = (await db.execute(select(PurchaseOrder.warehouse_id).where(PurchaseOrder.id == po_id))).first()
    if branch is None:
        raise not_found("أمر الشراء")
    await guard(db, user, branch, "أمر الشراء")
    return po_id


@router.get("/print/purchase/{po_id}", response_class=HTMLResponse, include_in_schema=False)
@router.get("/purchases/{po_id}/document", response_class=HTMLResponse)
async def purchase_document(lang: Lang = "ar", po_id: uuid.UUID = Depends(printed_order), db: AsyncSession = Depends(get_db)):
    page, _ = await printing.document(db, po_id, lang, dialog=True)
    return HTMLResponse(page)


@router.get("/print/pdf/purchase/{po_id}", response_class=Response, include_in_schema=False)
@router.get("/purchases/{po_id}/document/pdf", response_class=Response)
async def purchase_document_pdf(lang: Lang = "ar", po_id: uuid.UUID = Depends(printed_order), db: AsyncSession = Depends(get_db)):
    return await pdf_response(*await printing.document(db, po_id, lang))
