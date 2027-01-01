import uuid
from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from sqlalchemy import and_, column, func, or_, select, table, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.exceptions import NotFoundError
from app.db.base import get_db
from app.dependencies import decides_after_end, require_is_manager, require_open_period, require_perm, verify_warehouse_access
from app.activities.general.modules.finance.services.accounts import Place
from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.inventory.services.products import sees_costs
from app.activities.general.modules.sales.models.sale import Sale, SaleItem, SaleSource, SaleStatus
from app.framework import idempotency
from app.platform.auth.models.user import User
from app.platform.permissions.branches import must_change, must_read, readable
from app.activities.general.modules.sales.schemas import (
    ConfirmQuotationRequest,
    PaidBy,
    PartialReturnRequest,
    PlacesToPayFrom,
    ReturnRequest,
    SaleCreate,
    SaleItemUpdate,
    SaleMade,
    SaleOut,
    SalesPage,
    SalesSummary,
    UpdateSale,
)
from app.activities.general.modules.sales.services import held, numbers, record
from app.activities.general.modules.sales.services import sales as sale_service
from app.activities.general.modules.sales.services.checks import PriceChanged
from app.platform.tenancy.context import bound_tenant_id

router = APIRouter(prefix="/sales", tags=["sales"])

# Reading sales: the sales screen or the POS (SAL-6).
_read = require_perm("sales", "pos")
SALE_NOT_FOUND = "الفاتورة غير موجودة"


async def _sale_in_reach(db: AsyncSession, sale_id: uuid.UUID, user: User, reach=must_change) -> Sale:
    """The sale, in this workspace and in a branch the user works in (`reach` must_read: one they read)."""
    sale = (await db.execute(select(Sale).where(Sale.id == sale_id))).scalar_one_or_none()
    if not sale:
        raise NotFoundError(SALE_NOT_FOUND)
    await reach(db, user, sale.warehouse_id, missing=SALE_NOT_FOUND, what="الفاتورة دي")
    return sale


async def _writable(db: AsyncSession, user: User, sale: SaleCreate | None = None) -> None:
    """Refuses a sale in a workspace that is suspended or whose trial or subscription ended, unless a till saved
    it before the end; and in one whose till is off, unless a till saved it before that. The plan's monthly invoices
    never refuse one: after it, _tell_invoice_limit."""
    if user.tenant_id:
        from app.activities.general.modules.pos.offline import saved_at, till_takes
        from app.platform.billing.services.plan_gating import check_tenant_active_and_writable
        made_at = saved_at(sale) if sale else None
        await check_tenant_active_and_writable(db, user.tenant_id, made_at=made_at)
        await till_takes(db, made_at)


async def _tell_invoice_limit(db: AsyncSession, user: User) -> None:
    """Once a sale is recorded: those who run the workspace hear when its month nears the plan's
    invoices. Never the seller, and never an error for the sale."""
    from app.platform.billing.services.invoice_notice import after_sale
    await after_sale(db, user.tenant_id)


async def _made(db: AsyncSession, done: record.Recorded, user: User) -> SaleMade:
    """The answer to a till, the first time and each time after: what the goods cost only for who may see costs (INV-8)."""
    accounts = [] if done.new else [i for p in done.payments for i in (p.wallet_id, p.safe_id) if i]
    names = dict((await db.execute(text(
        "SELECT id, name FROM payment_wallets WHERE tenant_id = :t AND id = ANY(:ids) UNION ALL SELECT id, name FROM safes WHERE tenant_id = :t AND id = ANY(:ids)"),
        {"t": bound_tenant_id(), "ids": accounts})).all()) if accounts else {}
    made = SaleMade.model_validate(done.sale).model_copy(update={
        "already_recorded": not done.new, "payments": [PaidBy(method=p.method, amount=p.amount, wallet_id=p.wallet_id, safe_id=p.safe_id,
                                                              name=names.get(p.wallet_id or p.safe_id)) for p in done.payments]})
    if not sees_costs(user):
        for item in made.items:
            item.unit_cost = None
    return made


@router.post("", response_model=SaleMade)
@decides_after_end
async def create_sale(data: SaleCreate, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("sales", "pos"))):
    # Sent again, it is answered as the first time before anything else is asked. Refused for what changed since (the plan
    # ended, the month was closed), it would stay on the till as never recorded, and be written again by hand.
    try:
        first = await sale_service.sent_before(db, data, current_user)
    except sale_service.RecordedOtherwise as e:
        e.more["recorded"] = jsonable_encoder(await _made(db, e.first, current_user))
        raise
    if first is not None:
        return await _made(db, first, current_user)
    await require_open_period(db, current_user)
    await _writable(db, current_user, data)
    await verify_warehouse_access(db, current_user, data.warehouse_id)
    cashier_id = current_user.id
    if data.sold_by and data.sold_by != current_user.id:
        from app.activities.general.modules.pos.stopped_till import stand_in
        cashier_id = (await stand_in(db, current_user, data.sold_by)).id
    try:
        done = await sale_service.till_sale(db, data, cashier_id, actor=current_user)
    except PriceChanged as e:
        return JSONResponse(status_code=e.status_code, content={"detail": e.detail, "detail_en": e.en})
    await record.after_sale(db, done.sale)
    return await _made(db, done, current_user)


@router.post("/draft", response_model=SaleOut)
async def create_draft(data: SaleCreate, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("sales", "pos"))):
    """Save a draft sale — no stock deduction."""
    await verify_warehouse_access(db, current_user, data.warehouse_id)
    return await sale_service.create_draft_sale(db, data, current_user.id, actor=current_user)


@router.get("/drafts", response_model=list[SaleOut])
async def list_drafts(limit: int = Query(100, ge=1, le=200), offset: int = Query(0, ge=0),
                      db: AsyncSession = Depends(get_db), current_user: User = Depends(_read)):
    """Draft sales, newest first, in the user's branches."""
    q = select(Sale).options(selectinload(Sale.items)).where(Sale.status == SaleStatus.draft)
    q = (await readable(db, current_user)).limit(q, Sale.warehouse_id)
    result = await db.execute(q.order_by(Sale.created_at.desc()).limit(limit).offset(offset))
    from app.framework.fields import masker

    mask = await masker(db, "sale", current_user)
    drafts = [SaleOut.model_validate(s).model_dump() for s in result.scalars().all()]
    return [{**d, "extra": mask(d.get("extra"))} for d in drafts]


@router.put("/{sale_id}/confirm", response_model=SaleOut)
async def confirm_draft(sale_id: uuid.UUID, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("sales", "pos")), _=Depends(require_open_period)):
    """Confirm a draft sale — deduct stock, assign invoice number."""
    await _sale_in_reach(db, sale_id, current_user)
    await _writable(db, current_user)
    sale = await sale_service.confirm_draft_sale(db, sale_id, current_user.id, actor=current_user)
    await _tell_invoice_limit(db, current_user)
    return sale


def _may_change(user: User, sale: Sale) -> None:
    """Editing or deleting a document nothing was taken or paid for: a quotation with
    `quotations` or `sales`, a draft with `sales` or `pos` (those who make them)."""
    from app.platform.permissions.access import can

    if sale.status == SaleStatus.quotation and not can(user, "quotations", "sales"):
        raise HTTPException(403, "ليس لديك صلاحية تعديل عروض الأسعار")
    if sale.status == SaleStatus.draft and not can(user, "sales", "pos"):
        raise HTTPException(403, "ليس لديك صلاحية تعديل المسودات")


@router.delete("/{sale_id}", status_code=204)
async def delete_sale(sale_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                      current_user: User = Depends(require_perm("sales", "pos", "quotations"))):
    """Delete a draft or quotation."""
    _may_change(current_user, await _sale_in_reach(db, sale_id, current_user))
    await sale_service.delete_draft_or_quotation(db, sale_id, current_user.id, actor=current_user)


# What the sales screen's tabs show: invoices (sales, returns, cancelled ones) or the documents
# nothing was taken or paid for yet (quotations and drafts).
_KINDS = {"invoices": ("confirmed", "returned", "cancelled"), "quotations": ("quotation", "draft")}


# A website order's own number and the name its buyer gave. The table becomes this module's (ADR-022 D4).
_ORDERS = table("storefront_orders", column("id"), column("order_number"), column("customer_name"))


async def sale_filters(db: AsyncSession, user: User, *, from_date=None, to_date=None, cashier_id=None, warehouse_id=None,
                   status=None, kind=None, source=None, product_search=None, search=None) -> list:
    """The WHERE clauses of a sales list or summary (Sale joined to Customer). Days are the
    workspace's (Africa/Cairo), the last one whole; branches are the user's (SAL-6)."""
    from app.activities.general.modules.contacts.models.party import Customer
    from app.platform.tenancy.clock import day_bounds

    where = []
    if search and search.strip():
        term = f"%{search.strip()}%"
        found = [Sale.invoice_number.ilike(term), Customer.name.ilike(term), Sale.buyer_name.ilike(term), Sale.order_id.in_(
            select(_ORDERS.c.id).where(or_(_ORDERS.c.order_number.ilike(term), _ORDERS.c.customer_name.ilike(term))))]
        if first := numbers.temporary(search):
            found.append(Sale.local_id.between(*first))
        where.append(or_(*found))
    branches = (await readable(db, user, warehouse_id)).warehouses
    if branches is not None:
        where.append(Sale.warehouse_id.in_(branches))
    start, end = day_bounds(from_date, to_date)
    if start is not None:
        where.append(Sale.created_at >= start)
    if end is not None:
        where.append(Sale.created_at < end)
    if cashier_id:
        where.append(Sale.cashier_id == cashier_id)
    if status:
        where.append(Sale.status == status)
    if kind:
        where.append(Sale.status.in_(_KINDS[kind]))
    if source:
        where.append(Sale.source == source)
    if product_search and product_search.strip():
        term = f"%{product_search.strip()}%"
        where.append(Sale.id.in_(select(SaleItem.sale_id).join(Product, Product.id == SaleItem.product_id)
                                 .where(Product.name.ilike(term))))
    return where


async def _rows_out(db: AsyncSession, rows, user=None) -> list[dict]:
    """The listed sales with their customer, creator and product names (one query each), sensitive
    fields masked for a user without `privacy`."""
    from app.framework.fields import masker

    mask = await masker(db, "sale", user)
    user_ids = list({sale.created_by for sale, *_ in rows if sale.created_by})
    user_names: dict = {}
    if user_ids:
        urows = await db.execute(text("SELECT id, full_name FROM users WHERE id = ANY(:ids)"), {"ids": user_ids})
        user_names = {r.id: r.full_name for r in urows.fetchall()}
    all_pids = list({i.product_id for s, *_ in rows for i in (s.items or [])})
    pnames: dict = {}
    if all_pids:
        prod_rows = await db.execute(text("SELECT id, name FROM products WHERE id = ANY(:ids)"), {"ids": all_pids})
        pnames = {r.id: r.name for r in prod_rows.fetchall()}
    before = await held.paid_before(db, [sale.id for sale, *_ in rows])
    result = []
    for sale, cname, order_number in rows:
        d = SaleOut.model_validate(sale).model_dump()
        d["order_number"] = order_number
        d["paid_before"] = before.get(sale.id, 0)
        d["paid_in_shares"] = sale.id in before and sale.from_module in held.OVER_ONCE_BILLED
        d["extra"] = mask(d.get("extra"))
        d["customer_name"] = cname
        d["created_by_name"] = user_names.get(sale.created_by, "")
        for item in d.get("items") or []:
            item["product_name"] = pnames.get(item["product_id"], "")
        result.append(d)
    return result


def _listing(where: list):
    from app.activities.general.modules.contacts.models.party import Customer

    return (select(Sale, func.coalesce(Customer.name, _ORDERS.c.customer_name, Sale.buyer_name).label("customer_name"), _ORDERS.c.order_number)
            .outerjoin(Customer, Sale.customer_id == Customer.id).outerjoin(_ORDERS, _ORDERS.c.id == Sale.order_id)
            .where(*where))


@router.get("", response_model=list[SaleOut])
async def list_sales(
    from_date: date | None = None,
    to_date: date | None = None,
    cashier_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
    status: SaleStatus | None = None,
    kind: Literal["invoices", "quotations"] | None = None,
    source: SaleSource | None = None,
    product_search: str | None = Query(None, max_length=200),
    search: str | None = Query(None, max_length=200),
    page: int | None = Query(None, ge=1),
    page_size: int | None = Query(None, ge=1, le=200),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(_read),
):
    """Sales, newest first, as a plain list (the POS widgets, the SDK). The sales screen uses
    /sales/page, which also gives the total."""
    if page_size is not None:
        limit = page_size
    if page is not None:
        offset = (page - 1) * limit
    where = await sale_filters(db, current_user, from_date=from_date, to_date=to_date, cashier_id=cashier_id,
                           warehouse_id=warehouse_id, status=status, kind=kind, source=source, product_search=product_search,
                           search=search)
    q = (_listing(where).options(selectinload(Sale.items))
         .order_by(Sale.created_at.desc(), Sale.id.desc()).limit(limit).offset(offset))
    return await _rows_out(db, (await db.execute(q)).all(), current_user)


@router.get("/page", response_model=SalesPage)
async def page_sales(
    from_date: date | None = None,
    to_date: date | None = None,
    cashier_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
    status: SaleStatus | None = None,
    kind: Literal["invoices", "quotations"] | None = None,
    source: SaleSource | None = None,
    product_search: str | None = Query(None, max_length=200),
    search: str | None = Query(None, max_length=200),
    page: int = Query(1, ge=1, le=100000),
    page_size: int = Query(25, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(_read),
):
    """One page of the sales screen with the number of documents the filter matches: every
    filter (the tab, dates, search) is applied on the server before paging (SAL-11)."""
    where = await sale_filters(db, current_user, from_date=from_date, to_date=to_date, cashier_id=cashier_id,
                           warehouse_id=warehouse_id, status=status, kind=kind, source=source, product_search=product_search,
                           search=search)
    from app.activities.general.modules.contacts.models.party import Customer

    total = (await db.execute(select(func.count()).select_from(Sale)
                              .outerjoin(Customer, Sale.customer_id == Customer.id).where(*where))).scalar_one()
    q = (_listing(where).options(selectinload(Sale.items))
         .order_by(Sale.created_at.desc(), Sale.id.desc()).limit(page_size).offset((page - 1) * page_size))
    return {"items": await _rows_out(db, (await db.execute(q)).all(), current_user), "total": total, "page": page,
            "page_size": page_size}


@router.get("/summary", response_model=SalesSummary)
async def sales_summary(
    from_date: date | None = None,
    to_date: date | None = None,
    cashier_id: uuid.UUID | None = None,
    warehouse_id: uuid.UUID | None = None,
    source: SaleSource | None = None,
    search: str | None = Query(None, max_length=200),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(_read),
):
    """The figures of the sales screen's cards, counted as the reports count them (ADR-014 D4,
    D6): a document's value is its net_total less its VAT; sales are the confirmed invoices,
    returns the return documents made in the period, taken off. `outstanding` is what is still
    owed on the credit invoices listed (after their returns and payments)."""
    from app.activities.general.modules.contacts.models.party import Customer

    where = await sale_filters(db, current_user, from_date=from_date, to_date=to_date, cashier_id=cashier_id,
                           warehouse_id=warehouse_id, source=source, search=search)
    value = func.coalesce(Sale.net_total, 0) - func.coalesce(Sale.tax_amount, 0)
    delivery = Sale.delivery_fee - Sale.delivery_tax
    confirmed = Sale.status == SaleStatus.confirmed
    is_return = and_(Sale.status == SaleStatus.returned, Sale.return_of.isnot(None))
    owed = func.greatest(func.coalesce(Sale.net_total, 0) - func.coalesce(Sale.returns_total, 0)
                         - func.coalesce(Sale.paid_amount, 0), 0)
    row = (await db.execute(
        select(
            func.count().filter(confirmed, ~Sale.nothing_paid).label("invoices"),
            func.count().filter(is_return).label("returns"),
            func.count().filter(Sale.status == SaleStatus.cancelled).label("cancelled"),
            func.count().filter(Sale.status == SaleStatus.quotation).label("quotations"),
            func.count().filter(Sale.status == SaleStatus.draft).label("drafts"),
            func.coalesce(func.sum(value).filter(confirmed), 0).label("sales"),
            func.coalesce(func.sum(value).filter(is_return), 0).label("returned"),
            (func.coalesce(func.sum(delivery).filter(confirmed), 0)
             - func.coalesce(func.sum(delivery).filter(is_return), 0)).label("delivery"),
            func.coalesce(func.sum(func.coalesce(Sale.tax_amount, 0)).filter(confirmed), 0).label("tax"),
            func.coalesce(func.sum(func.coalesce(Sale.tax_amount, 0)).filter(is_return), 0).label("tax_returned"),
            func.coalesce(func.sum(owed).filter(and_(confirmed, Sale.is_credit.is_(True))), 0).label("owed"),
        ).select_from(Sale).outerjoin(Customer, Sale.customer_id == Customer.id).where(*where)
    )).one()
    cent = Decimal("0.01")
    return {
        "net_sales": (Decimal(row.sales) - Decimal(row.returned)).quantize(cent),
        "delivery_sales": Decimal(row.delivery).quantize(cent),
        "gross_sales": Decimal(row.sales).quantize(cent),
        "returns_total": Decimal(row.returned).quantize(cent),
        "tax_total": (Decimal(row.tax) - Decimal(row.tax_returned)).quantize(cent),
        "outstanding": Decimal(row.owed).quantize(cent),
        "invoice_count": row.invoices, "returns_count": row.returns, "cancelled_count": row.cancelled,
        "quotation_count": row.quotations, "draft_count": row.drafts,
    }


@router.post("/quotations", response_model=SaleOut)
async def create_quotation(data: SaleCreate, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("quotations", "sales"))):
    """إنشاء عرض سعر — لا يُخصم من المخزون."""
    await verify_warehouse_access(db, current_user, data.warehouse_id)
    return await sale_service.create_quotation(db, data, current_user.id, actor=current_user)


@router.post("/{sale_id}/confirm-quotation", response_model=SaleOut)
async def confirm_quotation(sale_id: uuid.UUID, data: ConfirmQuotationRequest | None = None, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("quotations", "sales")), _=Depends(require_open_period)):
    """A quotation becomes a confirmed sale; its money goes into the user's own open shift's
    drawer, a safe, a wallet, or the customer's account."""
    await _sale_in_reach(db, sale_id, current_user)
    await _writable(db, current_user)
    sale = await sale_service.confirm_quotation(
        db, sale_id, current_user.id,
        destination=data.destination if data else "drawer",
        safe_id=data.safe_id if data else None,
        wallet_id=data.wallet_id if data else None,
        actor=current_user,
    )
    await _tell_invoice_limit(db, current_user)
    return sale


@router.get("/{sale_id}/print")
async def print_sale(sale_id: uuid.UUID, db: AsyncSession = Depends(get_db), current_user: User = Depends(_read)):
    """بيانات الفاتورة/عرض السعر للطباعة — تشمل بيانات المتجر والعميل والمنتجات."""
    from sqlalchemy import select as sa_select

    from app.activities.general.modules.contacts.models.party import Customer
    from app.activities.general.modules.inventory.models.product import Product
    from app.platform.settings.models import StoreSetting

    await _sale_in_reach(db, sale_id, current_user)
    result = await db.execute(sa_select(Sale).options(selectinload(Sale.items)).where(Sale.id == sale_id))
    sale = result.scalar_one()

    # Enrich items with product names — single bulk query (avoids N+1)
    product_ids = list({item.product_id for item in sale.items})
    products_map: dict = {}
    if product_ids:
        prod_rows = await db.execute(sa_select(Product).where(Product.id.in_(product_ids)))
        products_map = {p.id: p for p in prod_rows.scalars().all()}

    items_out = []
    for item in sale.items:
        prod = products_map.get(item.product_id)
        items_out.append({
            "product_name": prod.name if prod else str(item.product_id),
            "unit": prod.unit if prod else "",
            "qty": float(item.qty),
            "unit_price": float(item.unit_price),
            "discount": float(item.discount),
            "total": float(item.qty) * float(item.unit_price) - float(item.discount),
            "tax_code": item.tax_code, "tax_rate": float(item.tax_rate or 0), "tax_amount": float(item.tax_amount or 0),
        })

    customer = (await db.execute(text("SELECT customer_name AS name, customer_phone AS phone FROM storefront_orders WHERE id = :id"),
                                 {"id": sale.order_id})).first() if sale.order_id else None
    if sale.customer_id:
        customer = (await db.execute(sa_select(Customer).where(Customer.id == sale.customer_id))).scalar_one_or_none()

    settings_rows = (await db.execute(sa_select(StoreSetting))).scalars().all()
    settings = {r.key: r.value for r in settings_rows}

    subtotal = sum(i["total"] for i in items_out)
    # The stored totals (ADR-014 D6): VAT is never worked out again here.
    total = float(sale.net_total or 0)
    has_vat = any(i.tax_code is not None for i in sale.items)

    return {
        "store": {"name": settings.get("store_name", ""), "address": settings.get("store_address", ""), "phone": settings.get("store_phone", ""), "logo_url": settings.get("logo_url", "")},
        "document_type": "عرض سعر" if sale.status == "quotation" else "فاتورة مبيعات",
        "invoice_number": sale.invoice_number,
        "date": sale.created_at.isoformat(),
        "sale_mode": sale.sale_mode,
        "status": sale.status,
        "customer": {"name": customer.name if customer else "عميل عادي", "phone": customer.phone if customer else ""},
        "items": items_out,
        "subtotal": subtotal,
        "discount": float(sale.discount_amount),
        "rounding": float(sale.rounding_amount or 0),
        "delivery_fee": float(sale.delivery_fee or 0),
        "total": total,
        "vat": has_vat,
        "tax_amount": float(sale.tax_amount or 0),
        "total_before_vat": round(total - float(sale.tax_amount or 0), 2),
        "tax_number": settings.get("tax_number", "") if has_vat else "",
        "notes": sale.notes or "",
        "created_by_name": (await db.execute(text("SELECT full_name FROM users WHERE id=:id"), {"id": sale.created_by})).scalar() if sale.created_by else "",
    }
@router.get("/{sale_id}")
async def get_sale(sale_id: uuid.UUID, db: AsyncSession = Depends(get_db), current_user: User = Depends(_read)):
    from sqlalchemy import text as sqlt

    if current_user is not None:  # (tests call the function directly)
        await _sale_in_reach(db, sale_id, current_user, must_read)

    from app.activities.general.modules.contacts.models.customer_payment import CustomerPayment
    row = await db.execute(sqlt("""
        SELECT s.*, COALESCE(c.name, o.customer_name, s.buyer_name) as customer_name, o.order_number,
                COALESCE(json_agg(json_build_object(
                 'id', si.id, 'product_id', si.product_id, 'product_name', p.name,
                 'qty', si.qty, 'unit_price', si.unit_price, 'unit_cost', si.unit_cost,
                 'discount', si.discount, 'tax_code', si.tax_code, 'tax_rate', si.tax_rate,
                 'tax_amount', si.tax_amount, 'net_amount', si.net_amount, 'note', si.note, 'list_price', si.list_price
                )) FILTER (WHERE si.id IS NOT NULL), '[]'::json) as items
        FROM sales s
        LEFT JOIN customers c ON c.id = s.customer_id
        LEFT JOIN storefront_orders o ON o.id = s.order_id
        LEFT JOIN sale_items si ON si.sale_id = s.id
        LEFT JOIN products p ON p.id = si.product_id
        WHERE s.id = :id
        GROUP BY s.id, c.name, o.customer_name, o.order_number
    """), {"id": sale_id})
    sale = row.fetchone()
    if not sale:
        raise NotFoundError("الفاتورة غير موجودة")
    result = dict(sale._mapping)
    from app.framework.fields import masker

    result["extra"] = (await masker(db, "sale", current_user))(result.get("extra"))
    # Get payments linked to this sale
    payments = (await db.execute(
        select(CustomerPayment).where(CustomerPayment.sale_id == sale_id).order_by(CustomerPayment.created_at.desc())
    )).scalars().all()
    result["payment_history"] = [{
        "id": str(p.id),
        "amount": float(p.amount),
        "note": p.note,
        "created_at": p.created_at.isoformat() if p.created_at else None,
    } for p in payments]
    result["paid_before"] = float((await held.paid_before(db, [sale_id])).get(sale_id, 0))
    result["paid_in_shares"] = result["paid_before"] > 0 and result["from_module"] in held.OVER_ONCE_BILLED
    # How it was paid (or, a return, given back): the way, and the wallet, safe or bank account that has it. `of_*`: what a
    # return was paid instead of, when it came out of another place than the sale's money went into. A return of shares (`held`)
    # came out of one place, whichever way each was paid.
    result["paid_by"] = [dict(r) for r in (await db.execute(sqlt("""
        SELECT p.method, w.name AS wallet_name, f.name AS safe_name, CASE WHEN NOT p.shares THEN p.of_method END AS of_method,
               CASE WHEN NOT p.shares THEN COALESCE(ow.name, o.name) END AS of_account, SUM(p.amount)::text AS amount
        FROM (SELECT *, bool_or(COALESCE(of_method = 'held', false)) OVER () AS shares FROM sale_payments WHERE tenant_id = :tid AND sale_id = :id) p LEFT JOIN payment_wallets w ON w.id = p.wallet_id LEFT JOIN safes f ON f.id = p.safe_id
        LEFT JOIN payment_wallets ow ON ow.id = p.of_wallet_id LEFT JOIN safes o ON o.id = p.of_safe_id
        WHERE p.tenant_id = :tid AND p.sale_id = :id AND p.amount > 0 GROUP BY 1, 2, 3, 4, 5 ORDER BY 1, 2, 3, 4, 5"""),
        {"tid": bound_tenant_id(), "id": sale_id})).mappings()]
    # Returns are their own documents (ADR-014 D4): the sale lists them and how much of each
    # product came back; a return names the sale it returns.
    returns = (await db.execute(sqlt(
        "SELECT id, invoice_number, net_total, created_at FROM sales "
        "WHERE tenant_id = :tid AND return_of = :id AND status = 'returned' ORDER BY created_at"
    ), {"tid": bound_tenant_id(), "id": sale_id})).fetchall()
    result["returns"] = [{"id": str(r.id), "invoice_number": r.invoice_number, "net_total": float(r.net_total or 0),
                          "created_at": r.created_at.isoformat() if r.created_at else None} for r in returns]
    returned = {str(k): float(v) for k, v in (await sale_service.returned_by_line(db, await db.get(
        Sale, sale_id, options=[selectinload(Sale.items)]))).items()}
    for item in result["items"]:
        item["returned_qty"] = returned.get(str(item["id"]), 0.0)
    if result["sent_by"]:
        names = dict((await db.execute(sqlt("SELECT id, full_name FROM users WHERE tenant_id = :tid AND id = ANY(:ids)"),
                                       {"tid": bound_tenant_id(), "ids": [result["cashier_id"], result["sent_by"]]})).fetchall())
        result["sold_by_name"], result["sent_by_name"] = names.get(result["cashier_id"]), names.get(result["sent_by"])
    result["return_of_number"] = (await db.execute(sqlt("SELECT invoice_number FROM sales WHERE id = :id"),
                                                   {"id": result["return_of"]})).scalar() if result.get("return_of") else None
    # returns_total is kept on the sale by every return.
    net_total = float(result.get("net_total", 0))
    paid = float(result.get("paid_amount", 0) or 0)
    returns_total = float(result.get("returns_total", 0) or 0)
    result["returns_total"] = returns_total
    result["remaining"] = round(max(0.0, net_total - returns_total - paid), 2)
    return result


@router.put("/{sale_id}")
async def update_sale(sale_id: uuid.UUID, data: UpdateSale, db: AsyncSession = Depends(get_db),
                      current_user: User = Depends(require_perm("sales", "pos", "quotations"))):
    """Edit a quotation or a draft; confirmed documents are cancelled or returned, never edited."""
    _may_change(current_user, await _sale_in_reach(db, sale_id, current_user))
    await sale_service.update_quotation(db, sale_id, data, current_user.id, actor=current_user)
    return {"id": str(sale_id)}


@router.put("/{sale_id}/cancel")
async def cancel_sale(sale_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                      current_user: User = Depends(require_perm("sales:cancel")), _=Depends(require_open_period)):
    """Cancel a confirmed sale (managers: `sales:cancel`, SAL-7). One of a closed month is returned instead."""
    await _sale_in_reach(db, sale_id, current_user)
    sale = await sale_service.cancel_sale(db, sale_id, current_user.id, actor=current_user)
    return {"detail": "تم إلغاء الفاتورة", "invoice_number": sale.invoice_number}


def _from(data: ReturnRequest | None) -> dict:
    """The places a return's money was asked to come out of."""
    if data is None:
        return {}
    return {"instead": {p.account: Place(p.method, p.safe_id, p.wallet_id) for p in data.instead},
            "out_of": Place(data.out_of.method, data.out_of.safe_id, data.out_of.wallet_id) if data.out_of else None}


@router.get("/{sale_id}/return-from", response_model=PlacesToPayFrom)
async def return_from(sale_id: uuid.UUID, db: AsyncSession = Depends(get_db), current_user: User = Depends(require_perm("sales:return"))):
    """Where a return's money can come out of when the account it went into can't pay it."""
    sale = await _sale_in_reach(db, sale_id, current_user)
    return await sale_service.places_to_return_from(db, sale.warehouse_id, current_user)


@router.post("/{sale_id}/return")
async def return_sale(sale_id: uuid.UUID, data: ReturnRequest | None = None, db: AsyncSession = Depends(get_db),
                      current_user: User = Depends(require_perm("sales:return")), _=Depends(require_open_period)):
    """Full return of a confirmed sale; cash comes out of the user's own open shift (SAL-7)."""
    await _sale_in_reach(db, sale_id, current_user)
    return await sale_service.return_sale(db, sale_id, current_user.id, actor=current_user, **_from(data))


@router.post("/{sale_id}/partial-return")
async def partial_return(sale_id: uuid.UUID, data: PartialReturnRequest, db: AsyncSession = Depends(get_db),
                         current_user: User = Depends(require_perm("sales:return")), _=Depends(require_open_period),
                         idempotency_key: str | None = Header(None, alias="Idempotency-Key")):
    """مرتجع جزئي — body: {items:[{line_id | product_id, qty}], shift_id?}"""
    await _sale_in_reach(db, sale_id, current_user)
    return await sale_service.partial_return_sale(db, sale_id, data.model_dump(exclude={"instead", "out_of", "client_id"}), current_user.id, actor=current_user,
                                                  **_from(data), key=idempotency.key_of(idempotency_key, data.client_id))


@router.put("/{sale_id}/items/{item_id}")
async def update_sale_item_qty(
    sale_id: uuid.UUID,
    item_id: uuid.UUID,
    data: SaleItemUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_is_manager)
):
    """Refused (409): a confirmed sale is corrected with a return, not edited (ADR-014 D4)."""
    return await sale_service.update_sale_item_qty(db, sale_id, item_id, data, current_user.id, current_user.full_name)


@router.delete("/{sale_id}/items/{item_id}")
async def delete_sale_item(
    sale_id: uuid.UUID,
    item_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(require_is_manager)
):
    """Refused (409): removing a line from a confirmed sale is a partial return (ADR-014 D4)."""
    return await sale_service.delete_sale_item(db, sale_id, item_id, current_user.id)
