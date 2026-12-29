"""The one money writer (ADR-021 D14): an amount the way a page writes it.

Thousands grouped, a whole amount without ".00", the currency after it: named the country's way on
an Arabic page ("43,200 ج.م") and by its code on an English one ("43,200 EGP"). It never rounds or
converts: an amount with more than two decimals, or that is not a number, is a ValueError.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from . import CODES, _read

# Arabic names of currencies no profile here holds yet; a country's own file wins over these.
_ARABIC_NAMES = {"SAR": "ر.س", "AED": "د.إ", "KWD": "د.ك", "QAR": "ر.ق", "BHD": "د.ب", "OMR": "ر.ع",
                 "JOD": "د.أ", "USD": "دولار", "EUR": "يورو", "GBP": "جنيه إسترليني"}


def default_currency(country: str | None = None) -> str:
    """The currency a workspace of this country sells in unless it says otherwise."""
    return _read(country)["currency"]["code"]


def symbol(currency: str, lang: str | None = "ar") -> str:
    """What a page in `lang` calls this currency: «ج.م», "EGP"."""
    lang = "en" if str(lang or "ar").split("-")[0] != "ar" else "ar"
    for code in CODES:
        own = _read(code)["currency"]
        if own["code"] == currency:
            return own["symbol"].get(lang, currency)
    return _ARABIC_NAMES.get(currency, currency) if lang == "ar" else currency


def exact(amount) -> str | None:
    """`amount` the way an API sends money: its decimal text with two places ("265.00"), None for
    none. JSON numbers lost it (265.0, 265.5; sf5). Never rounds: more places than two is a
    ValueError unless they are zeros."""
    if amount is None:
        return None
    try:
        value = amount if isinstance(amount, Decimal) else Decimal(str(amount))
        cents = value.quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        raise ValueError(f"not an amount: {amount!r}") from None
    if cents != value:
        raise ValueError(f"not an amount in cents: {amount!r}")
    return f"{cents:.2f}"


def format(amount, lang: str | None = "ar", currency: str | None = None, country: str | None = None) -> str:  # noqa: A001
    """`amount` (a Decimal or its text) in `currency` (the country's own when None), for a page in
    `lang`."""
    try:
        value = amount if isinstance(amount, Decimal) else Decimal(str(amount))
    except (InvalidOperation, ValueError):
        raise ValueError(f"not an amount: {amount!r}") from None
    if not value.is_finite() or value.as_tuple().exponent < -2:
        raise ValueError(f"not an amount in cents: {amount!r}")
    text = f"{value:,.2f}"
    if text.endswith(".00"):
        text = text[:-3]
    code = (currency or default_currency(country)).upper()
    return f"{text} {symbol(code, lang)}"
