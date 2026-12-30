"""Stock operations: dispatch (warehouse to showroom) and stock request (a document only). Each is
archived; a dispatch moves stock and can be cancelled, which moves it back. Goods from a supplier
are received through a purchase order (the purchases module: supplier, payable and the ledger's
purchase.received), not here. Callers commit.

Numbers (DSP-000001, REQ-000001) count per workspace (PLAT-6, app/platform/archive/numbering.py),
in the document's transaction: a document that fails gives its number back."""
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.inventory.models.stock import MovementType, StockMovement
from app.activities.general.modules.inventory.models.warehouse import Warehouse
from app.activities.general.modules.inventory.schemas.transfer import SendIn, SendLine
from app.activities.general.modules.inventory.services.small_unit import InStock
from app.activities.general.modules.inventory.services.stock import SERVICE, apply_movement, get_balance, no_stock
from app.activities.general.modules.inventory.transfers import service as transfers
from app.activities.general.modules.inventory.transfers.overview import sendable, works_in
from app.activities.general.modules.operations import messages
from app.activities.general.modules.operations.schemas import DispatchRequest, OperationItem, StockRequestRequest
from app.dependencies import verify_warehouse_access
from app.framework.archived import branches_of, branches_sql
from app.platform.archive.models import ArchivedDocument, DocType
from app.platform.audit.service import log as audit_log
from app.platform.permissions.access import can
from app.platform.permissions.branches import Branches, must_read, readable

DOC_TYPES = (DocType.dispatch_order, DocType.goods_receipt, DocType.stock_request)
DISPATCH_NOT_FOUND, REQUEST_NOT_FOUND = "إذن الصرف غير موجود", "طلب المخزون غير موجود"


async def _doc_number(db: AsyncSession, prefix: str) -> str:
    """The workspace's next DSP / REQ number, under a row lock on its counter."""
    from app.platform.archive.numbering import next_number

    return await next_number(db, prefix)


def _qty_text(q) -> str:
    return f"{Decimal(str(q)).normalize():f}"


async def _warehouse(db: AsyncSession, warehouse_id: uuid.UUID) -> Warehouse:
    wh = (await db.execute(select(Warehouse).where(Warehouse.id == warehouse_id))).scalar_one_or_none()
    if not wh:
        raise HTTPException(404, "المخزن غير موجود")
    return wh


async def _products(db: AsyncSession, items: list[OperationItem]) -> dict[uuid.UUID, Product]:
    ids = {i.product_id for i in items}
    found = {p.id: p for p in (await db.execute(select(Product).where(Product.id.in_(ids)))).scalars()}
    if missing := ids - set(found):
        raise HTTPException(404, f"صنف غير موجود ({len(missing)})")
    if service := next((p for p in found.values() if p.kind == SERVICE), None):
        raise HTTPException(400, no_stock(service.name))
    return found


def _archive(db: AsyncSession, doc_type: DocType, doc_number: str, amount: Decimal, metadata: dict,
             created_by: uuid.UUID, ref_id: uuid.UUID) -> ArchivedDocument:
    doc = ArchivedDocument(doc_number=doc_number, doc_type=doc_type, amount=amount, metadata_=metadata,
                           ref_id=ref_id, created_by=created_by)
    db.add(doc)
    return doc


async def dispatch(db: AsyncSession, data: DispatchRequest, user) -> dict:
    """إذن صرف: move goods from one warehouse to another (both must be warehouses the user works in)."""
    from_wh, to_wh = await _warehouse(db, data.from_warehouse_id), await _warehouse(db, data.to_warehouse_id)
    await verify_warehouse_access(db, user, from_wh.id)
    await verify_warehouse_access(db, user, to_wh.id)
    return await _send(db, data, data.items, user)


async def _send(db: AsyncSession, data: DispatchRequest, lines, user, *, arrived: bool = True, carrier: str | None = None,
                request_number: str | None = None) -> dict:
    """A transfer (inventory/transfers), by the document it is archived as."""
    t = await transfers.send(db, SendIn(from_warehouse_id=data.from_warehouse_id, to_warehouse_id=data.to_warehouse_id, note=data.notes,
                                        items=[SendLine(product_id=i.product_id, qty=i.qty, note=i.note) for i in lines],
                                        arrived=arrived, carrier=carrier), user, request_number=request_number)
    doc_id = await db.scalar(select(ArchivedDocument.id).where(ArchivedDocument.ref_id == t.id, ArchivedDocument.doc_type == DocType.dispatch_order))
    return {"id": str(doc_id), "doc_number": t.number, "doc_type": "dispatch_order", "items_count": len(lines)}


async def request_stock(db: AsyncSession, data: StockRequestRequest, user) -> dict:
    """طلب نواقص: a supply request document; no stock moves. The requester asks for goods into a
    warehouse they work in (`to`); the source may be any warehouse."""
    from_wh, to_wh = await _warehouse(db, data.from_warehouse_id), await _warehouse(db, data.to_warehouse_id)
    await verify_warehouse_access(db, user, to_wh.id)
    products = await _products(db, data.items)
    doc_number = await _doc_number(db, "REQ")
    items_detail = [{"product_id": str(i.product_id), "name": products[i.product_id].name, "qty": float(i.qty)} for i in data.items]
    doc = _archive(db, DocType.stock_request, doc_number, Decimal("0"),
                   {"from": from_wh.name, "to": to_wh.name, "from_id": str(from_wh.id), "to_id": str(to_wh.id),
                    "items": items_detail, "notes": data.notes, "employee": user.full_name, "status": "pending"},
                   user.id, uuid.uuid4())
    await db.flush()
    await audit_log(db, "stock_request", "create", user.id, user.full_name, doc.ref_id,
                    {"from": from_wh.name, "to": to_wh.name, "items_count": len(data.items)}, f"طلب نواقص {doc_number}",
                    branch_id=to_wh.id)
    await messages.arrived(db, doc, user, from_wh.id, APPROVE)
    return {"id": str(doc.id), "doc_number": doc_number, "doc_type": "stock_request", "items_count": len(data.items)}


async def cancel_dispatch(db: AsyncSession, doc_id: uuid.UUID, user, reason: str | None = None) -> dict:
    """Cancel a dispatch (OPS-5): what arrived at the destination goes back to the source, by the
    same path as a dispatch (transfer out and in, batches followed), recorded as `dispatch_cancel`
    movements under the dispatch's reference. Refused when the destination no longer holds what it
    received (sold or moved on). The document is kept, marked cancelled, and audited."""
    doc = (await db.execute(select(ArchivedDocument).where(ArchivedDocument.id == doc_id)
                            .with_for_update())).scalar_one_or_none()
    if doc is None or doc.doc_type != DocType.dispatch_order:
        raise HTTPException(404, DISPATCH_NOT_FOUND)
    await must_read(db, user, *await branches_of(db, doc.id), missing=DISPATCH_NOT_FOUND)
    meta = dict(doc.metadata_ or {})
    if meta.get("status") == "cancelled":
        raise HTTPException(400, "إذن الصرف ملغى بالفعل")
    rows = (await db.execute(
        select(StockMovement.product_id, StockMovement.warehouse_id, StockMovement.movement_type,
               func.sum(StockMovement.qty).label("qty"))
        .where(StockMovement.ref_id == doc.ref_id, StockMovement.ref_type == "dispatch")
        .group_by(StockMovement.product_id, StockMovement.warehouse_id, StockMovement.movement_type)
    )).all()
    outs = [r for r in rows if str(r.movement_type).split(".")[-1] == "transfer_out"]
    ins = [r for r in rows if str(r.movement_type).split(".")[-1] == "transfer_in"]
    if not outs or not ins:
        raise HTTPException(400, "لا توجد حركات مخزون مسجلة لهذا الإذن")
    source, destination = outs[0].warehouse_id, ins[0].warehouse_id
    await verify_warehouse_access(db, user, source)
    await verify_warehouse_access(db, user, destination)
    if meta.get("transfer_id"):
        await transfers.undo(db, doc.ref_id, user, reason)
    to_wh = await _warehouse(db, destination)
    names = dict((await db.execute(select(Product.id, Product.name)
                                   .where(Product.id.in_({r.product_id for r in ins})))).all())
    note = f"إلغاء إذن الصرف {doc.doc_number}" + (f" — {reason}" if reason else "")
    for row in sorted(ins, key=lambda r: str(r.product_id)):
        qty = InStock(row.qty)
        balance = await get_balance(db, row.product_id, destination, for_update=True)
        if balance < qty:
            raise HTTPException(400, f"لا يمكن إلغاء الإذن: رصيد «{names.get(row.product_id, '')}» في {to_wh.name} "
                                     f"({_qty_text(balance)}) أقل مما وصله ({_qty_text(qty)})")
        _, taken = await apply_movement(db, product_id=row.product_id, warehouse_id=destination,
                                        movement_type=MovementType.transfer_out, qty=qty, ref_id=doc.ref_id,
                                        ref_type="dispatch_cancel", note=note, created_by=user.id)
        for lot in taken or [None]:
            await apply_movement(db, product_id=row.product_id, warehouse_id=source,
                                 movement_type=MovementType.transfer_in, qty=InStock(lot["qty"]) if lot else qty,
                                 ref_id=doc.ref_id, ref_type="dispatch_cancel", note=note, created_by=user.id, lot=lot)
    meta.update(status="cancelled", cancelled_by=user.full_name, cancelled_at=datetime.now(UTC).isoformat(),
                cancel_reason=reason or "")
    doc.metadata_ = meta
    await audit_log(db, "dispatch", "cancel", user.id, user.full_name, doc.ref_id,
                    {"doc_number": doc.doc_number, "reason": reason or "", "items_count": len(ins)},
                    f"إلغاء إذن الصرف {doc.doc_number}", branch_id=source)
    return {"id": str(doc.id), "doc_number": doc.doc_number, "status": "cancelled"}


# ── Stock requests (OPS-4): pending → approved → fulfilled (a dispatch), or cancelled ──────────

APPROVE, SEND = "operations:approve", "operations"
REQUEST_STATUS_LABEL = {"pending": "قيد الانتظار", "approved": "معتمد", "fulfilled": "تم الصرف", "cancelled": "ملغى"}


async def _request(db: AsyncSession, doc_id: uuid.UUID, user, *, change: bool = True) -> ArchivedDocument:
    """A stock request with an end in a branch the user reads, locked for the change."""
    query = select(ArchivedDocument).where(ArchivedDocument.id == doc_id)
    doc = (await db.execute(query.with_for_update() if change else query)).scalar_one_or_none()
    if doc is None or doc.doc_type != DocType.stock_request:
        raise HTTPException(404, REQUEST_NOT_FOUND)
    await must_read(db, user, *await branches_of(db, doc.id), missing=REQUEST_NOT_FOUND)
    return doc


def _refuse_status(meta: dict, allowed: tuple[str, ...], action: str) -> None:
    status = meta.get("status") or "pending"
    if status not in allowed:
        if status == "cancelled" and (who := meta.get("cancelled_by")):
            why = f" السبب: {meta['cancel_reason']}" if meta.get("cancel_reason") else ""
            raise HTTPException(400, f"الطلب ده اتلغى قبل ما يتبعت. لغاه {who}.{why}")
        raise HTTPException(400, f"لا يمكن {action} طلب حالته «{REQUEST_STATUS_LABEL.get(status, status)}»")


def _warehouse_ids(meta: dict) -> tuple[uuid.UUID, uuid.UUID]:
    try:
        return uuid.UUID(meta["from_id"]), uuid.UUID(meta["to_id"])
    except (KeyError, ValueError, TypeError):
        raise HTTPException(400, "طلب المخزون لا يحدد المخزنين") from None


def _asked(meta: dict, key: str = "items") -> dict[str, Decimal]:
    out: dict[str, Decimal] = {}
    for line in meta.get(key) or []:
        out[str(line["product_id"])] = out.get(str(line["product_id"]), Decimal("0")) + Decimal(str(line["qty"]))
    return out


async def approve_request(db: AsyncSession, doc_id: uuid.UUID, user, note: str | None = None, items: list | None = None) -> dict:
    """Approve a pending request (`operations:approve`, a manager reaching the source warehouse that
    will give the goods), whole or with less of some of it (`items`): who asked is told. Audited; nothing moves yet."""
    doc = await _request(db, doc_id, user)
    meta = dict(doc.metadata_ or {})
    _refuse_status(meta, ("pending",), "اعتماد")
    source, destination = _warehouse_ids(meta)
    await verify_warehouse_access(db, user, source)
    asked = _asked(meta)
    approved = asked if items is None else {str(i.product_id): i.qty for i in items}
    for pid, q in approved.items():
        if pid not in asked:
            raise HTTPException(400, "الصنف ليس ضمن طلب المخزون هذا")
        if q > asked[pid]:
            raise HTTPException(400, f"ما ينفعش توافق على {_qty_text(q)}: المطلوب {_qty_text(asked[pid])}")
    if not any(approved.values()):
        raise HTTPException(400, "كل الكميات صفر. لو مش هتبعت حاجة، ارفض الطلب واكتب السبب.")
    less = sum(1 for pid, q in asked.items() if approved.get(pid, Decimal("0")) < q)
    if less:
        meta["approved_items"] = [{"product_id": pid, "qty": float(q)} for pid, q in approved.items() if q]
        messages.lowered(db, doc, user, less)
    meta.update(status="approved", approved_by=user.full_name, approved_by_id=str(user.id),
                approved_at=datetime.now(UTC).isoformat(), approve_note=note or "")
    doc.metadata_ = meta
    await audit_log(db, "stock_request", "approve", user.id, user.full_name, doc.ref_id,
                    {"doc_number": doc.doc_number, "note": note or "", "lowered": less}, f"اعتماد طلب المخزون {doc.doc_number}",
                    branch_id=destination)
    return doc_out(doc)


async def cancel_request(db: AsyncSession, doc_id: uuid.UUID, user, reason: str | None = None) -> dict:
    """End a request nobody has prepared yet (pending or approved): whoever made it takes it back; a holder of
    `operations:approve` in the source branch refuses it, says why, and who asked is told. Audited."""
    doc = await _request(db, doc_id, user)
    meta = dict(doc.metadata_ or {})
    _refuse_status(meta, ("pending", "approved"), "إلغاء")
    reason, own = (reason or "").strip(), doc.created_by == user.id
    if not own:
        if not can(user, APPROVE):
            raise HTTPException(403, "يلغي الطلبَ صاحبه قبل صرفه، أو من يملك صلاحية اعتماد طلبات المخزون")
        await verify_warehouse_access(db, user, _warehouse_ids(meta)[0])
        if not reason:
            raise HTTPException(400, "اكتب سبب الرفض: اللي طلب البضاعة هيقراه.")
        messages.refused(db, doc, user, reason)
    if meta.get("status") == "approved":
        await messages.ended(db, doc, user, _warehouse_ids(meta)[0], SEND)
    meta.update(status="cancelled", refused=not own, cancelled_by=user.full_name, cancelled_at=datetime.now(UTC).isoformat(),
                cancel_reason=reason)
    doc.metadata_ = meta
    await audit_log(db, "stock_request", "cancel", user.id, user.full_name, doc.ref_id,
                    {"doc_number": doc.doc_number, "reason": reason, "refused": not own}, f"إلغاء طلب المخزون {doc.doc_number}",
                    branch_id=meta.get("to_id") or None)
    return doc_out(doc)


async def enough(db: AsyncSession, user, warehouse_id: uuid.UUID, items: list) -> list[dict]:
    """Whether a branch has these quantities, never how many it has: for who may read that branch. Anyone else gets
    nothing, and nothing says so. A product it hasn't counted is left out: nobody knows."""
    await _warehouse(db, warehouse_id)
    if not (await readable(db, user)).cover(warehouse_id):
        return []
    stock = {x["product_id"]: x for x in await sendable(db, warehouse_id, [i.product_id for i in items])}
    return [{"product_id": i.product_id, "enough": stock[i.product_id]["free"] >= i.qty} for i in items
            if i.product_id in stock and stock[i.product_id]["counted"]]


async def request_out(db: AsyncSession, doc_id: uuid.UUID, user) -> dict:
    """One request as its page shows it, with what was asked and what was approved of each product. What the source
    has is only for who answers the request."""
    doc = await _request(db, doc_id, user, change=False)
    meta = doc.metadata_ or {}
    source, destination = _warehouse_ids(meta)
    status, mine = meta.get("status") or "pending", doc.created_by == user.id
    works = await works_in(db, user)
    here = works is None or source in works
    open_ = status in ("pending", "approved")
    may = {"answer": status == "pending" and here and can(user, APPROVE), "cancel": open_ and mine, "prepare": status == "approved" and here and can(user, "operations")}
    asked = _asked(meta)
    ids = [uuid.UUID(pid) for pid in asked]
    products = {p.id: p for p in (await db.execute(select(Product).where(Product.id.in_(ids)))).scalars()}
    stock = {x["product_id"]: x["free"] for x in await sendable(db, source, ids) if x["counted"]} if may["answer"] else {}
    approved = _asked(meta, "approved_items") if meta.get("approved_items") else asked
    said = {str(x["product_id"]): x["name"] for x in meta.get("items") or []}
    refused = status == "cancelled" and bool(meta.get("refused"))
    return {"id": doc.id, "number": doc.doc_number, "status": status, "refused": refused, "mine": mine, "may": may,
            "from_place": {"id": source, "name": meta.get("from") or ""}, "to_place": {"id": destination, "name": meta.get("to") or ""},
            "asked_by": meta.get("employee") or "", "asked_at": doc.created_at, "note": meta.get("notes") or None,
            "answered_by": meta.get("cancelled_by") if status == "cancelled" else meta.get("approved_by"),
            "answered_at": meta.get("cancelled_at") if status == "cancelled" else meta.get("approved_at"),
            "reason": meta.get("cancel_reason") or None,
            "lines": [{"product_id": pid, "name": products[pid].name if pid in products else said[str(pid)], "name_en": getattr(products.get(pid), "name_en", None),
                       "unit": getattr(products.get(pid), "unit", None) or "", "asked": asked[str(pid)],
                       "approved": approved.get(str(pid), Decimal("0")) if meta.get("approved_at") else None, "available": stock.get(pid)} for pid in ids]}


async def fulfil_request(db: AsyncSession, doc_id: uuid.UUID, user, items: list | None = None,
                         notes: str | None = None, *, arrived: bool = True, carrier: str | None = None) -> dict:
    """Fulfil an approved request: a dispatch (DSP-…) from the source to the requesting warehouse for
    the requested quantities, or less (`items`, each at most what was asked for; a product left out
    isn't sent). The source must hold the stock, and the user must work in both warehouses (as for any
    dispatch). Without `arrived` the goods are only sent (inventory/transfers): the user works in the source,
    and the requesting branch receives them. The request is marked fulfilled with its dispatch; both are audited."""
    doc = await _request(db, doc_id, user)
    meta = dict(doc.metadata_ or {})
    _refuse_status(meta, ("approved",), "صرف")
    source, destination = _warehouse_ids(meta)
    asked = _asked(meta, "approved_items" if meta.get("approved_items") else "items")  # what was approved, when it is less
    if items is None:
        lines = [OperationItem(product_id=uuid.UUID(pid), qty=q) for pid, q in asked.items()]
    else:
        lines = []
        for i in items:
            want = asked.get(str(i.product_id))
            if want is None:
                raise HTTPException(400, "الصنف ليس ضمن طلب المخزون هذا")
            if i.qty > want:
                raise HTTPException(400, f"الكمية المصروفة ({_qty_text(i.qty)}) أكبر من المطلوب ({_qty_text(want)})")
            lines.append(OperationItem(product_id=i.product_id, qty=i.qty, note=i.note))
    if not lines:
        raise HTTPException(400, "لا توجد كميات للصرف")
    body = DispatchRequest(from_warehouse_id=source, to_warehouse_id=destination, items=lines, notes=notes or f"صرف طلب المخزون {doc.doc_number}")
    sent = await _send(db, body, lines, user, arrived=arrived, carrier=carrier, request_number=doc.doc_number)
    dispatch_doc = (await db.execute(select(ArchivedDocument).where(ArchivedDocument.id == uuid.UUID(sent["id"])))).scalar_one()
    dispatch_doc.metadata_ = {**(dispatch_doc.metadata_ or {}), "request_id": str(doc.id), "request_number": doc.doc_number}
    meta.update(status="fulfilled", fulfilled_by=user.full_name, fulfilled_at=datetime.now(UTC).isoformat(),
                dispatch_id=sent["id"], dispatch_number=sent["doc_number"],
                fulfilled_items=[{"product_id": str(i.product_id), "qty": float(i.qty)} for i in lines])
    doc.metadata_ = meta
    await audit_log(db, "stock_request", "fulfil", user.id, user.full_name, doc.ref_id,
                    {"doc_number": doc.doc_number, "dispatch": sent["doc_number"], "items_count": len(lines)},
                    f"صرف طلب المخزون {doc.doc_number} بإذن الصرف {sent['doc_number']}", branch_id=destination)
    return {**doc_out(doc), "dispatch": sent}


def doc_out(d: ArchivedDocument) -> dict:
    meta = d.metadata_ or {}
    return {"id": str(d.id), "doc_number": d.doc_number, "doc_type": d.doc_type,
            "amount": float(d.amount or 0), "status": meta.get("status"), "metadata": meta,
            "created_by": str(d.created_by) if d.created_by else None,
            "created_at": d.created_at.isoformat() if d.created_at else None}


async def list_documents(db: AsyncSession, doc_type: DocType | None, page: int, page_size: int,
                         status: str | None = None, *, branches: Branches) -> dict:
    """The operation documents with an end in one of these branches, newest first: {items, total, page,
    pages}; `status` filters on the document's state (a stock request's pending, approved, fulfilled, cancelled)."""
    cond = [ArchivedDocument.doc_type == doc_type] if doc_type else [ArchivedDocument.doc_type.in_(DOC_TYPES)]
    if status:
        cond.append(ArchivedDocument.metadata_["status"].astext == status)
    params: dict = {}
    if theirs := branches.sql_any(branches_sql("archived_documents"), params):
        cond.append(text(f"true{theirs}").bindparams(**params))
    total = (await db.execute(select(func.count()).select_from(ArchivedDocument).where(*cond))).scalar_one()
    docs = (await db.execute(select(ArchivedDocument).where(*cond)
                             .order_by(ArchivedDocument.created_at.desc(), ArchivedDocument.id.desc())
                             .limit(page_size).offset((page - 1) * page_size))).scalars().all()
    return {"items": [doc_out(d) for d in docs], "total": total, "page": page,
            "pages": max(1, -(-total // page_size))}
