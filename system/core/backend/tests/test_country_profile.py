"""The workspace's country profile (E1-03, ADR-021 D14, ERP-GAPS G1).

One data file per country (`platform/settings/countries/<code>.json`), one `phone.normalize()` and
one `money.format()` that every site path uses: the checkout, visitor accounts, Help Desk requests
and the shop's prices read the workspace's profile instead of their own Egypt rules.
"""
import re
from decimal import Decimal

import pytest

from app.platform.settings import countries
from app.platform.settings.countries import money, phone

E164_MOBILE = "+201012345678"


# --- the profile ---------------------------------------------------------------------------------

def test_egypt_is_the_one_profile_and_the_default():
    assert countries.CODES == ("eg",)
    assert countries.DEFAULT == "eg"
    assert countries.profile(None)["code"] == "eg"
    assert countries.profile("EG")["code"] == "eg"


def test_an_unknown_country_is_refused():
    with pytest.raises(KeyError):
        countries.profile("zz")


def test_egypt_profile_holds_what_the_site_and_the_erp_read():
    eg = countries.profile("eg")
    assert eg["currency"]["code"] == "EGP" and eg["currency"]["symbol"] == {"ar": "ج.م", "en": "EGP"}
    assert eg["phone"]["country_code"] == "20" and eg["phone"]["national_length"] == 10
    assert eg["time_zone"] == "Africa/Cairo"
    assert eg["vat_percent"] == "14"
    assert eg["languages"] == ["ar", "en"]


def test_egypt_has_its_27_governorates_as_ids_with_both_names():
    regions = countries.profile("eg")["regions"]
    assert len(regions) == 27
    ids = [r["id"] for r in regions]
    assert len(set(ids)) == 27
    assert all(re.fullmatch(r"EG-[A-Z]{1,3}", i) for i in ids), ids  # ISO 3166-2:EG
    assert all(r["ar"].strip() and r["en"].strip() for r in regions)
    assert countries.region("eg", "EG-SUZ") == {"id": "EG-SUZ", "ar": "السويس", "en": "Suez"}
    assert countries.region("eg", "EG-XX") is None
    assert countries.region("eg", None) is None


def test_the_profile_a_caller_gets_cannot_change_the_file():
    countries.profile("eg")["regions"].clear()
    assert len(countries.profile("eg")["regions"]) == 27


# --- phone.normalize ---------------------------------------------------------------------------

@pytest.mark.parametrize("typed", [
    "01012345678", "+201012345678", "+20 101 234 5678", "00201012345678", "201012345678",
    "1012345678", " 0101-234-5678 ", "(010) 1234 5678",
    "٠١٠١٢٣٤٥٦٧٨",  # Arabic-Indic digits, as an Arabic keyboard types them
    "۰۱۰۱۲۳۴۵۶۷۸",  # Extended Arabic-Indic (Persian) digits
    "+٢٠١٠١٢٣٤٥٦٧٨",
])
def test_the_shapes_a_visitor_types_become_one_number(typed):
    assert phone.normalize(typed) == E164_MOBILE
    assert phone.normalize(typed, "eg") == E164_MOBILE


@pytest.mark.parametrize("prefix", ["10", "11", "12", "15"])
def test_every_egyptian_mobile_network(prefix):
    assert phone.normalize(f"0{prefix}12345678") == f"+20{prefix}12345678"


@pytest.mark.parametrize("bad", [
    "", "   ", "abc", "12345", "010123456789", "0101234567", None, 1012345678,
    "+447911123456",     # UK
    "00966512345678",    # Saudi Arabia
    "+971501234567",     # UAE
    "0223456789",        # a Cairo landline: the site's numbers are mobiles (WhatsApp, codes)
    "01312345678",       # no such network
    "+2001012345678",    # the trunk 0 after the country code
    "+20 10 1234 5678 9",
])
def test_anything_else_is_refused(bad):
    assert phone.normalize(bad) is None


def test_the_refusal_says_what_to_write_in_the_page_language():
    assert phone.invalid_message("ar") == "اكتب رقم موبايل مصري، زي 01012345678."
    assert phone.invalid_message("en") == "Enter an Egyptian mobile number, like 01012345678."
    assert phone.invalid_message("ar-EG", "eg") == phone.invalid_message("ar")
    assert phone.invalid_message(None) == phone.invalid_message("ar")


def test_whatsapp_digits():
    assert phone.wa_digits("01012345678") == "201012345678"
    assert phone.wa_digits("+20 101 234 5678") == "201012345678"
    # A number that is not a local mobile keeps its own digits (a shop may use another country's).
    assert phone.wa_digits("+966 51 234 5678") == "966512345678"
    assert phone.wa_digits("00447911123456") == "447911123456"
    assert phone.wa_digits("") is None and phone.wa_digits(None) is None


def test_the_site_wide_match_rule_uses_the_profile_length():
    from app.platform.site import phone_match

    assert phone_match.PHONE_TAIL_DIGITS == countries.profile("eg")["phone"]["national_length"]
    assert phone_match.phone_digits(phone.normalize("01012345678")) == "1012345678"


# --- money.format ------------------------------------------------------------------------------

@pytest.mark.parametrize("amount, lang, currency, text", [
    (Decimal("43200"), "ar", "EGP", "43,200 ج.م"),
    (Decimal("43200"), "en", "EGP", "43,200 EGP"),
    (Decimal("43200.00"), "ar-EG", "EGP", "43,200 ج.م"),
    ("1855.11", "en", "EGP", "1,855.11 EGP"),
    (Decimal("0.5"), "en", "EGP", "0.50 EGP"),
    (Decimal("10"), "ar", "USD", "10 دولار"),
    (Decimal("10"), "en", "SAR", "10 SAR"),
    (Decimal("10"), "ar", "SAR", "10 ر.س"),
    (Decimal("1234567.5"), "en", None, "1,234,567.50 EGP"),  # the profile's currency
])
def test_money_reads_the_way_the_page_writes_it(amount, lang, currency, text):
    assert money.format(amount, lang, currency) == text


def test_money_never_rounds_or_converts():
    with pytest.raises(ValueError):
        money.format(Decimal("1.005"), "en", "EGP")
    with pytest.raises(ValueError):
        money.format("abc", "en", "EGP")
    with pytest.raises(ValueError):
        money.format(Decimal("NaN"), "en", "EGP")


def test_the_shop_formatter_is_this_one():
    from app.framework.storefront_values import money_display, money_value

    for amount, lang in (("43200", "ar"), ("1855.11", "en"), ("0.5", "ar")):
        assert money_display(money_value(amount, "EGP"), lang) == money.format(Decimal(amount), lang, "EGP")


def test_the_site_currency_default_is_the_profile_currency():
    assert money.default_currency() == "EGP"
    assert money.default_currency("eg") == "EGP"
