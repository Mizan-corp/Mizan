"""Reading an uploaded .xlsx or .csv into a header row and data rows.

The header is the first row with anything in it; rows with nothing in them are skipped (a sheet
often has blank lines in the middle or formatting far below the data); each row keeps its line
number in the file, so a message says «السطر 7» for what the person sees as row 7.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field

from app.platform.imports.values import clean_text

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 5000
MAX_COLUMNS = 200
# The template's own explanation sheet is never read as data.
GUIDE_SHEET_NAMES = ("شرح الأعمدة", "Columns guide")


class FileProblem(Exception):
    """The file can't be read at all; `message` and `message_en` say why, in plain words."""

    def __init__(self, message: str, message_en: str):
        super().__init__(message)
        self.message = message
        self.message_en = message_en


@dataclass
class Table:
    headers: list[str]
    rows: list[tuple[int, list]] = field(default_factory=list)  # (line number in the file, cells)
    sheet: str | None = None


def _kind(filename: str, content: bytes) -> str:
    name = (filename or "").lower()
    if content[:4] == b"PK\x03\x04":
        return "xlsx"
    if content[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" or name.endswith(".xls"):
        raise FileProblem("ملفات Excel القديمة (.xls) مش مدعومة — افتح الملف في Excel واحفظه بصيغة .xlsx أو CSV",
                          "Old Excel files (.xls) are not supported: open the file in Excel and save it as .xlsx or CSV")
    if name.endswith((".xlsx", ".xlsm")):
        raise FileProblem("الملف مش ملف Excel سليم (.xlsx) — جرّب تحفظه تاني من Excel",
                          "The file is not a valid Excel (.xlsx) file: try saving it again from Excel")
    if name.endswith((".csv", ".txt")) or not name:
        return "csv"
    raise FileProblem("نوع الملف مش مدعوم — ارفع ملف Excel (.xlsx) أو CSV",
                      "This file type is not supported: upload an Excel (.xlsx) or CSV file")


def _too_many_rows(most: int) -> FileProblem:
    return FileProblem(f"الملف فيه أكتر من {most:,} سطر — قسّمه على أكتر من ملف",
                       f"The file has more than {most:,} rows: split it into several files")


def _table(rows_iter, sheet: str | None, most: int) -> Table:
    headers: list[str] | None = None
    rows: list[tuple[int, list]] = []
    last = 0
    for line, cells in rows_iter:
        cells = list(cells[:MAX_COLUMNS])
        if not any(clean_text(c) is not None for c in cells):
            if line - last > most:
                break  # formatting far below the data, not more data
            continue
        last = line
        if headers is None:
            headers = [clean_text(c) or "" for c in cells]
            while headers and not headers[-1]:
                headers.pop()
            continue
        if len(rows) >= most:
            raise _too_many_rows(most)
        rows.append((line, cells))
    if not headers:
        raise FileProblem("الملف فاضي — مفيش صف عناوين ولا بيانات", "The file is empty: no header row and no data")
    width = len(headers)
    return Table(headers=headers, rows=[(line, (cells + [None] * width)[:width]) for line, cells in rows], sheet=sheet)


def _read_xlsx(content: bytes, most: int) -> Table:
    import zipfile

    import openpyxl

    try:
        wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except (zipfile.BadZipFile, KeyError, ValueError, OSError):
        raise FileProblem("الملف مش ملف Excel سليم (.xlsx) — جرّب تحفظه تاني من Excel",
                          "The file is not a valid Excel (.xlsx) file: try saving it again from Excel") from None
    try:
        sheets = [ws for ws in wb.worksheets if ws.title not in GUIDE_SHEET_NAMES] or wb.worksheets
        ws = sheets[0]
        return _table(((i, row) for i, row in enumerate(ws.iter_rows(values_only=True), 1)), ws.title, most)
    finally:
        wb.close()


def _decode(content: bytes) -> str:
    # Excel's «Unicode Text» and some devices write UTF-16, which always starts with its mark.
    for encoding in ("utf-16",) if content[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1256"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise FileProblem("مش قادرين نقرا حروف الملف — احفظه من Excel بصيغة «CSV UTF-8»",
                      "The file's characters can't be read: save it from Excel as «CSV UTF-8»")


def _read_csv(content: bytes, most: int) -> Table:
    text = _decode(content)
    sample = text[:20000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ","
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    try:
        return _table(((i, row) for i, row in enumerate(reader, 1)), None, most)
    except csv.Error:
        raise FileProblem("ملف CSV فيه سطر مكسور (علامة تنصيص مش مقفولة)",
                          "The CSV file has a broken line (an unclosed quote)") from None


def read_table(content: bytes, filename: str, max_rows: int = MAX_ROWS) -> Table:
    """The file's first data sheet as a Table, or FileProblem."""
    if not content:
        raise FileProblem("الملف فاضي", "The file is empty")
    if len(content) > MAX_BYTES:
        raise FileProblem("حجم الملف أكبر من 5 ميجابايت — قسّمه على أكتر من ملف",
                          "The file is larger than 5 MB: split it into several files")
    return (_read_xlsx if _kind(filename, content) == "xlsx" else _read_csv)(content, max_rows)
