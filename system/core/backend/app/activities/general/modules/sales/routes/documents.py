"""A sale's printed document, opened in a browser tab with a print token (platform/printing/README.md):
the invoice, quotation or return on A4, its PDF, the till's receipt, and the receipt of money taken before
there is a bill. The addresses under /print are the ones they had before they moved here from the platform."""
import re
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.sales.models.held_payment import HeldPayment
from app.activities.general.modules.sales.models.sale import Sale
from app.activities.general.modules.sales.services import invoices, payment_receipt, receipts
from app.activities.general.modules.sales.services.papers import Paper
from app.db.base import get_db
from app.dependencies import get_print_user, require_perm
from app.platform.auth.models.user import User
from app.platform.printing.roll import receipt_words, roll_width, set_roll_width
from app.platform.printing.routes import PrintRoute, allow, guard, not_found

router = APIRouter(tags=["sales"], route_class=PrintRoute)

# Who prints a sale: the counter (pos), sales, and the accountant opening an entry's document.
PERMS = ("sales", "pos", "accounting:view")
Lang = Literal["ar", "en"]
RollWidth = Literal["80mm", "58mm"]
COUNTER = require_perm("pos", "settings")  # who changes the paper in the printer
TILL = require_perm("pos")


async def printed_sale(sale_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_print_user)) -> uuid.UUID:
    """The sale's id, once the user may print it: the permission, and its branch."""
    allow(user, PERMS, "ليس لديك صلاحية طباعة الفواتير")
    branch = (await db.execute(select(Sale.warehouse_id).where(Sale.id == sale_id))).first()
    if branch is None:
        raise not_found("الفاتورة")
    await guard(db, user, branch, "الفاتورة")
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


class PaperOut(BaseModel):
    """`html`: the shop's receipt on that paper, with sample lines, to look at or to try the printer with."""
    width: RollWidth
    html: str


class PaperIn(BaseModel):
    width: RollWidth


@router.get("/sales/receipt/paper", response_model=PaperOut)
async def receipt_paper(width: RollWidth | None = None, lang: Lang = "ar", db: AsyncSession = Depends(get_db), user: User = Depends(COUNTER)):
    """The receipt as it would print on a roll of `width` (the shop's own, when not given)."""
    width = width or await roll_width(db)
    return {"width": width, "html": await receipts.sample(db, width=width, lang=lang, notes=await receipt_words(db),
                                                          cashier=user.full_name or user.username or "")}


class BlankReceipt(BaseModel):
    """The shop's receipt with no sale on it: `page` with a mark where the sale goes, and the words to write it with."""
    lang: str
    width_mm: int
    currency: str
    units: dict[str, str]
    words: dict[str, str | dict[str, str]]
    page: str


@router.get("/sales/receipt/blank", response_model=BlankReceipt)
async def blank_receipt(lang: Lang = "ar", db: AsyncSession = Depends(get_db), _: User = Depends(TILL)):
    """What the till keeps to print a temporary receipt without a connection."""
    return await receipts.blank(db, lang)


@router.put("/sales/receipt/paper", response_model=PaperIn)
async def set_receipt_paper(data: PaperIn, db: AsyncSession = Depends(get_db), _: User = Depends(COUNTER)):
    """The counter sets the roll it has in the printer. What the receipt says is on the settings pages."""
    await set_roll_width(db, data.width, chosen=True)
    await db.commit()
    return data


@router.get("/sales/held/{payment_id}/receipt", response_class=HTMLResponse)
async def held_receipt(payment_id: uuid.UUID, lang: Lang = "ar", db: AsyncSession = Depends(get_db), user: User = Depends(get_print_user)):
    """For whoever takes it at a desk too: he may only open and close his own shift."""
    allow(user, (*PERMS, "shifts", "shifts:own"))
    branch = (await db.execute(select(HeldPayment.warehouse_id).where(HeldPayment.id == payment_id))).first()
    if branch is None:
        raise not_found("الدفعة")
    await guard(db, user, branch, "الدفعة")
    return HTMLResponse(await payment_receipt.payment_receipt(db, payment_id, lang))


def pdf_response(content: bytes, media: str, ext: str, paper: Paper) -> Response:
    name = re.sub(r"[^A-Za-z0-9._-]", "_", paper.number)
    return Response(content, media_type=media, headers={"Content-Disposition": f'inline; filename="{name}.{ext}"'})
