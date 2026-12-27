"""Which language a customer wrote in, from their own words."""
from __future__ import annotations


def customer_lang(*texts: str | None) -> str | None:
    """The language the customer wrote in: Arabic or English letters, whichever there are more of.
    Orders, requests, messages and repair tickets record no page language, so their own words decide;
    None when they hold no letters at all (the caller then uses its own first language)."""
    arabic = latin = 0
    for text in texts:
        for ch in text or "":
            if "\u0600" <= ch <= "\u06ff":
                arabic += 1
            elif ch.isascii() and ch.isalpha():
                latin += 1
    if not arabic and not latin:
        return None
    return "ar" if arabic >= latin else "en"
