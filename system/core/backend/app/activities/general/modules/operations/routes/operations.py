"""Stock operation documents (archived in archived_documents):
- إذن صرف (dispatch): stock moves from one warehouse to another; cancelling moves it back.
- طلب نواقص (stock_request): a request document; no stock moves until it is approved
  (`operations:approve`) and fulfilled, which makes a dispatch (OPS-4); or it is cancelled.
Goods from a supplier come in through a purchase order (/purchases), never here.

A retried dispatch or request (a double click, a lost answer) names its attempt with an
`Idempotency-Key` header or a `client_id` in the body and gets the first answer back (OPS-5).
"""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.framework import idempotency
from app.activities.general.modules.operations import service
from app.activities.general.modules.operations.schemas import (
    ApproveRequest,
    DispatchRequest,
    EnoughOut,
    EnoughRequest,
    FulfilRequest,
    RequestOut,
    StockRequestRequest,
)
from app.platform.archive.models import DocType
from app.platform.auth.models.user import User
from app.platform.permissions.branches import readable

router = APIRouter(prefix="/operations", tags=["operations"])


class CancelRequest(BaseModel):
    reason: str | None = Field(None, max_length=500)


async def _once(db: AsyncSession, scope: str, key_header: str | None, data, user: User, work) -> dict:
    key = idempotency.key_of(key_header, data.client_id)
    replay = await idempotency.claim(db, scope, key, data.model_dump(mode="json"), user.id)
    if replay is not None:
        return replay
    result = await work()
    await idempotency.remember(db, scope, key, result)
    await db.commit()
    return result


@router.post("/dispatch")
async def dispatch_order(data: DispatchRequest, db: AsyncSession = Depends(get_db),
                         current_user: User = Depends(require_perm("operations")),
                         idempotency_key: str | None = Header(None, alias="Idempotency-Key")):
    """إذن صرف — نقل بضاعة من مخزن إلى معرض."""
    return await _once(db, "operations.dispatch", idempotency_key, data, current_user,
                       lambda: service.dispatch(db, data, current_user))


@router.post("/goods-receipt", status_code=410)
async def goods_receipt(_: User = Depends(require_perm("operations"))):
    """Removed (OPS-1): it put stock and its cost in with no supplier and no ledger entry."""
    raise HTTPException(410, "استلام البضاعة من مورد يُسجَّل الآن بأمر شراء من شاشة المشتريات "
                             "(المورد، المستحق له، وقيد المخزون في الدفاتر) — هذه العملية لم تعد متاحة هنا")


@router.post("/stock-request")
async def stock_request(data: StockRequestRequest, db: AsyncSession = Depends(get_db),
                        current_user: User = Depends(require_perm("operations")),
                        idempotency_key: str | None = Header(None, alias="Idempotency-Key")):
    """طلب نواقص — مستند طلب توريد بدون حركة مخزون فورية."""
    return await _once(db, "operations.stock_request", idempotency_key, data, current_user,
                       lambda: service.request_stock(db, data, current_user))


@router.post("/{doc_id}/cancel")
async def cancel_dispatch(doc_id: uuid.UUID, data: CancelRequest | None = None, db: AsyncSession = Depends(get_db),
                          current_user: User = Depends(require_perm("operations:cancel"))):
    """إلغاء إذن صرف — تعود البضاعة إلى مخزن المصدر (managers: `operations:cancel`)."""
    result = await service.cancel_dispatch(db, doc_id, current_user, data.reason if data else None)
    await db.commit()
    return result


@router.post("/stock-requests/enough", response_model=list[EnoughOut])
async def enough_there(data: EnoughRequest, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("operations"))):
    """Whether the branch asked has enough of each product, for who may read it: never a quantity."""
    return await service.enough(db, user, data.warehouse_id, data.items)


@router.get("/stock-requests/{doc_id}", response_model=RequestOut)
async def get_stock_request(doc_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                            user: User = Depends(require_perm("operations", "operations:approve"))):
    return await service.request_out(db, doc_id, user)


@router.post("/stock-requests/{doc_id}/approve")
async def approve_stock_request(doc_id: uuid.UUID, data: ApproveRequest | None = None, db: AsyncSession = Depends(get_db),
                                current_user: User = Depends(require_perm("operations:approve"))):
    """اعتماد طلب مخزون معلّق (`operations:approve`)."""
    result = await service.approve_request(db, doc_id, current_user, data.note if data else None, data.items if data else None)
    await db.commit()
    return result


@router.post("/stock-requests/{doc_id}/fulfil")
async def fulfil_stock_request(doc_id: uuid.UUID, data: FulfilRequest | None = None, db: AsyncSession = Depends(get_db),
                               current_user: User = Depends(require_perm("operations")),
                               idempotency_key: str | None = Header(None, alias="Idempotency-Key")):
    """صرف طلب معتمد: إذن صرف من مخزن المصدر إلى المخزن الطالب بالكميات المطلوبة أو أقل."""
    data = data or FulfilRequest()
    return await _once(db, f"operations.fulfil:{doc_id}", idempotency_key, data, current_user,
                       lambda: service.fulfil_request(db, doc_id, current_user, data.items, data.notes,
                                                      arrived=data.arrived, carrier=data.carrier))


@router.post("/stock-requests/{doc_id}/cancel")
async def cancel_stock_request(doc_id: uuid.UUID, data: CancelRequest | None = None, db: AsyncSession = Depends(get_db),
                               current_user: User = Depends(require_perm("operations"))):
    """إلغاء طلب لم يُصرف: صاحبه، أو من يملك `operations:approve` بسبب مكتوب."""
    result = await service.cancel_request(db, doc_id, current_user, data.reason if data else None)
    await db.commit()
    return result


@router.get("/")
async def list_operations(
    doc_type: Literal["dispatch_order", "goods_receipt", "stock_request"] | None = None,
    status: Literal["done", "pending", "approved", "fulfilled", "cancelled"] | None = None,
    page: int = Query(1, ge=1, le=100000),
    page_size: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("operations")),
):
    """The operation documents (dispatch, past goods receipts, stock requests) with an end in a branch
    the user reads, newest first: {items, total, page, pages}."""
    return await service.list_documents(db, DocType(doc_type) if doc_type else None, page, page_size, status,
                                        branches=await readable(db, user))
