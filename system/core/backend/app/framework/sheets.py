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
SHEET_ROWS = 1_000_000  # a sheet holds 1,048,576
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
    "product": "الصنف", "unit_price": "سعر الوحدة", "discount": "الخصم", "unit_cost": "تكلفة الوحدة", "qty_ordered": "الكمية المطلوبة",
    "qty_received": "الكمية المستلمة", "tracking_code": "كود المتابعة", "device": "الجهاز", "fault": "العطل", "stage": "المرحلة",
    "internal_note": "ملاحظة للمحل", "emp_code": "كود الموظف", "position": "الوظيفة", "monthly_salary": "الراتب الشهري",
    "hire_date": "تاريخ التعيين",
}
STATUSES = {"quotation": "عرض سعر", "in_stock": "متوفر", "low_stock": "وصل لحد الطلب", "out_of_stock": "نفد الرصيد",
            "out_here": "خلص في الفرع ده", "low_here": "قرّب يخلص في الفرع ده", "uncounted": "لسه ما اتجردش", "confirmed": "مؤكدة", "returned": "مرتجع", "draft": "مسودة", "approved": "معتمد", "rejected": "مرفوض",
            "cancelled": "ملغى", "received": "مستلم", "partial": "مستلم جزئيًا", "pending": "قيد الانتظار",
            "tracked": "اتجرد", "untracked": "لسه ما اتجردش", "never_count": "ما بيتعدّش", "service": "خدمة",
            "over_limit": "تجاوز السقف", "owes": "عليه مستحق", "in_credit": "ليه عندك", "settled": "خالص"}
# Each way of paying has one name on every screen, paper and file: test_payment_methods.py holds them to it.
METHODS = {"cash": "كاش", "card": "كارت", "bank": "تحويل بنكي", "cheque": "شيك", "wallet": "محفظة", "credit": "آجل",
           "safe": "كاش من خزنة", "payroll": "رواتب", "split": "مقسم", "cod": "عند الاستلام", "held": "مدفوع قبل كده"}
SOURCES = {"till": "المحل", "website": "الموقع", "phone": "التليفون"}
MONEY_FORMAT = "#,##0.00"
QTY_FORMAT = "#,##0.###"


def _cell(ws, val, key: str):
    from openpyxl.cell import WriteOnlyCell

    c = WriteOnlyCell(ws, value="")
    if isinstance(val, bool):
        c.value = "نعم" if val else "لا"
    elif isinstance(val, (Decimal, float, int)):
        c.value = float(val) if isinstance(val, Decimal) else val
        if key.startswith("qty") or key == "on_the_way":
            c.number_format = QTY_FORMAT
        elif not isinstance(val, int):
            c.number_format = MONEY_FORMAT
    elif isinstance(val, datetime):
        c.value = val.astimezone(TZ).replace(tzinfo=None) if val.tzinfo else val
        c.number_format = "yyyy-mm-dd hh:mm"
    elif isinstance(val, date):
        c.value = val
        c.number_format = "yyyy-mm-dd"
    elif val is not None:
        val = getattr(val, "value", val)
        text_val = str(val)
        if key in ("status", "stock_status", "account_state"):
            text_val = STATUSES.get(text_val, text_val)
        elif key == "payment_method":
            text_val = METHODS.get(text_val, text_val)
        elif key == "source":
            text_val = SOURCES.get(text_val, text_val)
        write_text(c, text_val)
    return c


class Book:
    """An Excel file written as its rows come, so a list of any length takes little memory: right to left, a
    header row of Arabic titles, then the rows. A file with no row still has its header; a list longer than
    a sheet can be goes on in another. `note` is a line above the header: what the file leaves out."""

    def __init__(self, name: str, keys: list[str], note: str | None = None):
        import openpyxl

        self.file, self.name, self.keys, self.note, self.rows = openpyxl.Workbook(write_only=True), name, keys, note, 0
        self._sheet()

    def _sheet(self) -> None:
        from openpyxl.cell import WriteOnlyCell
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter

        n = len(self.file.worksheets) + 1
        self.ws = ws = self.file.create_sheet(self.name if n == 1 else f"{self.name} {n}")
        ws.sheet_view.rightToLeft = True
        ws.freeze_panes = "A3" if self.note else "A2"
        if self.note:
            write_text(cell := WriteOnlyCell(ws, value=""), self.note)
            cell.font = Font(bold=True, size=11)
            cell.alignment = Alignment(horizontal="right", readingOrder=2)
            ws.append([cell])
            ws.merged_cells.ranges.add(f"A1:{get_column_letter(max(len(self.keys), 1))}1")
        head = []
        for i, k in enumerate(self.keys, 1):
            ws.column_dimensions[get_column_letter(i)].width = 20
            head.append(cell := WriteOnlyCell(ws, value=""))
            write_text(cell, TITLES.get(k, k))
            cell.fill = PatternFill(start_color="1e3a5f", end_color="1e3a5f", fill_type="solid")
            cell.font = Font(bold=True, color="ffffff", size=11)
            cell.alignment = Alignment(horizontal="center")
        ws.append(head)

    def add(self, rows: list[dict]) -> None:
        for row in rows:
            if self.rows and self.rows % SHEET_ROWS == 0:
                self._sheet()
            self.ws.append([_cell(self.ws, row.get(k), k) for k in self.keys])
            self.rows += 1

    def save(self, to) -> None:
        self.file.save(to)


async def to_excel(rows: list[dict], sheet_name: str = "Sheet1", keys: list[str] | None = None, note: str | None = None) -> bytes:
    """The rows as one file, with the columns of `keys`, else the first row's, under `note` if there is one."""
    book = Book(sheet_name, keys if keys is not None else (list(rows[0].keys()) if rows else []), note)

    def write() -> bytes:
        book.add(rows)
        book.save(buf := io.BytesIO())
        return buf.getvalue()

    return await asyncio.to_thread(write)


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
    """The rows with the columns of the record's custom fields (field_columns), and the columns."""
    keys, put = await field_columns(db, record, keys)
    return [put(row) for row in rows], keys


async def field_columns(db: AsyncSession, record: str, keys: list[str]) -> tuple[list[str], Callable[[dict], dict]]:
    """The columns with one for each custom field of the record (titled by its label), and what puts
    a row's `extra` in them (ADR-006 phase 5: custom fields are usable in reports).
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

    def put(row: dict) -> dict:
        extra = mask(row.pop("extra", None) or {}) or {}
        return {**row, **{title: _field_cell(extra.get(key), kinds[key]) for key, title in titles}}

    return keys + [t for _, t in titles], put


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
