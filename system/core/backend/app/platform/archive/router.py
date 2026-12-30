"""The document archive. Reading it needs `archive` (it holds customers' names and amounts), as
deleting does, and covers the branches the user reads; filters are typed (an unknown type or a bad date is a 422, never a 500) and dates are
whole days in the workspace's time zone."""
import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy import inspect, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BusinessError, NotFoundError
from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.archived import branches_of, branches_sql, filed_as, kind_of, kind_sql
from app.platform.archive.kinds import NAMES, Kind
from app.platform.archive.models import ArchivedDocument
from app.platform.permissions.branches import must_read, readable
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id

router = APIRouter(prefix="/archive", tags=["archive"])


@router.get("")
async def list_documents(
    doc_type: Kind | None = None,
    search: Annotated[str | None, Query(max_length=128)] = None,
    from_date: date | None = None,
    to_date: date | None = None,
    limit: int = Query(200, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
    user=Depends(require_perm("archive")),
):
    from sqlalchemy import text as sqlt
    if from_date and to_date and from_date > to_date:
        raise BusinessError("تاريخ البداية بعد تاريخ النهاية")
    conditions = ["1=1"]
    params: dict = {"tid": bound_tenant_id(), "limit": limit}
    if doc_type:
        conditions.append(f"ad.doc_type = :filed AND {kind_sql()} = :kind")
        params |= {"filed": filed_as(doc_type), "kind": doc_type.value}
    if search:
        conditions.append("(ad.doc_number ILIKE :search OR ad.customer_name ILIKE :search)")
        params["search"] = f"%{search}%"
    start, end = clock.day_bounds(from_date, to_date)
    if start:
        conditions.append("ad.created_at >= :from_date")
        params["from_date"] = start
    if end:
        conditions.append("ad.created_at < :to_date")
        params["to_date"] = end
    theirs = (await readable(db, user)).sql_any(branches_sql("ad"), params)
    rows = await db.execute(sqlt(f"""
        SELECT ad.*, {kind_sql()} AS kind, u.full_name as created_by_name
        FROM archived_documents ad
        LEFT JOIN users u ON u.id = ad.created_by
        WHERE ad.tenant_id = :tid AND {' AND '.join(conditions)}{theirs}
        ORDER BY ad.created_at DESC LIMIT :limit
    """), params)
    return [_as_read(dict(r._mapping)) for r in rows.fetchall()]


def _as_read(doc: dict) -> dict:
    """`doc_type` is what the document is, not what it is filed as."""
    doc["doc_type"] = doc.pop("kind")
    return doc


async def _document(db: AsyncSession, doc_id: uuid.UUID, user) -> ArchivedDocument:
    doc = (await db.execute(select(ArchivedDocument).where(ArchivedDocument.id == doc_id))).scalar_one_or_none()
    if not doc:
        raise NotFoundError()
    await must_read(db, user, *await branches_of(db, doc_id), missing=NotFoundError().detail)
    return doc


@router.get("/{doc_id}")
async def get_document(doc_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(require_perm("archive"))):
    doc = await _document(db, doc_id, user)
    return {**{c.key: getattr(doc, c.key) for c in inspect(ArchivedDocument).column_attrs}, "doc_type": await kind_of(db, doc_id)}


@router.delete("/{doc_id}", status_code=204)
async def delete_document(doc_id: uuid.UUID, db: AsyncSession = Depends(get_db), user=Depends(require_perm("archive"))):
    doc = await _document(db, doc_id, user)

    # If this archive row is linked to a real business record, don't hard-delete it.
    # Example: shift handover docs referenced by shifts (ref_id = shift.id).
    if doc.ref_id is not None:
        raise BusinessError(f"لا يمكن حذف مستند مرتبط ({NAMES[await kind_of(db, doc_id)]['ar']}) — استخدم إلغاء/تراجع من العملية الأصلية")

    await db.delete(doc)
    await db.commit()
