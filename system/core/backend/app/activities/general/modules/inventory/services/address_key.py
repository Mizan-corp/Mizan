"""A product's or category's public address segment, made from its slug or its name.

Lowercase, letters and digits only (Arabic kept), one dash between words, at most 120 characters.
Marks written on or inside a letter (a shadda, the other vowel marks, a joiner) are dropped first,
so they never split a word: «اتعدّش» answers on `اتعدش`. The address it had while they did split it
(`split_key`) stays good: the site leads it to the one now (storefront/cards.py).

The ERP's own copy, which shows the address while it is typed: `publicAddressKey` in the inventory
frontend's lib.ts.
"""
import re
import unicodedata

from sqlalchemy import func

# Combining marks (Latin, Arabic, Quranic), joiners and direction marks. Python, PostgreSQL and
# JavaScript all read this class the same way.
MARKS = "[\u0300-\u036f\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06dc\u06df-\u06e4\u06e7\u06e8\u06ea-\u06ed\u200c-\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]"
_MARKS = re.compile(MARKS)
_BETWEEN = re.compile("[^0-9a-z\u0621-\u064a]+")


def _segment(text: str) -> str:
    return _BETWEEN.sub("-", text.strip().lower()).strip("-")[:120].strip("-")


def address_key(value) -> str:
    """The segment for `value`; "" when it has no letter or digit."""
    if not isinstance(value, str):
        return ""
    return _segment(_MARKS.sub("", unicodedata.normalize("NFKC", value)))


def split_key(value) -> str:
    """The segment `value` had while a mark split its word."""
    return _segment(unicodedata.normalize("NFKC", value)) if isinstance(value, str) else ""


def without_marks(column):
    """`column` in SQL without its marks, to look for a segment's words in names."""
    return func.regexp_replace(column, MARKS, "", "g")
