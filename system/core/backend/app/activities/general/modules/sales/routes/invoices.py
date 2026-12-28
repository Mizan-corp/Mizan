"""Invoices: the branded PDF (GET /invoices/{id}/pdf) and the ready WhatsApp message (GET /invoices/{id}/messages)."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.activities.general.modules.sales.routes.sales import _sale_in_reach
from app.activities.general.modules.sales.services import invoices as invoices_service
from app.activities.general.modules.sales.services.messages import sale_messages
from app.platform.auth.models.user import User

router = APIRouter(prefix="/invoices", tags=["invoices"])

NO_MAIL = "إرسال الفواتير بالبريد غير متاح: بريد ميزان لخدمة ميزان نفسها. ابعت الفاتورة على واتساب وأرفق ملف PDF."


@router.get("/{invoice_id}/pdf")
async def get_invoice_pdf(
    invoice_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perm("sales", "pos")),
):
    """The invoice as a branded PDF (or a printable page where the server can't render PDFs), for
    a sale in a branch the user reaches."""
    await _sale_in_reach(db, invoice_id, current_user)
    content, media, ext, sale = await invoices_service.render_file(db, invoice_id, current_user.tenant_id)
    inv_num = sale.get("invoice_number", str(invoice_id))
    return Response(content=content, media_type=media,
                    headers={"Content-Disposition": f'inline; filename="invoice-{inv_num}.{ext}"'})


@router.get("/{invoice_id}/messages")
async def invoice_messages(
    invoice_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_perm("sales")),
):
    """The ready WhatsApp message about a sale or a quotation, in a branch the user reaches."""
    await _sale_in_reach(db, invoice_id, current_user)
    return await sale_messages(db, invoice_id)


@router.post("/{invoice_id}/send")
async def send_invoice_email(invoice_id: uuid.UUID, _: User = Depends(require_perm("sales"))):
    """Refused: Mizan's mail is for Mizan's own service, not for shops' customers. It stays for older
    clients, until a shop can use a mail server of its own."""
    raise HTTPException(409, NO_MAIL)
