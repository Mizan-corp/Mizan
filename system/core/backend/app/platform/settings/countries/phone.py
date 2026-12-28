"""The one phone rule (ADR-021 D14): what a visitor types becomes one number, or is refused.

`normalize("010 1234 5678")`, `normalize("+2010…")` and `normalize("002010…")` all give
"+201012345678" (E.164) for an Egyptian workspace; Arabic-Indic digits count as digits. The site
takes mobile numbers only: they are what a shop calls, sends a code to and reaches on WhatsApp. A
number from another country, a landline or a made-up network is refused, and `invalid_message()`
says what to write instead, in the page's language.
"""
from __future__ import annotations

import unicodedata

from . import _read


def _digits(raw: str) -> str:
    """Every digit in `raw` as 0-9 (Arabic-Indic and other decimal digits included)."""
    return "".join(str(unicodedata.decimal(ch)) for ch in raw if unicodedata.decimal(ch, None) is not None)


def normalize(raw: object, country: str | None = None) -> str | None:
    """`raw` as an E.164 mobile number of the country ("+201012345678"), or None."""
    if not isinstance(raw, str):
        return None
    rules = _read(country)["phone"]
    cc, trunk, length = rules["country_code"], rules["trunk_prefix"], rules["national_length"]
    digits = _digits(raw)
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) == len(cc) + length and digits.startswith(cc):
        national = digits[len(cc):]
    elif trunk and len(digits) == len(trunk) + length and digits.startswith(trunk):
        national = digits[len(trunk):]
    elif len(digits) == length:
        national = digits
    else:
        return None
    if not any(national.startswith(p) for p in rules["mobile_prefixes"]):
        return None
    return f"+{cc}{national}"


def rules(country: str | None = None) -> dict:
    """The rule as a page hands it to the browser, which checks a number the same way before it is sent."""
    r = _read(country)["phone"]
    return {"cc": r["country_code"], "trunk": r["trunk_prefix"], "length": r["national_length"], "starts": list(r["mobile_prefixes"])}


def example(country: str | None = None) -> str:
    """What a number looks like, for an empty field: "01xxxxxxxxx"."""
    number = _read(country)["phone"]["example"]
    return number[:2] + "x" * (len(number) - 2)


def invalid_message(lang: str | None, country: str | None = None) -> str:
    """Why a number was refused and what to write, in Arabic or English."""
    copy = _read(country)["phone"]["invalid"]
    return copy["en"] if str(lang or "ar").split("-")[0] == "en" else copy["ar"]


def masked(number: str | None, country: str | None = None) -> str | None:
    """A number of the country written for a page someone may share: the country code, the first
    three digits and the last two, the rest as dots ("+20 100 ••• ••67"). None for
    any other number."""
    local = normalize(number, country)
    if local is None:
        return None
    cc = _read(country)["phone"]["country_code"]
    national = local[1 + len(cc):]
    hidden = "•" * (len(national) - 5) + national[-2:]
    return f"+{cc} {national[:3]} {hidden[:3]} {hidden[3:]}"


def wa_digits(number: str | None, country: str | None = None) -> str | None:
    """Digits for https://wa.me/<digits>: a local mobile gets its country code; any other number
    keeps its own digits without the leading 00 or +. None when there is no number."""
    if not isinstance(number, str) or not number.strip():
        return None
    local = normalize(number, country)
    if local:
        return local[1:]
    digits = _digits(number)
    if digits.startswith("00"):
        digits = digits[2:]
    return digits or None
