"""One phone-matching rule for the whole site surface.

Orders record the phone exactly as the visitor typed it; accounts record it in
E.164. The same person has to resolve the same way everywhere, or the merchant's
customers panel and the visitor's own order history disagree about who placed
what: the panel would count an order the visitor cannot see, or hide one they
can. So both sides use this module and nothing else.

The rule: keep the digits, and compare the last ten of them. That drops the
country code and any formatting, so 01012345678, +201012345678 and
00201012345678 all resolve to the same ten digits. Ten rather than nine because
the subscriber part of an Egyptian mobile is ten digits: nine would collide two
different numbers that differ in the leading digit of the subscriber part.
"""
from __future__ import annotations

from sqlalchemy import func

from app.platform.settings.countries import profile

# The national number's length in the workspace's country profile (E1-03); Egypt is the one country.
PHONE_TAIL_DIGITS = profile()["phone"]["national_length"]


def phone_digits(value: str | None) -> str:
    """The digits a match is made on, or "" when the number is too short to match."""
    digits = "".join(ch for ch in (value or "") if ch.isdigit())
    return digits[-PHONE_TAIL_DIGITS:] if len(digits) >= PHONE_TAIL_DIGITS else ""


def phone_tail_sql(column: str) -> str:
    """The same rule as SQL text, for raw queries: phone_tail_sql("customer_phone")."""
    return (f"right(regexp_replace({column}, '[^0-9]', '', 'g'), "
            f"{PHONE_TAIL_DIGITS})")


def phone_tail_expr(column):
    """The same rule as a SQLAlchemy expression, for ORM queries."""
    return func.right(func.regexp_replace(column, r"[^0-9]", "", "g"), PHONE_TAIL_DIGITS)
