"""The one phone rule (ADR-021 D14): what a visitor types becomes one number, or is refused.

`normalize("010 1234 5678")`, `normalize("+2010…")` and `normalize("002010…")` all give
"+201012345678" (E.164) for an Egyptian workspace; Arabic-Indic digits count as digits. The site
takes mobile numbers only: they are what a shop calls, sends a code to and reaches on WhatsApp. A
number from another country, a landline or a made-up network is refused, and `invalid_message()`
says what to write instead, in the page's language.
"""
from __future__ import annotations

import re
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


def callable_number(raw: object, country: str | None = None) -> str | None:
    """A number the team writes down for someone in front of them, or None when nobody could call it: it has letters, or
    too few or too many digits, or is a mobile of the country with a digit missing. Unlike the site's rule, a landline and
    a number from abroad are fine. A mobile of the country comes back as it is dialled there ("01012345678"), any other
    as its digits, with + when it had a country code."""
    if not isinstance(raw, str) or not _PHONE.fullmatch(raw.strip()):
        return None
    rules = _read(country)["phone"]
    cc, trunk = rules["country_code"], rules["trunk_prefix"]
    if mobile := normalize(raw, country):
        return trunk + mobile[1 + len(cc):]
    digits = _digits(raw)
    abroad = raw.strip().startswith("+") or digits.startswith("00")
    if abroad:
        digits = digits.removeprefix("00")
    national = digits.removeprefix(cc if abroad else trunk)
    if (not abroad or digits.startswith(cc)) and any(national.startswith(p) for p in rules["mobile_prefixes"]):
        return None
    if not (8 if abroad else 7) <= len(digits) <= 15:
        return None
    return f"+{digits}" if abroad else digits


# What a phone may be written with: digits, an opening +, and what people put between them.
_PHONE = re.compile(r"\+?[\d\s().\-]+")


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
    return _in(lang, _read(country)["phone"]["invalid"])


def _in(lang: str | None, copy: dict) -> str:
    return copy["en"] if str(lang or "ar").split("-")[0] == "en" else copy["ar"]


def uncallable(country: str | None = None) -> dict[str, str]:
    """Why `callable_number` refused one and what to write, in both languages."""
    return dict(_read(country)["phone"]["uncallable"])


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
