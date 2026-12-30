"""The e-receipt made of a sale or a return (ETA slice R3), without a database or the internet.

The UUIDs in SAID are what the authority's own toolkit (3.1.3) answered for the same documents. To ask it again:

    docker run --rm -p 8099:80 --tmpfs /_data egyptiantaxauthority/integrationtoolkit.api:3.1.3
    ETA_TOOLKIT=http://127.0.0.1:8099 pytest tests/test_eta_receipt.py
"""
import json
import os
import random
import urllib.request
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal as D

import pytest

from app.integrations.eta_einvoice.receipt import Document, Line, Seller, make, problems, qr
from app.platform.settings.vat import TAX_RATES, allocate, line_tax, money

SHOP = Seller("674859545", "متجر النور", "4741", "0", "القاهرة", "مدينة نصر", "شارع عباس العقاد", "12", "MZ-TILL-1")
AT = datetime(2026, 12, 28, 6, 0, 32, tzinfo=UTC)


def line(price, qty="1", *, off="0", code="standard", inclusive=True, registered=True, name="شاي العروسة ٢٥٠ جم", **more) -> Line:
    """A line as a sale stores it: the discount taken off, then the VAT worked out by platform/settings/vat.py."""
    priced = money(D(qty) * D(price))
    t = line_tax(priced - D(off), code, registered, inclusive)
    return replace(Line("SKU-1", name, "GS1", "10000051", "EA", D(qty), priced, t.net, t.tax, t.tax_code, t.tax_rate), **more)


def sale(*lines, **more) -> Document:
    return replace(Document("INV-1", AT, SHOP, list(lines)), **more)


CASES = {
    "one line": sale(line("300.00")),
    "a fraction, a discount, two rates": sale(line("45.00", "1.250"), line("1299.00", "2", off="100"), line("20", "3", code="exempt"), line("9.5", code="zero")),
    "prices before VAT": sale(line("100", "3", inclusive=False), prices_include_vat=False),
    "a shop without VAT": sale(line("75.5", "2", registered=False)),
    "a name with quotes and a slash": sale(line("9000", name='Screen 15.6" \\ IPS\n🖥️')),
    "second on its till, by card": sale(line("60"), previous_uuid="ab" * 32, payment="card"),
    "in place of a refused one": sale(line("60"), previous_uuid="ab" * 32, corrects_uuid="ef" * 32),
    "a big one, with its buyer": sale(line("150000"), buyer_name="منى أحمد", buyer_id="29001011234567"),
    "a return": sale(line("45.00", "0.250", unit_price=D("39.47368")), number="RET-1", returns_uuid="cd" * 32),
    "a return of something sold before joining": sale(line("60"), number="RET-2", returns_sale_of=AT - timedelta(days=20)),
}
SAID = {
    "one line": "431aabe6aa6021317e87fb4e7ca3bfac690f230197bd5ed158a858c7558fe7d4",
    "a fraction, a discount, two rates": "cd9ee66e0ac382100c1a645dd80a6007201c098a1e9bd4d94c605c5292eada05",
    "prices before VAT": "029222e8bda09da2262eb6af81a15740a8a0338ca5f07f300a13dd3ab6a4c9e8",
    "a shop without VAT": "67787f00536747ab626917fcbd9335d493c40881a2353ca379c47edeffc6d44c",
    "a name with quotes and a slash": "ab7693e81ca2e440cb3bd44e3d8c325ed39781f2b67e795ee9bc3c0f9c55fd63",
    "second on its till, by card": "cadbd46b50381b73148a267eecc8b94964c9f5ffba58a7ed46f78122ef885e4f",
    "in place of a refused one": "deaf1d645722f76402c66b142b45fc2fcb091c1118a38e6fcc41e43e2d06026c",
    "a big one, with its buyer": "d139b73e60fd23cf0f2236cdf8749fa9e6ec087c7c1f09a30804c386794c7b4d",
    "a return": "a510aa0e0bbb20e68b7ad1e16cfe111d3f6d082862ebd227f0ba539a7a50a1b5",
    "a return of something sold before joining": "695521e77869a310b2cb4fdf91903dda5f49d8144f09d03c01b2e8a66bb98e8a",
}


def _toolkit(path: str, body: str) -> dict:
    ask = urllib.request.Request(f"{os.environ['ETA_TOOLKIT']}/api/v1/toolkit/{path}", body.encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(ask, timeout=60) as r:
        return json.load(r)


@pytest.mark.parametrize("name", CASES)
def test_the_uuid_is_the_one_the_authority_works_out(name):
    made = make(CASES[name])
    said, link = SAID[name], f"https://preprod.invoicing.eta.gov.eg/receipts/search/{SAID[name]}/share/2026-12-28T06:00:32Z#Total:{made.total},IssuerRIN:674859545"
    if os.environ.get("ETA_TOOLKIT"):
        said = _toolkit("uuid", made.body.replace(f'"uuid":"{made.uuid}"', '"uuid":""'))["uuid"]
        link = _toolkit("qrcode", made.body)["qrCode"]
    assert (made.uuid, qr(made, SHOP.tax_number, "preprod")) == (said, link)
    assert json.loads(made.body)["header"]["uuid"] == made.uuid


def _body(doc: Document) -> dict:
    return json.loads(make(doc).body, parse_float=D, parse_int=D)


def test_a_line_says_its_price_before_vat_and_its_real_discount():
    [plain, off] = _body(sale(line("45"), line("1299", "2", off="100")))["itemData"]
    assert (plain["unitPrice"], plain["netSale"], plain["taxableItems"][0]["amount"], plain["total"]) == (D("39.47368"), D("39.47"), D("5.53"), 45)
    assert "commercialDiscountData" not in plain  # 0.00368 of rounding isn't a discount
    assert off["totalSale"] - off["commercialDiscountData"][0]["amount"] == off["netSale"] == D("2191.23")


def test_a_return_names_its_sale_and_keeps_its_unit_price():
    said = _body(CASES["a return"])
    assert (said["documentType"]["receiptType"], said["header"]["referenceUUID"], said["header"]["receiptNumber"]) == ("r", "cd" * 32, "RET-1")
    assert said["itemData"][0]["unitPrice"] == D("39.47368")
    assert "referenceUUID" not in _body(CASES["one line"])["header"]


def test_a_return_of_something_sold_before_joining_says_when():
    said = _body(CASES["a return of something sold before joining"])
    assert said["documentType"]["receiptType"] == "RWR"
    assert (said["header"]["documentUseReason"], said["header"]["salesIssuedDateTime"]) == ("B", "2026-12-08T06:00:32Z")


def test_the_time_is_said_in_utc():
    cairo = sale(line("300.00"), at=datetime(2026, 12, 28, 8, 0, 32, tzinfo=timezone(timedelta(hours=2))))
    assert make(cairo) == make(CASES["one line"])


def test_no_field_is_sent_empty_of_a_value():
    for doc in CASES.values():
        assert "null" not in make(doc).body


def test_a_national_id_that_isnt_one_is_left_out():
    assert _body(sale(line("60"), buyer_name="منى", buyer_id="123"))["buyer"] == {"type": "P", "name": "منى"}


@pytest.mark.parametrize("why, doc", {
    "no_lines": sale(),
    "no_code": sale(line("60", code_type=None)),
    "no_unit": sale(line("60", unit=None)),
    "not_positive": sale(line("60", "-1")),
    "too_many_lines": sale(*[line("1")] * 301),
    "no_buyer": sale(line("150000"), buyer_name="منى", buyer_id="2900101123456"),
    "does_not_add_up": sale(line("60", tax=D("12"))),
}.items())
def test_what_the_authority_would_refuse_isnt_made(why, doc):
    assert problems(doc) == [why]
    with pytest.raises(ValueError, match=why):
        make(doc)


def test_any_sale_mizan_stores_passes_the_authoritys_equations():
    """Whatever the quantities, prices, rates and discounts, up to the 300 lines a receipt can hold."""
    pick = random.Random(7)
    for _ in range(1500):
        inclusive = pick.random() < .6
        rows = []
        for _ in range(pick.choice([1, 2, 3, 12, 60] if pick.random() < .99 else [300])):
            qty = D(pick.choice([1, 2, 3, 7, 12, 250])) if pick.random() < .7 else D(pick.randint(1, 20000)) / 1000
            price = D(pick.randint(25, 5_000_000 if pick.random() < .1 else 90_000)) / 100
            off = money(money(qty * price) * pick.choice([0, 0, 0, 5, 33, 100]) / 100)
            rows.append((qty, price, off, pick.choice([*TAX_RATES])))
        after = [money(q * p) - o for q, p, o, _ in rows]
        shares = allocate(after, sum(after) * pick.choice([0, 0, 7]) / 100)
        doc = sale(*[line(p, q, off=o + share, code=code, inclusive=inclusive) for (q, p, o, code), share in zip(rows, shares, strict=True)],
                   prices_include_vat=inclusive, buyer_name="منى أحمد", buyer_id="29001011234567")
        assert problems(doc) == []
        said = _body(doc)
        assert said["totalSales"] - said.get("totalCommercialDiscount", 0) == said["netAmount"]
        assert said["totalAmount"] == sum(x.net + x.tax for x in doc.lines)
