"""The files an import hands back: the template to fill in and the file of rows that need fixing."""
from __future__ import annotations

import io
from datetime import date, datetime
from decimal import Decimal

from app.core.excel import write_text
from app.platform.imports.reader import GUIDE_SHEET_NAMES
from app.platform.imports.spec import Column

DATA_SHEET = "البيانات"
_HEAD_FILL = "1E3A5F"
_REQUIRED_FILL = "9A3412"
_TEXT_KINDS = ("text", "phone", "email", "choice", "field")

GENERAL_NOTES = (
    ("املأ صفحة «البيانات»: كل سطر سجل واحد. سطر المثال امسحه أو اكتب عليه.",
     "Fill in the «البيانات» sheet: one record per row. Delete or overwrite the example row."),
    ("الأعمدة اللي عليها * مطلوبة. ترتيب الأعمدة مش مهم، وممكن تحذف الأعمدة اللي مش محتاجها.",
     "Columns marked * are required. The column order does not matter, and you may delete columns you do not need."),
    ("الأرقام تتكتب بالعربي أو الإنجليزي (١٢٥٠ أو 1250)، والمسافات الزيادة والسطور الفاضية بتتجاهل.",
     "Numbers may use Arabic or Western digits (١٢٥٠ or 1250); extra spaces and empty rows are ignored."),
    ("لما سجل موجود يتحدّث، الخانة الفاضية بتسيب القيمة القديمة زي ما هي.",
     "When an existing record is updated, an empty cell keeps its current value."),
    ("الحد الأقصى: 5,000 سطر و 5 ميجابايت للملف الواحد. ينفع ترفع .xlsx أو .csv.",
     "Limits: 5,000 rows and 5 MB per file. You can upload .xlsx or .csv."),
)


def _style():
    from openpyxl.styles import Alignment, Font, PatternFill

    return Alignment, Font, PatternFill


def template_xlsx(columns: list[Column], notes: tuple[tuple[str, str], ...] = (), general: tuple[tuple[str, str], ...] = GENERAL_NOTES,
                  rows: list[dict] | None = None) -> bytes:
    """One data sheet (headers in Arabic and English, one example row, or the `rows` given by column
    key) and a sheet explaining every column."""
    import openpyxl
    from openpyxl.utils import get_column_letter

    Alignment, Font, PatternFill = _style()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = DATA_SHEET
    ws.sheet_view.rightToLeft = True
    for ci, col in enumerate(columns, 1):
        cell = ws.cell(row=1, column=ci, value=col.header() + (" *" if col.required else ""))
        cell.fill = PatternFill(start_color=_REQUIRED_FILL if col.required else _HEAD_FILL,
                                end_color=_REQUIRED_FILL if col.required else _HEAD_FILL, fill_type="solid")
        cell.font = Font(bold=True, color="FFFFFF")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        letter = get_column_letter(ci)
        ws.column_dimensions[letter].width = max(16, min(40, len(col.header()) + 4))
        for ri, value in enumerate([col.example] if rows is None else [r.get(col.key) for r in rows], 2):
            cell = ws.cell(row=ri, column=ci, value=_plain(value))
            if col.kind in _TEXT_KINDS:
                # Barcodes and phones stay text: Excel would drop their leading zeros.
                cell.number_format = "@"
        if col.kind in _TEXT_KINDS:
            ws.column_dimensions[letter].number_format = "@"
    ws.row_dimensions[1].height = 32
    ws.freeze_panes = "A2"

    guide = wb.create_sheet(GUIDE_SHEET_NAMES[0])
    guide.sheet_view.rightToLeft = True
    row = 1
    for ar, en in general + tuple(notes):
        guide.cell(row=row, column=1, value=ar).font = Font(bold=True)
        guide.cell(row=row, column=3, value=en)
        row += 1
    row += 1
    heads = ("العمود / Column", "مطلوب؟ / Required", "الشرح", "Explanation", "مثال / Example")
    for ci, title in enumerate(heads, 1):
        c = guide.cell(row=row, column=ci, value=title)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill(start_color=_HEAD_FILL, end_color=_HEAD_FILL, fill_type="solid")
    for col in columns:
        row += 1
        values = (col.header(), "نعم / Yes" if col.required else "لا / No", col.help, col.help_en,
                  "" if col.example is None else str(col.example))
        for ci, v in enumerate(values, 1):
            guide.cell(row=row, column=ci, value=v).alignment = Alignment(wrap_text=True, vertical="top")
    for letter, width in zip("ABCDE", (34, 16, 60, 60, 22), strict=True):
        guide.column_dimensions[letter].width = width
    wb.save(buf := io.BytesIO())
    return buf.getvalue()


def _plain(value):
    if value is None or isinstance(value, (str, int, float, Decimal, datetime, date, bool)):
        return value
    return str(value)


def errors_xlsx(headers: list[str], rows: list[tuple[int, list, list[str]]]) -> bytes:
    """The rows that were not imported, as they were in the file, with the line they were on and
    what is wrong with each: fix them here and upload this file again."""
    import openpyxl
    from openpyxl.utils import get_column_letter

    Alignment, Font, PatternFill = _style()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = DATA_SHEET
    ws.sheet_view.rightToLeft = True
    titles = [*headers, "الأخطاء / Problems", "السطر في الملف الأصلي / Line"]
    for ci, title in enumerate(titles, 1):
        c = ws.cell(row=1, column=ci)
        write_text(c, str(title))
        c.font = Font(bold=True, color="FFFFFF")
        problem = ci > len(headers)
        fill = _REQUIRED_FILL if problem else _HEAD_FILL
        c.fill = PatternFill(start_color=fill, end_color=fill, fill_type="solid")
        ws.column_dimensions[get_column_letter(ci)].width = 50 if ci == len(headers) + 1 else 18
    for ri, (line, cells, problems) in enumerate(rows, 2):
        for ci, v in enumerate(cells, 1):
            cell, v = ws.cell(row=ri, column=ci), _plain(v)
            if isinstance(v, str):
                write_text(cell, v)
            else:
                cell.value = v
        ws.cell(row=ri, column=len(headers) + 1, value="\n".join(problems)).alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(row=ri, column=len(headers) + 2, value=line)
    ws.freeze_panes = "A2"
    wb.save(buf := io.BytesIO())
    return buf.getvalue()
