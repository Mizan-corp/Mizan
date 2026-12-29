"""Reading one spreadsheet cell the way a person meant it.

Files come from Excel, Google Sheets, LibreOffice or another system's export, typed by hand in
Arabic or English. So a number may arrive as a number or as text ("1,250.50", "١٢٥٠٫٥", " 300 ج.م "),
a barcode or a phone as a float (6221000012345.0, 1012345678 for 01012345678), and any text with
trailing spaces, non-breaking spaces or invisible direction marks. Everything here is pure.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

# Arabic-Indic and Eastern Arabic-Indic (Persian) digits, and the Arabic decimal and thousands marks.
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬", "01234567890123456789.,")
# In a number "٫" stays: it is always the decimal mark, while people type "٬" for both, like the comma.
_NUMBER = _DIGITS | {ord("٫"): "٫"}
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


Mark = Literal["dot", "comma"]


class UnclearNumber(ValueError):
    """The number can be read two ways ("1,500": 1500 or 1.5) and nothing says which."""


@dataclass(frozen=True)
class Marks:
    """How a column writes its numbers. `decimal`: which mark opens the decimals, None when the column doesn't say.
    `dots_group`: it has numbers like "1.250,50", so a dot may group thousands."""
    decimal: Mark | None = None
    dots_group: bool = False


# What a number typed as text comes apart into: groups of thousands never start with 0, so "0,500" is half.
_GROUPS = r"[1-9]\d{0,2}(?:%s\d{3})+"
_COMMA_GROUPS, _DOT_GROUPS = (re.compile(_GROUPS % mark) for mark in (",", r"\."))
_ONE_GROUP = re.compile(r"[1-9]\d{0,2}[,.]\d{3}")


def _signed(value) -> tuple[bool, str]:
    """(negative?, digits and marks) of a number typed as text: no currency, spaces or sign."""
    text = clean_text(value)
    if text is None:
        raise ValueError("empty")
    text = _CURRENCY.sub("", text.translate(_NUMBER)).replace(" ", "").replace("'", "").replace("’", "")
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative, text = True, text[1:-1]
    if text.endswith("-") and not text.startswith("-"):
        negative, text = True, text[:-1]
    if text.startswith("-"):
        negative, text = not negative, text[1:]
    elif text.startswith("+"):
        text = text[1:]
    return negative, text


def _whole(text: str) -> str:
    """The digits before the decimals, their thousands ungrouped."""
    if _COMMA_GROUPS.fullmatch(text) or _DOT_GROUPS.fullmatch(text):
        return re.sub(r"[,.]", "", text)
    return text


def _plain(text: str, marks: Marks) -> str:
    """The number as "1250.5", or what isn't one as it was."""
    if "٫" in text:
        whole, _, decimals = text.partition("٫")
        return f"{_whole(whole)}.{decimals}"
    if "," in text and "." in text:
        # The last mark is the decimal one: "1,250.50" or "1.250,50".
        whole, decimals = re.fullmatch(r"(.*)[,.](.*)", text).groups()
        return f"{_whole(whole)}.{decimals}"
    if _ONE_GROUP.fullmatch(text) and ("," in text or marks.dots_group):
        if marks.decimal is None:
            raise UnclearNumber("two readings")
        grouped = ("," in text) == (marks.decimal == "dot")
        return re.sub(r"[,.]", "" if grouped else ".", text)
    if _COMMA_GROUPS.fullmatch(text):
        return text.replace(",", "")
    if re.fullmatch(r"\d+,\d{4,}", text) and marks.decimal != "comma":
        raise ValueError("not a number")  # "1,8500": 1.85, or a slip in 1,850?
    return text.replace(",", ".")


def parse_number(value, marks: Marks = Marks()) -> Decimal:
    """A number from a cell: a number as it is, text as a person writes it, with Arabic digits, a currency or thousands.
    Raises UnclearNumber for text the column's `marks` leave with two readings, ValueError for what isn't a number."""
    if isinstance(value, bool):
        raise ValueError("not a number")
    if isinstance(value, (int, Decimal)):
        return Decimal(value)
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise ValueError("not finite")
        return Decimal(repr(value))
    negative, text = _signed(value)
    text = _plain(text, marks)
    if not re.fullmatch(r"\d+(\.\d+)?|\.\d+", text):
        raise ValueError("not a number")
    number = Decimal(text)
    return -number if negative else number


def column_marks(values: Iterable) -> Marks:
    """What a column's own numbers say about its marks. A comma that surely groups thousands ("1,250.50") settles
    "1,500" beside it, unless another is surely the decimal mark ("12,5", "0,500")."""
    groups = decimals = dots_group = False
    for value in values:
        if not isinstance(value, str):
            continue
        try:
            text = _signed(value)[1]
            parse_number(value, Marks("dot"))
        except ValueError:
            continue
        if "," not in text or _ONE_GROUP.fullmatch(text):
            continue
        point = max(text.rfind("."), text.rfind("٫"))
        if _COMMA_GROUPS.fullmatch(text[:point] if point > text.rfind(",") else text):
            groups = True
        else:
            decimals = True
            dots_group = dots_group or "." in text
    return Marks("dot" if groups and not decimals else None, dots_group)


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
