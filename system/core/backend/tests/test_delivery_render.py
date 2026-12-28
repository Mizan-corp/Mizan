"""The checkout's delivery choices (ADR-020 P2-D4): one radio per active zone with what it costs
for this cart, pickup, and the delivery refusals the checkout route sends back."""
import os
import sys
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from decimal import Decimal  # noqa: E402
from html import unescape  # noqa: E402

from app.platform.site import render  # noqa: E402
from app.platform.site.delivery import delivery_charge, zone_fee  # noqa: E402

META = {"canonical": "", "titles": {"ar": "إتمام الطلب", "en": "Checkout"}, "languages": ["ar", "en"], "default_language": "ar"}
TREE = {"id": "n_root000001", "type": "section", "settings": {"desktop": {}}, "content": {}, "children": [
    {"id": "n_row0000001", "type": "columns", "settings": {"desktop": {"columns": 1}}, "content": {}, "children": [
        {"id": "n_col0000001", "type": "column", "settings": {"desktop": {}}, "content": {}, "children": [
            {"id": "n_chk0000001", "type": "checkout", "settings": {"desktop": {}}, "content": {"ar": {}, "en": {}}}]}]}]}
ZONE = {"id": "11111111-1111-4111-8111-111111111111", "name": "السويس", "name_en": "Suez", "fee": "50.00",
        "free_above": "1000.00", "active": True, "position": 1, "charge": "50.00"}
FREE = {**ZONE, "id": "22222222-2222-4222-8222-222222222222", "name": "الأربعين", "name_en": None, "charge": "0.00"}


def checkout(lang="ar", **delivery):
    data = {"post_base": "/cart/s/checkout/checkout",
            "delivery": {"zones": [ZONE, FREE], "pickup": {"enabled": True, "address": "شارع الجيش", "address_en": "El Geish St"},
                         "subtotal": "800.00", "currency": "EGP", "has_lines": True, **delivery}}
    return render.render_document(TREE, META, lang=lang, checkout=data)


def test_each_zone_says_its_fee_for_this_cart_and_pickup_is_offered():
    html = checkout()
    fieldset = html.split('<fieldset class="mz-form-field mz-delivery">')[1].split("</fieldset>")[0]
    assert fieldset.count('type="radio"') == 3 and fieldset.count(" checked") == 1
    assert 'value="zone:11111111-1111-4111-8111-111111111111"' in fieldset and "50 ج.م" in fieldset
    assert "مجاني للطلبات من 1,000 ج.م" in fieldset
    assert "التوصيل مجاني" in fieldset   # the second zone costs nothing for this cart
    assert 'value="pickup"' in fieldset and "شارع الجيش" in fieldset
    # The choice comes before the address it decides, and the page carries the choice's styles.
    assert html.index("mz-delivery") < html.index('name="address"')
    assert ".mz-delivery-option{" in html


def test_english_names_and_amounts():
    html = checkout("en")
    assert ">Suez<" in html and "50 EGP" in html and "Pickup at the shop" in html and "El Geish St" in html
    assert ">الأربعين<" in html   # a zone with no English name keeps its own


def test_with_no_zone_and_no_pickup_the_customer_reads_that_delivery_is_agreed():
    """It said nothing here and «مجاني» once ordered: a promise the shop never made."""
    for lang, words in (("ar", "هنتفق معاك على التوصيل ومصاريفه بعد الطلب."), ("en", "We'll agree delivery and its cost with you after you order.")):
        html = render.render_document(TREE, META, lang=lang, checkout={"post_base": "/cart/s/checkout/checkout"})
        assert "mz-delivery" not in html
        assert unescape(html).count(words) == 1 and "مجاني" not in html
        assert words not in unescape(checkout(lang))
    assert "هنتفق معاك" not in render.render_document(TREE, META, lang="ar")   # the Studio's sample


def test_the_delivery_refusals_answer_on_the_checkout_form():
    for code, words in (("zone", "اختار هتستلم إزاي"), ("address", "اكتب العنوان")):
        html = render.render_document(TREE, META, lang="ar", cart={"error": code},
                                      checkout={"post_base": "/cart/s/checkout/checkout"})
        assert words in html


def test_the_server_prices_the_choice():
    options = {"zones": [ZONE], "pickup": None}
    assert zone_fee(ZONE, Decimal("999.99")) == Decimal("50.00")
    assert zone_fee(ZONE, Decimal("1000")) == Decimal("0")
    charge = delivery_charge(options, "zone:" + ZONE["id"], Decimal("100"))
    assert (charge["type"], charge["zone_name"], charge["fee"]) == ("delivery", "السويس", Decimal("50.00"))
    assert delivery_charge(options, "pickup", Decimal("100")) is None     # pickup is off
    assert delivery_charge(options, "zone:nope", Decimal("100")) is None
    assert delivery_charge(None, None, Decimal("100"))["fee"] == Decimal("0")
