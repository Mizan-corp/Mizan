"""Excel exports. Columns have Arabic titles (written even when there is no row), money and
quantities are number cells, dates are date cells, statuses and payment methods are Arabic words;
at most EXPORT_LIMIT rows. Sales, stock, expenses and purchases follow the user's branches
(scope.py); stock costs only with `reports:finance`."""
import io
import uuid
from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.reporting.scope import FINANCE, TZ, TZ_NAME, branch_scope, day_range, require_workspace
from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.auth.models.user import User
from app.platform.permissions.access import can
from app.platform.tenancy.context import bound_tenant_id

router = APIRouter(prefix="/export", tags=["export"])

EXPORT_LIMIT = 50000
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

TITLES = {
    "name": "الاسم", "company": "الشركة", "unit": "الوحدة", "retail_price": "سعر البيع", "wholesale_price": "سعر الجملة",
    "cost_price": "سعر التكلفة", "category": "التصنيف", "subcategory": "التصنيف الفرعي", "stock_status": "الجرد",
    "invoice_number": "رقم الفاتورة", "date": "التاريخ", "customer": "العميل", "total": "الإجمالي",
    "discount_amount": "خصم الفاتورة", "net_total": "الصافي", "paid_amount": "المدفوع", "is_credit": "آجل",
    "payment_method": "طريقة الدفع", "cashier": "الكاشير", "status": "الحالة", "warehouse": "الفرع", "qty": "الكمية",
    "on_the_way": "في الطريق لفرع تاني", "stock_value": "قيمة المخزون بالتكلفة", "phone": "الهاتف", "balance": "الرصيد", "credit_limit": "حد الائتمان",
    "description": "البيان", "amount": "المبلغ", "vendor": "المورد", "is_recurring": "متكرر", "po_number": "رقم أمر الشراء",
    "supplier": "المورد", "total_cost": "إجمالي التكلفة", "tax_amount": "ضريبة القيمة المضافة",
    "delivery_fee": "التوصيل", "source": "المصدر", "order_number": "رقم طلب الموقع",
}
STATUSES = {"confirmed": "مؤكدة", "returned": "مرتجع", "draft": "مسودة", "approved": "معتمد", "rejected": "مرفوض",
            "cancelled": "ملغى", "received": "مستلم", "partial": "مستلم جزئيًا", "pending": "قيد الانتظار",
            "tracked": "اتجرد", "untracked": "لسه ما اتجردش", "never_count": "ما بيتعدّش", "service": "خدمة"}
METHODS = {"cash": "نقدي", "card": "بطاقة", "bank": "تحويل بنكي", "cheque": "شيك", "wallet": "محفظة", "credit": "آجل",
           "safe": "نقدي من خزنة", "payroll": "رواتب", "split": "مقسم", "cod": "عند الاستلام"}
SOURCES = {"till": "المحل", "website": "الموقع", "phone": "التليفون"}
MONEY_FORMAT = "#,##0.00"
QTY_FORMAT = "#,##0.###"


def _cell(ws, row: int, col: int, val, key: str) -> None:
    if isinstance(val, bool):
        ws.cell(row=row, column=col, value="نعم" if val else "لا")
    elif isinstance(val, (Decimal, float, int)):
        c = ws.cell(row=row, column=col, value=float(val) if isinstance(val, Decimal) else val)
        if key in ("qty", "on_the_way"):
            c.number_format = QTY_FORMAT
        elif not isinstance(val, int):
            c.number_format = MONEY_FORMAT
    elif isinstance(val, datetime):
        c = ws.cell(row=row, column=col, value=val.astimezone(TZ).replace(tzinfo=None) if val.tzinfo else val)
        c.number_format = "yyyy-mm-dd hh:mm"
    elif isinstance(val, date):
        ws.cell(row=row, column=col, value=val).number_format = "yyyy-mm-dd"
    elif val is None:
        ws.cell(row=row, column=col, value="")
    else:
        val = getattr(val, "value", val)
        text_val = str(val)
        if key in ("status", "stock_status"):
            text_val = STATUSES.get(text_val, text_val)
        elif key == "payment_method":
            text_val = METHODS.get(text_val, text_val)
        elif key == "source":
            text_val = SOURCES.get(text_val, text_val)
        ws.cell(row=row, column=col, value=text_val)


async def _to_excel(rows: list[dict], sheet_name: str = "Sheet1", keys: list[str] | None = None) -> bytes:
    """One sheet, right to left: a header row of Arabic titles (`keys`, else the first row's), then
    the rows. An export with no row still has its header."""
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_name
    ws.sheet_view.rightToLeft = True
    keys = keys if keys is not None else (list(rows[0].keys()) if rows else [])
    for ci, k in enumerate(keys, 1):
        cell = ws.cell(row=1, column=ci, value=TITLES.get(k, k))
        cell.fill = PatternFill(start_color="1e3a5f", end_color="1e3a5f", fill_type="solid")
        cell.font = Font(bold=True, color="ffffff", size=11)
        cell.alignment = Alignment(horizontal="center")
        ws.column_dimensions[openpyxl.utils.get_column_letter(ci)].width = 20
    ws.freeze_panes = "A2"
    for ri, row in enumerate(rows, 2):
        for ci, k in enumerate(keys, 1):
            _cell(ws, ri, ci, row.get(k), k)
    wb.save(buf := io.BytesIO())
    return buf.getvalue()


def _download(data: bytes, filename: str) -> StreamingResponse:
    return StreamingResponse(io.BytesIO(data), media_type=XLSX, headers={"Content-Disposition": f"attachment; filename={filename}"})


async def _sheet(db: AsyncSession, sql: str, params: dict, sheet_name: str, record: str | None = None,
                 user: User | None = None) -> bytes:
    """The query's rows as a sheet; with `record`, plus one column per custom field of the record."""
    result = await db.execute(text(sql), params)
    keys = list(result.keys())
    rows = [dict(r) for r in result.mappings().fetchall()]
    if record:
        rows, keys = await _with_fields(db, record, rows, keys, user)
    return await _to_excel(rows, sheet_name, keys)


async def _with_fields(db: AsyncSession, record: str, rows: list[dict], keys: list[str],
                       user: User | None = None) -> tuple[list[dict], list[str]]:
    """The rows with one column per custom field of the record (titled by its label), taken from
    the row's `extra` (ADR-006 phase 5: custom fields are usable in reports), and the columns.
    Sensitive fields read «••••» for a user without `privacy` (ERP-GAPS G4, R19)."""
    from app.framework.fields import fields_for, masker
    from app.framework.hooks import workspace_activity

    activity_id = await workspace_activity(db)
    fields = await fields_for(db, record, activity_id)
    mask = await masker(db, record, user, activity_id)
    keys = [k for k in keys if k != "extra"]
    titles, kinds = [], {f["key"]: f["type"] for f in fields}
    for f in fields:
        title = f.get("label") or f["key"]
        titles.append((f["key"], title if title not in keys and title not in [t for _, t in titles] else f"{title} ({f['key']})"))
    out = []
    for row in rows:
        extra = mask(row.pop("extra", None) or {}) or {}
        for key, title in titles:
            row[title] = _field_cell(extra.get(key), kinds[key])
        out.append(row)
    return out, keys + [t for _, t in titles]


def _field_cell(value, kind: str):
    """A custom field's value as a cell: yes/no, lists joined, numbers and money as numbers."""
    if isinstance(value, bool):
        return "نعم" if value else "لا"
    if isinstance(value, list):
        return "، ".join(str(v) for v in value)
    if isinstance(value, dict):
        import json

        return json.dumps(value, ensure_ascii=False)
    if kind in ("number", "money") and isinstance(value, str):
        try:
            d = Decimal(value)
        except ArithmeticError:
            return value
        return int(d) if kind == "number" and d == d.to_integral_value() else d
    return value


def _dates(column: str, from_date: date | None, to_date: date | None, params: dict, local: bool = True) -> str:
    """A date filter on a timestamp column (whole days in the workspace's time zone) or a date column."""
    if not (from_date or to_date):
        return ""
    if local:
        start, end = day_range(from_date or date(2000, 1, 1), to_date or datetime.now(TZ).date())
        params.update(fd=start, td=end)
        return f" AND {column} >= :fd AND {column} < :td"
    sql = ""
    if from_date:
        sql += f" AND {column} >= :fd"
        params["fd"] = from_date
    if to_date:
        sql += f" AND {column} <= :td"
        params["td"] = to_date
    if from_date and to_date:
        day_range(from_date, to_date)
    return sql


@router.get("/products")
async def export_products(db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("inventory"))):
    """The product list; the cost price only with `reports:finance` (as the stock export)."""
    require_workspace()
    cost = ", NULLIF(p.cost_price, 0) AS cost_price" if can(user, FINANCE) else ""
    data = await _sheet(db, f"""
        SELECT p.name, p.company, p.unit, p.retail_price, p.wholesale_price{cost},
               c.name as category, s.name as subcategory,
               CASE WHEN p.kind = 'service' THEN 'service' WHEN p.never_count THEN 'never_count' ELSE p.stock_status END AS stock_status, p.extra
        FROM products p
        LEFT JOIN subcategories s ON s.id = p.subcategory_id
        LEFT JOIN categories c ON c.id = COALESCE(p.category_id, s.category_id)
        WHERE p.tenant_id = :tid
        ORDER BY p.name LIMIT :lim
    """, {"tid": bound_tenant_id(), "lim": EXPORT_LIMIT}, "المنتجات", "product", user)
    return _download(data, "products.xlsx")


@router.get("/sales")
async def export_sales(from_date: date | None = None, to_date: date | None = None, warehouse_id: uuid.UUID | None = None,
                       db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("reports"))):
    scope = await branch_scope(db, user, warehouse_id)
    params: dict = {"tid": bound_tenant_id(), "lim": EXPORT_LIMIT}
    where = ("(s.status = 'confirmed' OR (s.status = 'returned' AND s.return_of IS NOT NULL))"
             + scope.sql("s.warehouse_id", params) + _dates("s.created_at", from_date, to_date, params))
    data = await _sheet(db, f"""
        SELECT s.invoice_number, (s.created_at AT TIME ZONE '{TZ_NAME}')::date AS date, COALESCE(c.name, o.customer_name) as customer,
               s.total, s.discount_amount, s.net_total, COALESCE(s.tax_amount, 0) AS tax_amount, s.delivery_fee,
               s.source, o.order_number, s.paid_amount, s.is_credit,
               s.payment_method, u.full_name as cashier, CAST(s.status AS text) AS status, w.name as warehouse, s.extra
        FROM sales s
        LEFT JOIN customers c ON c.id = s.customer_id
        LEFT JOIN users u ON u.id = s.cashier_id
        LEFT JOIN warehouses w ON w.id = s.warehouse_id
        LEFT JOIN storefront_orders o ON o.id = s.order_id
        WHERE s.tenant_id = :tid AND {where}
        ORDER BY s.created_at DESC LIMIT :lim
    """, params, "المبيعات", "sale", user)
    return _download(data, "sales.xlsx")


@router.get("/stock")
async def export_stock(warehouse_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db),
                       user: User = Depends(require_perm("inventory"))):
    """Each product in each branch that has counted it, its quantity from the maintained balances
    (`stock_balances`, not a sum over every movement, REP-14). While goods are on the way to another branch, also
    how many of them the branch sent: they are in no branch's quantity."""
    scope = await branch_scope(db, user, warehouse_id)
    params: dict = {"tid": bound_tenant_id(), "lim": EXPORT_LIMIT}
    # Empty where no cost is known: a 0 would read as one.
    cost = (", COALESCE(NULLIF(p.avg_cost, 0), NULLIF(p.cost_price, 0)) AS cost_price, "
            "COALESCE(b.qty, 0) * COALESCE(NULLIF(p.avg_cost, 0), NULLIF(p.cost_price, 0)) AS stock_value") if can(user, FINANCE) else ""
    way = """, (SELECT COALESCE(SUM(l.sent - l.arrived - l.back - l.lost), 0) FROM stock_transfer_lines l JOIN stock_transfers t
                ON t.id = l.transfer_id WHERE l.product_id = p.id AND t.from_warehouse_id = w.id) AS on_the_way"""
    moving = await db.scalar(text("SELECT 1 FROM stock_transfer_lines WHERE tenant_id = :tid AND sent > arrived + back + lost LIMIT 1"),
                             {"tid": params["tid"]})
    data = await _sheet(db, f"""
        SELECT p.name, p.company, w.name AS warehouse, COALESCE(b.qty, 0) AS qty{way if moving else ""},
               p.unit, p.retail_price{cost}, p.extra
        FROM products p CROSS JOIN warehouses w
        JOIN warehouse_product_status st ON st.product_id = p.id AND st.warehouse_id = w.id AND st.status = 'tracked'
        LEFT JOIN stock_balances b ON b.product_id = p.id AND b.warehouse_id = w.id
        WHERE p.tenant_id = :tid AND w.tenant_id = :tid{scope.sql('w.id', params)}
        ORDER BY p.name, w.name LIMIT :lim
    """, params, "المخزون", "product", user)
    return _download(data, "stock.xlsx")


@router.get("/customers")
async def export_customers(db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("customers"))):
    require_workspace()
    data = await _sheet(db, """
        SELECT c.name, c.phone, c.balance, c.credit_limit, c.extra FROM customers c
        WHERE c.tenant_id = :tid ORDER BY c.name LIMIT :lim
    """, {"tid": bound_tenant_id(), "lim": EXPORT_LIMIT}, "العملاء", "customer", user)
    return _download(data, "customers.xlsx")


@router.get("/suppliers")
async def export_suppliers(db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("purchases"))):
    require_workspace()
    data = await _sheet(db, """
        SELECT s.name, s.phone, s.balance, s.extra FROM suppliers s
        WHERE s.tenant_id = :tid ORDER BY s.name LIMIT :lim
    """, {"tid": bound_tenant_id(), "lim": EXPORT_LIMIT}, "الموردون", "supplier", user)
    return _download(data, "suppliers.xlsx")


@router.get("/expenses")
async def export_expenses(from_date: date | None = None, to_date: date | None = None, warehouse_id: uuid.UUID | None = None,
                          db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("finance"))):
    scope = await branch_scope(db, user, warehouse_id)
    params: dict = {"tid": bound_tenant_id(), "lim": EXPORT_LIMIT}
    where = "true" + scope.sql("e.warehouse_id", params) + _dates("e.date", from_date, to_date, params, local=False)
    data = await _sheet(db, f"""
        SELECT e.date, e.description, e.amount, ev.name as vendor, e.status, e.payment_method, e.is_recurring
        FROM expenses e LEFT JOIN expense_vendors ev ON ev.id = e.vendor_id
        WHERE e.tenant_id = :tid AND {where}
        ORDER BY e.date DESC LIMIT :lim
    """, params, "المصروفات")
    return _download(data, "expenses.xlsx")


@router.get("/purchases")
async def export_purchases(from_date: date | None = None, to_date: date | None = None, warehouse_id: uuid.UUID | None = None,
                           db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("purchases"))):
    scope = await branch_scope(db, user, warehouse_id)
    params: dict = {"tid": bound_tenant_id(), "lim": EXPORT_LIMIT}
    where = "true" + scope.sql("p.warehouse_id", params) + _dates("p.created_at", from_date, to_date, params)
    data = await _sheet(db, f"""
        SELECT p.po_number, (p.created_at AT TIME ZONE '{TZ_NAME}')::date AS date, s.name as supplier,
               COALESCE((SELECT SUM(qty_ordered * unit_cost) FROM purchase_order_items WHERE po_id = p.id), 0) as total_cost,
               CAST(p.status AS text) AS status, w.name as warehouse
        FROM purchase_orders p
        LEFT JOIN suppliers s ON s.id = p.supplier_id
        LEFT JOIN warehouses w ON w.id = p.warehouse_id
        WHERE p.tenant_id = :tid AND {where}
        ORDER BY p.created_at DESC LIMIT :lim
    """, params, "المشتريات")
    return _download(data, "purchases.xlsx")
