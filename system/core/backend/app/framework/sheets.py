"""Excel files of a list: Arabic titles (written even when there is no row), money and quantities as
number cells, dates as date cells, statuses and payment methods as Arabic words. Text is never a formula
(core/excel.write_text).

A file holds EXPORT_LIMIT rows at most, and never leaves one out in silence (`left_out`): the request is refused
once, saying how many fit and how to get the rest, the app asks, and `cut=true` then brings what fits with the
same words above it. How to get the rest is the caller's `narrow`: a filter its own page has.

A page's download (`GET /<module>/.../export`) takes the page's search and filters and finds its rows with the
list's own filter code, so the file holds what the page shows. Costs only with `COSTS`."""
import asyncio
import io
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Awaitable, Callable, NamedTuple

from fastapi import Query
from fastapi.responses import StreamingResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.excel import write_text
from app.core.exceptions import Refusal
from app.platform.tenancy.clock import TZ

COSTS = "reports:finance"
EXPORT_LIMIT = 50000
WALK_IN = "عميل نقدي"  # a sale to no one by name, as the sales page and the printed invoice say it


class Said(NamedTuple):
    ar: str
    en: str


PERIOD = Said("قلّل المدة", "Choose a shorter period")
STATE = Said("ابحث أو صفّي بالحالة", "Search, or filter by status")
PARTY = Said("ابحث بالاسم أو رقم الهاتف", "Search by name or phone number")
Cut = Annotated[bool, Query(description="Send what fits when the file can't hold every row")]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

TITLES = {
    "name": "الاسم", "code": "الكود", "barcode": "الباركود", "is_active": "نشط", "company": "الشركة", "unit": "الوحدة", "retail_price": "سعر البيع", "wholesale_price": "سعر الجملة",
    "cost_price": "سعر التكلفة", "category": "التصنيف", "subcategory": "التصنيف الفرعي", "stock_status": "الجرد",
    "invoice_number": "رقم الفاتورة", "date": "التاريخ", "customer": "العميل", "total": "الإجمالي",
    "discount_amount": "خصم الفاتورة", "net_total": "الصافي", "paid_amount": "المدفوع", "is_credit": "آجل",
    "payment_method": "طريقة الدفع", "cashier": "الكاشير", "status": "الحالة", "warehouse": "الفرع", "qty": "الكمية",
    "on_the_way": "في الطريق لفرع تاني", "stock_value": "قيمة المخزون بالتكلفة", "phone": "الهاتف", "balance": "الرصيد", "credit_limit": "حد الائتمان",
    "account_state": "حالة الائتمان",
    "description": "البيان", "amount": "المبلغ", "vendor": "المورد", "is_recurring": "متكرر", "po_number": "رقم أمر الشراء",
    "supplier": "المورد", "total_cost": "إجمالي التكلفة", "tax_amount": "ضريبة القيمة المضافة",
    "who": "مين", "what": "عمل إيه", "was": "كان", "now": "بقى", "all_details": "التفاصيل", "reason": "السبب",
    "delivery_fee": "التوصيل", "source": "المصدر", "order_number": "رقم طلب الموقع",
}
STATUSES = {"quotation": "عرض سعر", "in_stock": "متوفر", "low_stock": "وصل لحد الطلب", "out_of_stock": "نفد الرصيد",
            "out_here": "خلص في الفرع ده", "uncounted": "لسه ما اتجردش", "confirmed": "مؤكدة", "returned": "مرتجع", "draft": "مسودة", "approved": "معتمد", "rejected": "مرفوض",
            "cancelled": "ملغى", "received": "مستلم", "partial": "مستلم جزئيًا", "pending": "قيد الانتظار",
            "tracked": "اتجرد", "untracked": "لسه ما اتجردش", "never_count": "ما بيتعدّش", "service": "خدمة",
            "over_limit": "تجاوز السقف", "owes": "عليه مستحق", "in_credit": "ليه عندك", "settled": "خالص"}
# Each way of paying has one name on every screen, paper and file: test_payment_methods.py holds them to it.
METHODS = {"cash": "كاش", "card": "كارت", "bank": "تحويل بنكي", "cheque": "شيك", "wallet": "محفظة", "credit": "آجل",
           "safe": "كاش من خزنة", "payroll": "رواتب", "split": "مقسم", "cod": "عند الاستلام", "held": "مدفوع قبل كده"}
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
        if key in ("status", "stock_status", "account_state"):
            text_val = STATUSES.get(text_val, text_val)
        elif key == "payment_method":
            text_val = METHODS.get(text_val, text_val)
        elif key == "source":
            text_val = SOURCES.get(text_val, text_val)
        write_text(ws.cell(row=row, column=col), text_val)


async def to_excel(rows: list[dict], sheet_name: str = "Sheet1", keys: list[str] | None = None, note: str | None = None) -> bytes:
    """One sheet, right to left: a header row of Arabic titles (`keys`, else the first row's), then
    the rows. An export with no row still has its header. `note` is a line above it all: what the file leaves out.

    Written in a thread: thousands of rows take seconds, and the other requests don't wait for them."""
    return await asyncio.to_thread(_written, rows, sheet_name, keys, note)


def _written(rows: list[dict], sheet_name: str, keys: list[str] | None, note: str | None = None) -> bytes:
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_name
    ws.sheet_view.rightToLeft = True
    keys = keys if keys is not None else (list(rows[0].keys()) if rows else [])
    top = 1
    if note:
        write_text(cell := ws.cell(row=1, column=1), note)
        cell.font = Font(bold=True, size=11)
        cell.alignment = Alignment(horizontal="right", readingOrder=2)
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max(len(keys), 1))
        top = 2
    for ci, k in enumerate(keys, 1):
        cell = ws.cell(row=top, column=ci)
        write_text(cell, TITLES.get(k, k))
        cell.fill = PatternFill(start_color="1e3a5f", end_color="1e3a5f", fill_type="solid")
        cell.font = Font(bold=True, color="ffffff", size=11)
        cell.alignment = Alignment(horizontal="center")
        ws.column_dimensions[openpyxl.utils.get_column_letter(ci)].width = 20
    ws.freeze_panes = f"A{top + 1}"
    for ri, row in enumerate(rows, top + 1):
        for ci, k in enumerate(keys, 1):
            _cell(ws, ri, ci, row.get(k), k)
    wb.save(buf := io.BytesIO())
    return buf.getvalue()


def download(data: bytes, filename: str) -> StreamingResponse:
    return StreamingResponse(io.BytesIO(data), media_type=XLSX, headers={"Content-Disposition": f"attachment; filename={filename}"})


class TooLong(Refusal):
    def __init__(self, said: Said, rows: int):
        super().__init__(409, *said)
        self.more = {"code": "file_too_long", "rows": rows}


async def left_out(rows: list[dict], count: Callable[[], Awaitable[int]], narrow: Said, cut: bool, day: str = "date") -> Said | None:
    """What to write above a file's rows when they aren't all of them, with the days they cover if they have a
    `day` (they are then the newest); refused with the same words until the app asks for what fits (`cut`)."""
    if len(rows) < EXPORT_LIMIT or (total := await count()) <= len(rows):
        return None
    ends = sorted(rows[n][day] for n in (0, -1)) if day in rows[0] else []
    first = ("أحدث", "newest") if ends else ("أول", "first")
    ends = [f"{d.astimezone(TZ):%d/%m/%Y %H:%M}" if isinstance(d, datetime) else f"{d:%d/%m/%Y}" for d in ends]

    def said(ar: str = "", en: str = "") -> Said:
        return Said(f"{first[0]} {len(rows):,} سطر من {total:,}{ar}. {narrow.ar} عشان تاخد الباقي.",
                    f"The {first[1]} {len(rows):,} of {total:,} lines{en}. {narrow.en} to get the rest.")
    if not cut:
        raise TooLong(said(), len(rows))
    return said(f"، من {ends[0]} لحد {ends[1]}", f", from {ends[0]} to {ends[1]}") if ends else said()


async def fitting(db: AsyncSession, sql: str, params: dict, narrow: Said, cut: bool) -> tuple[list[dict], list[str], str | None]:
    """The query's rows that fit in a file, its columns, and what to write above them (left_out)."""
    result = await db.execute(text(f"{sql} LIMIT :lim"), {**params, "lim": EXPORT_LIMIT})
    keys, rows = list(result.keys()), [dict(r) for r in result.mappings()]

    async def count() -> int:
        return await db.scalar(text(f"SELECT count(*) FROM ({sql}) AS found"), params)

    note = await left_out(rows, count, narrow, cut)
    return rows, keys, note and note.ar


async def sheet(db: AsyncSession, sql: str, params: dict, sheet_name: str, narrow: Said, cut: bool, record: str | None = None) -> bytes:
    """The query's rows as a sheet; with `record`, plus one column per custom field of the record."""
    rows, keys, note = await fitting(db, sql, params, narrow, cut)
    if record:
        rows, keys = await with_fields(db, record, rows, keys)
    return await to_excel(rows, sheet_name, keys, note)


async def with_fields(db: AsyncSession, record: str, rows: list[dict], keys: list[str]) -> tuple[list[dict], list[str]]:
    """The rows with one column per custom field of the record (titled by its label), taken from
    the row's `extra` (ADR-006 phase 5: custom fields are usable in reports), and the columns.
    A sensitive field reads «••••» whoever downloads: a file leaves the shop (ERP-GAPS G4, R19)."""
    from app.framework.fields import fields_for, masker
    from app.framework.hooks import workspace_activity

    activity_id = await workspace_activity(db)
    fields = await fields_for(db, record, activity_id)
    mask = await masker(db, record, None, activity_id)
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


# A list's search box, as a parameter.
Search = Annotated[str | None, Query(max_length=200)]
