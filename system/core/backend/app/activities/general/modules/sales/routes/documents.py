"""A sale's printed document, opened in a browser tab with a print token (platform/printing/README.md):
the invoice, quotation or return on A4, its PDF, and the till's receipt. The addresses under /print are the
ones they had before they moved here from the platform."""
import re
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Response
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.sales.models.sale import Sale
from app.activities.general.modules.sales.services import invoices, receipts
from app.activities.general.modules.sales.services.papers import Paper
from app.db.base import get_db
from app.dependencies import get_print_user
from app.platform.auth.models.user import User
from app.platform.printing.routes import PrintRoute, guard, not_found

router = APIRouter(tags=["sales"], route_class=PrintRoute)

# Who prints a sale: the counter (pos), sales, and the accountant opening an entry's document.
PERMS = ("sales", "pos", "accounting:view")
Lang = Literal["ar", "en"]


async def printed_sale(sale_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_print_user)) -> uuid.UUID:
    """The sale's id, once the user may print it: the permission, and its branch."""
    branch = (await db.execute(select(Sale.warehouse_id).where(Sale.id == sale_id))).first()
    if branch is None:
        raise not_found("الفاتورة")
    await guard(db, user, PERMS, branch, "ليس لديك صلاحية طباعة الفواتير")
    return sale_id


@router.get("/print/sale/{sale_id}", response_class=HTMLResponse, include_in_schema=False)
@router.get("/sales/{sale_id}/document", response_class=HTMLResponse)
async def sale_document(lang: Lang = "ar", sale_id: uuid.UUID = Depends(printed_sale), db: AsyncSession = Depends(get_db)):
    page, _ = await invoices.document(db, sale_id, lang, dialog=True)
    return HTMLResponse(page)


@router.get("/print/pdf/sale/{sale_id}", response_class=Response, include_in_schema=False)
@router.get("/sales/{sale_id}/document/pdf", response_class=Response)
async def sale_document_pdf(lang: Lang = "ar", sale_id: uuid.UUID = Depends(printed_sale), db: AsyncSession = Depends(get_db)):
    return pdf_response(*await invoices.render_file(db, sale_id, lang))


@router.get("/print/receipt/{sale_id}", response_class=HTMLResponse, include_in_schema=False)
@router.get("/sales/{sale_id}/receipt", response_class=HTMLResponse)
async def sale_receipt(lang: Lang = "ar", sale_id: uuid.UUID = Depends(printed_sale), db: AsyncSession = Depends(get_db)):
    return HTMLResponse(await receipts.receipt(db, sale_id, lang))


def pdf_response(content: bytes, media: str, ext: str, paper: Paper) -> Response:
    name = re.sub(r"[^A-Za-z0-9._-]", "_", paper.number)
    return Response(content, media_type=media, headers={"Content-Disposition": f'inline; filename="{name}.{ext}"'})
