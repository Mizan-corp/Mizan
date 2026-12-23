"""Reading one spreadsheet cell the way a person meant it.

Files come from Excel, Google Sheets, LibreOffice or another system's export, typed by hand in
Arabic or English. So a number may arrive as a number or as text ("1,250.50", "١٢٥٠٫٥", " 300 ج.م "),
a barcode or a phone as a float (6221000012345.0, 1012345678 for 01012345678), and any text with
trailing spaces, non-breaking spaces or invisible direction marks. Everything here is pure.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

# Arabic-Indic and Eastern Arabic-Indic (Persian) digits, and the Arabic decimal and thousands marks.
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬", "01234567890123456789.,")
# Direction marks, zero-width characters and the byte order mark that Excel and browsers leave.
_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff\u00ad]")
_SPACES = re.compile(r"\s+")
# Currency written next to an amount.
_CURRENCY = re.compile(r"(ج\.?\s?م\.?|جنيه(ا|ات)?|جم|egp|le|l\.e\.?|£|\$|usd|ر\.?\s?س\.?|ريال|sar|aed|درهم)", re.IGNORECASE)


def to_ascii_digits(value: str) -> str:
    return value.translate(_DIGITS)


def clean_text(value) -> str | None:
    """A cell as text: None for an empty cell; numbers without a trailing ".0" (a barcode typed as a
    number); dates as YYYY-MM-DD; spaces trimmed and collapsed; invisible marks dropped."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, float):
        if value != value:  # NaN
            return None
        value = str(int(value)) if value.is_integer() else repr(value)
    elif isinstance(value, datetime):
        value = value.date().isoformat() if not (value.hour or value.minute or value.second) else value.isoformat(sep=" ")
    elif isinstance(value, date):
        value = value.isoformat()
    text = unicodedata.normalize("NFKC", str(value))
    text = _INVISIBLE.sub("", text).replace("\u00a0", " ")
    text = _SPACES.sub(" ", text).strip()
    return text or None


def parse_number(value) -> Decimal:
    """A number from a cell; ValueError when it isn't one.

    Accepts Arabic digits, thousands separators ("1,250.50", "1.250,50", "1 250"), the Arabic
    decimal mark, a currency next to it, a minus before or after (typed right to left) and
    accounting brackets "(150)"."""
    if isinstance(value, bool):
        raise ValueError("boolean")
    if isinstance(value, (int, Decimal)):
        return Decimal(value)
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError("not finite")
        return Decimal(repr(value))
    text = clean_text(value)
    if text is None:
        raise ValueError("empty")
    text = to_ascii_digits(text)
    text = _CURRENCY.sub("", text).replace(" ", "").replace("'", "").replace("’", "")
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative, text = True, text[1:-1]
    if text.endswith("-") and not text.startswith("-"):
        negative, text = True, text[:-1]
    if text.startswith("-"):
        negative, text = not negative, text[1:]
    elif text.startswith("+"):
        text = text[1:]
    if "," in text and "." in text:
        # The last mark is the decimal one: "1,250.50" or "1.250,50".
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        # "1,250" and "1,250,000" are thousands; "12,5" is a decimal comma.
        text = text.replace(",", "") if re.fullmatch(r"\d{1,3}(,\d{3})+", text) else text.replace(",", ".")
    if not re.fullmatch(r"\d+(\.\d+)?|\.\d+", text):
        raise ValueError("not a number")
    try:
        number = Decimal(text)
    except InvalidOperation:
        raise ValueError("not a number") from None
    return -number if negative else number


def clean_phone(value) -> str | None:
    """A phone as typed, with Western digits. A 10-digit Egyptian mobile that Excel stored as a
    number (1012345678) gets its leading zero back."""
    numeric = isinstance(value, (int, float)) and not isinstance(value, bool)
    text = clean_text(value)
    if text is None:
        return None
    text = to_ascii_digits(text)
    if numeric and re.fullmatch(r"1[0125]\d{8}", text):
        text = "0" + text
    return text


def normalize_name(value: str | None) -> str:
    """The form two names are compared in (a product, a category, a customer): case, Arabic letter
    variants, diacritics and spacing don't make two names different."""
    if not value:
        return ""
    text = clean_text(value) or ""
    text = text.lower()
    text = re.sub("[\u064b-\u065f\u0670\u0640]", "", text)  # diacritics and tatweel
    text = text.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي"}))
    return to_ascii_digits(text)


def normalize_header(value) -> str:
    """A column title reduced to letters and digits, for matching it to a field."""
    text = normalize_name(clean_text(value))
    text = re.sub(r"[^0-9a-z\u0621-\u064a]+", " ", text)
    return _SPACES.sub(" ", text).strip()


def header_parts(value) -> list[str]:
    """A title and its parts: the template writes "سعر التجزئة / Retail price", and either half
    alone (or the whole) names the field."""
    raw = clean_text(value) or ""
    parts = [raw, *re.split(r"[/|\n،]", raw)]
    out: list[str] = []
    for p in parts:
        n = normalize_header(re.sub(r"\(.*?\)|\*", " ", p))
        if n and n not in out:
            out.append(n)
    return out
