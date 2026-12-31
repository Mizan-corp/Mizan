"""The import engine (ADR-019), offline: cells read the way a person meant them, real .xlsx and CSV
files (made here with openpyxl) read into rows, headers matched in Arabic or English, cells checked
with plain messages, the template and the error file read back, and the run modes."""
import asyncio
import io
import os
import sys
import unittest
import uuid
from datetime import datetime
from decimal import Decimal
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@127.0.0.1/unused")
os.environ.setdefault("SECRET_KEY", "offline-test-not-used-for-signing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import openpyxl

from app.platform.imports import engine
from app.platform.imports.reader import MAX_ROWS, FileProblem, read_table
from app.platform.imports.spec import Column, Msg, Option, auto_map, checked_mapping, read_cell
from app.platform.imports.values import Marks, UnclearNumber, clean_phone, clean_text, column_marks, header_parts, normalize_name, parse_number
from app.platform.imports.workbook import errors_xlsx, template_xlsx
from app.platform.tenancy.context import current_tenant_id

D = Decimal


def xlsx(rows, sheets=None) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in rows:
        ws.append(list(r))
    for title, extra in (sheets or {}).items():
        other = wb.create_sheet(title, 0)
        for r in extra:
            other.append(list(r))
    wb.save(buf := io.BytesIO())
    return buf.getvalue()


COLUMNS = [
    Column("name", "الاسم", "Name", required=True, max_length=20, aliases=("اسم الصنف",), example="شاي"),
    Column("price", "سعر التجزئة", "Retail price", kind="money", aliases=("السعر",), example=10),
    Column("qty", "الكمية", "Quantity", kind="qty", example=3),
    Column("balance", "الرصيد", "Balance", kind="signed_money", example=-5),
    Column("phone", "الهاتف", "Phone", kind="phone", example="01012345678"),
    Column("email", "الإيميل", "Email", kind="email", example="a@b.co"),
    Column("vat", "الضريبة", "VAT", kind="choice", choices={"خاضع": "standard", "معفي": "exempt"},
           choices_help="خاضع، معفى", example="خاضع"),
]


class Values(unittest.TestCase):
    def test_numbers_as_people_write_them(self):
        cases = {"1,250.50": "1250.50", "1.250,50": "1250.50", "١٢٥٠٫٥": "1250.5", "١٬٢٥٠٫٥": "1250.5", " 300 ج.م ": "300",
                 "1٫500": "1.5", "0,500": "0.5", "٠٬٥٠٠": "0.5", "33٬5": "33.5", "1,234,567": "1234567", "1.500": "1.5", "1250,500": "1250.5",
                 "EGP 15": "15", "12,5": "12.5", "(150)": "-150", "150-": "-150", "-7": "-7", "+3": "3", "1 250": "1250",
                 "۴۵": "45"}
        for raw, expected in cases.items():
            self.assertEqual(parse_number(raw), D(expected), raw)
        self.assertEqual(parse_number(45.5), D("45.5"))
        self.assertEqual(parse_number(7), D("7"))
        for bad in ("abc", "", "1.2.3", "1,2,3", "1,8500", "0,500.00", "12,50.5", "1|5", "12abc", True, float("nan")):
            with self.assertRaises(ValueError, msg=repr(bad)):
                parse_number(bad)

    def test_a_comma_that_can_be_read_two_ways_is_never_guessed(self):
        for text, dot, comma in (("1,500", "1500", "1.5"), ("٢٬٢٥٠", "2250", "2.25"), ("-1,500 ج.م", "-1500", "-1.5"), ("(250,000)", "-250000", "-250")):
            with self.assertRaises(UnclearNumber, msg=text):
                parse_number(text)
            self.assertEqual([parse_number(text, Marks(m)) for m in ("dot", "comma")], [D(dot), D(comma)], text)
        # The answer is for those only: a number with one reading keeps it.
        for mark in ("dot", "comma"):
            self.assertEqual([parse_number(t, Marks(mark)) for t in ("0,500", "12,5", "1,250.50", "1.500")], [D("0.5"), D("12.5"), D("1250.50"), D("1.5")])
        self.assertEqual(parse_number("1,8500", Marks("comma")), D("1.85"))

    def test_a_column_settles_its_own_commas_when_it_can(self):
        for column, marks in ((["1,250.50", "1,500", 7, None, "abc"], Marks("dot")), (["1,234,567", "1,500"], Marks("dot")),
                              (["1,500", "2,000"], Marks()), (["0,500", "1,500"], Marks()), (["1,250.50", "12,5", "1,500"], Marks()),
                              (["1.250,50", "1,500", "1.500"], Marks(None, dots_group=True)), ([1.5, "1.500", "45"], Marks())):
            self.assertEqual(column_marks(column), marks, column)
        # Beside "1.250,50" a dot may group thousands too.
        with self.assertRaises(UnclearNumber):
            parse_number("1.500", Marks(None, dots_group=True))
        self.assertEqual([parse_number("1.500", Marks(m, dots_group=True)) for m in ("dot", "comma")], [D("1.5"), D("1500")])

    def test_text_cells(self):
        self.assertIsNone(clean_text("   "))
        self.assertIsNone(clean_text(None))
        self.assertEqual(clean_text("  شاي \u00a0 العروسة\u200f "), "شاي العروسة")
        self.assertEqual(clean_text(6221000012345.0), "6221000012345")
        self.assertEqual(clean_text(datetime(2026, 12, 1)), "2026-12-01")
        self.assertEqual(clean_phone(1012345678), "01012345678")  # Excel dropped the leading zero
        self.assertEqual(clean_phone("٠١٠١٢٣٤٥٦٧٨"), "01012345678")
        self.assertEqual(clean_phone("+20 100 000 0000"), "+20 100 000 0000")

    def test_names_compare_without_letter_variants(self):
        self.assertEqual(normalize_name("أحمد  "), normalize_name("احمد"))
        self.assertEqual(normalize_name("مكتبة"), normalize_name("مكتبه"))
        self.assertEqual(normalize_name("Tea"), normalize_name("TEA"))
        self.assertEqual(header_parts("سعر التجزئة / Retail price *"), ["سعر التجزيه retail price", "سعر التجزيه", "retail price"])


class Reading(unittest.TestCase):
    def test_xlsx_rows_keep_their_line_and_skip_empty_rows(self):
        content = xlsx([[None, None], ["الاسم", "السعر", None], [None, None], ["شاي ", "١٠"], [None, None], ["سكر", 5]])
        table = read_table(content, "list.xlsx")
        self.assertEqual(table.headers, ["الاسم", "السعر"])
        self.assertEqual([(line, cells) for line, cells in table.rows], [(4, ["شاي ", "١٠"]), (6, ["سكر", 5])])

    def test_the_templates_guide_sheet_is_never_data(self):
        content = xlsx([["الاسم"], ["شاي"]], sheets={"شرح الأعمدة": [["العمود"], ["x"]]})
        self.assertEqual(read_table(content, "t.xlsx").headers, ["الاسم"])

    def test_csv_in_utf8_or_windows_arabic_with_any_separator(self):
        for content in ("الاسم,السعر\nشاي,10\n".encode("utf-8-sig"), "الاسم;السعر\r\nشاي;10\r\n".encode("cp1256"),
                        "الاسم\tالسعر\nشاي\t10\n".encode()):
            table = read_table(content, "list.csv")
            self.assertEqual((table.headers, table.rows), (["الاسم", "السعر"], [(2, ["شاي", "10"])]))

    def test_unreadable_files_say_why(self):
        cases = [(b"", "list.xlsx", "فاضي"), (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1....", "old.xls", ".xls"),
                 (b"not a zip", "list.xlsx", "Excel سليم"), (b"x" * (5 * 1024 * 1024 + 1), "a.csv", "5 ميجابايت"),
                 (b"abc", "a.pdf", "مش مدعوم"), (xlsx([[None]]), "a.xlsx", "فاضي")]
        for content, name, words in cases:
            with self.assertRaises(FileProblem, msg=name) as ctx:
                read_table(content, name)
            self.assertIn(words, ctx.exception.message)
            self.assertTrue(ctx.exception.message_en)

    def test_at_most_5000_rows(self):
        read_table(xlsx([["الاسم"], *[[f"r{i}"] for i in range(MAX_ROWS)]]), "ok.xlsx")
        with self.assertRaises(FileProblem) as ctx:
            read_table(xlsx([["الاسم"], *[[f"r{i}"] for i in range(MAX_ROWS + 1)]]), "big.xlsx")
        self.assertIn("5,000", ctx.exception.message)


class Mapping(unittest.TestCase):
    def test_headers_match_in_arabic_english_or_both(self):
        headers = ["Retail Price", "اسم الصنف", "ملاحظات", "الهاتف / Phone", "E-mail", "الكميه"]
        mapping = auto_map(headers, COLUMNS)
        # «E-mail» is «email» once spaces and marks are dropped.
        self.assertEqual(mapping, {"name": 1, "price": 0, "qty": 5, "balance": None, "phone": 3, "email": 4, "vat": None})

    def test_a_sent_mapping_wins_and_bad_positions_are_dropped(self):
        headers = ["الاسم", "السعر", "شيء"]
        self.assertEqual(checked_mapping({"price": 2, "qty": 99, "balance": "1"}, headers, COLUMNS),
                         {"name": 0, "price": 2, "qty": None, "balance": None, "phone": None, "email": None, "vat": None})


class Cells(unittest.TestCase):
    def check(self, key, raw):
        return read_cell(next(c for c in COLUMNS if c.key == key), raw)

    def test_values_and_plain_messages(self):
        self.assertEqual(self.check("price", "٤٥٫٥"), (D("45.50"), None))
        self.assertEqual(self.check("price", "12.345"), (D("12.35"), None))
        self.assertEqual(self.check("qty", "2.5"), (D("2.500"), None))
        self.assertEqual(self.check("balance", "-200"), (D("-200.00"), None))
        self.assertEqual(self.check("vat", " معفى "), ("exempt", None))
        self.assertEqual(self.check("email", "Sara@Example.COM "), ("sara@example.com", None))
        self.assertEqual(self.check("price", None), (None, None))
        self.assertEqual(self.check("price", "abc")[1], Msg("«سعر التجزئة» مش رقم: «abc»", "«Retail price» is not a number: «abc»"))
        self.assertEqual(self.check("price", "-1")[1].ar, "«سعر التجزئة» لازم يكون صفر أو أكتر")
        self.assertIn("أطول من 20", self.check("name", "x" * 21)[1].ar)
        self.assertIn("المسموح: خاضع، معفى", self.check("vat", "نص")[1].ar)
        self.assertIn("مش إيميل صحيح", self.check("email", "sara@")[1].ar)
        self.assertIn("أكبر من المسموح", self.check("price", "99999999999")[1].ar)


class Files(unittest.TestCase):
    def test_the_template_reads_back_with_every_column_matched(self):
        table = read_table(template_xlsx(COLUMNS), "template.xlsx")
        self.assertEqual(table.sheet, "البيانات")
        self.assertEqual(table.headers[0], "الاسم / Name *")
        mapping = auto_map(table.headers, COLUMNS)
        self.assertEqual(mapping, {c.key: i for i, c in enumerate(COLUMNS)})
        line, cells = table.rows[0]
        self.assertEqual(line, 2)
        for col in COLUMNS:
            value, error = read_cell(col, cells[mapping[col.key]])
            self.assertIsNone(error, col.key)
            self.assertIsNotNone(value, col.key)
        guide = openpyxl.load_workbook(io.BytesIO(template_xlsx(COLUMNS)))["شرح الأعمدة"]
        self.assertTrue(any(r[0] == "الاسم / Name" and r[1] == "نعم / Yes" for r in guide.iter_rows(values_only=True)))

    def test_the_error_file_can_be_fixed_and_uploaded_again(self):
        content = errors_xlsx(["الاسم", "السعر"], [(5, ["سكر", "abc"], ["«السعر» مش رقم: «abc»"])])
        table = read_table(content, "errors.xlsx")
        self.assertEqual(table.headers, ["الاسم", "السعر", "الأخطاء / Problems", "السطر في الملف الأصلي / Line"])
        self.assertEqual(table.rows, [(2, ["سكر", "abc", "«السعر» مش رقم: «abc»", 5])])
        self.assertEqual(auto_map(table.headers, COLUMNS[:2]), {"name": 0, "price": 1})


class FakeImporter:
    """Stores rows in a list; a row named «رفض» is refused while applying, as a service would."""
    entity, label, label_en = "things", "أشياء", "Things"

    def __init__(self):
        self.saved = []

    async def columns(self, db, user):
        return COLUMNS[:2]

    def options(self):
        return [Option("existing", "لو موجود", "If it exists", "update",
                       [{"value": "update", "label": "حدّث", "label_en": "Update"}])]

    async def prepare(self, db, user, options, rows):
        return {"options": options}

    async def check(self, db, ctx, row):
        if row.values.get("name") == "موجود":
            row.action = "update"

    async def problems(self, db, ctx, rows):
        return []

    async def before_apply(self, db, ctx, rows):
        pass

    async def apply(self, db, ctx, row):
        from fastapi import HTTPException

        if row.values["name"] == "رفض":
            raise HTTPException(409, "الاسم مستخدم")
        self.saved.append(row.values["name"])

    async def finish(self, db, ctx, rows, file_name):
        pass

    def after_commit(self, ctx):
        pass


class FakeDb:
    def __init__(self):
        self.commits = self.rollbacks = 0

    async def execute(self, *args):
        pass

    async def scalar(self, *args):
        return []  # no modules said, so the default ones: Accounting isn't among them

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1

    def begin_nested(self):
        db = self

        class Savepoint:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *exc):
                if exc[0]:
                    db.rollbacks += 1
                return False
        return Savepoint()


def run(coro):
    return asyncio.run(coro)


class Flow(unittest.TestCase):
    FILE = xlsx([["Name", "Price"], ["شاي", "10"], ["موجود", "٥"], ["سكر", "غالي"], ["رفض", "1"]])

    def setUp(self):
        self.addCleanup(current_tenant_id.reset, current_tenant_id.set(uuid.uuid4()))

    def test_preview_counts_and_lists_issues(self):
        out = run(engine.preview(FakeDb(), None, FakeImporter(), self.FILE, "f.xlsx", {}))
        self.assertEqual(out["counts"], {"rows": 4, "create": 2, "update": 1, "skip": 0, "errors": 1, "warnings": 0})
        self.assertEqual(out["issues"], [{"line": 4, "kind": "error", "message": "«سعر التجزئة» مش رقم: «غالي»",
                                          "message_en": "«Retail price» is not a number: «غالي»"}])
        self.assertTrue(out["error_file"])
        self.assertEqual(out["option_defs"][0]["key"], "existing")
        # The rows that will be written, not the refused one, with the first columns by default.
        self.assertEqual([c["key"] for c in out["preview_columns"]], ["name", "price"])
        self.assertEqual([(r["line"], r["action"], r["values"]["name"]) for r in out["sample"]],
                         [(2, "create", "شاي"), (3, "update", "موجود"), (5, "create", "رفض")])
        self.assertEqual(out["notes"], [])

    def test_all_or_nothing_writes_nothing_when_a_row_is_bad(self):
        imp, db = FakeImporter(), FakeDb()
        out = run(engine.run(db, None, imp, self.FILE, "f.xlsx", {"mode": "all"}))
        self.assertEqual((out["committed"], imp.saved, db.commits), (False, [], 0))

    def test_all_or_nothing_rolls_back_a_row_the_service_refuses(self):
        imp, db = FakeImporter(), FakeDb()
        content = xlsx([["Name"], ["شاي"], ["رفض"]])
        out = run(engine.run(db, None, imp, content, "f.xlsx", {"mode": "all"}))
        self.assertEqual((out["committed"], db.commits, db.rollbacks), (False, 0, 1))
        self.assertIn("السطر 3", out["problems"][0]["message"])
        self.assertEqual(out["issues"][0]["message"], "الاسم مستخدم")

    def test_valid_rows_only_skips_the_bad_and_the_refused(self):
        imp, db = FakeImporter(), FakeDb()
        out = run(engine.run(db, None, imp, self.FILE, "f.xlsx", {"mode": "valid"}))
        self.assertTrue(out["committed"])
        self.assertEqual(imp.saved, ["شاي", "موجود"])
        self.assertEqual(out["counts"], {"rows": 4, "created": 1, "updated": 1, "skipped": 0, "errors": 2, "warnings": 0})
        self.assertEqual(sorted(i["line"] for i in out["issues"]), [4, 5])

    def test_a_missing_required_column_is_a_file_problem(self):
        out = run(engine.run(FakeDb(), None, FakeImporter(), xlsx([["Price"], ["1"]]), "f.xlsx", {}))
        self.assertFalse(out["committed"])
        self.assertIn("«الاسم» مطلوب", out["problems"][0]["message"])


if __name__ == "__main__":
    unittest.main()
