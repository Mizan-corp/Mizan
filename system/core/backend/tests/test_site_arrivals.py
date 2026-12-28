"""What the shop is told of a new order, message or service request (platform/site/arrivals.py), offline.
The real routes and database are in the website's test_site_arrivals_pg.py; the menu's counts in the ERP's
test_site_arrivals_db.py."""
import re
import sys
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site.arrivals import KINDS, words  # noqa: E402

ARABIC = re.compile(r"[\u0600-\u06FF]")
RECORDS = {
    "order": SimpleNamespace(customer_name="Mona Ali", order_number="ORD-1", total_amount=Decimal("1265.50")),
    "message": SimpleNamespace(payload={"name": "", "email": "", "message": "Open\non  Friday? " + "x" * 300}),
    "request": SimpleNamespace(name="Karim", service_name="Laptop repair", reference="ENQ-1"),
}


def test_every_kind_is_told_in_both_languages():
    assert set(RECORDS) == set(KINDS)
    for kind, record in RECORDS.items():
        for ar, en in words(kind, record, "EG"):
            assert ARABIC.search(ar) and en and not ARABIC.search(en), (kind, ar, en)
    assert words("order", RECORDS["order"], "EG")[1] == (
        "من \u2068Mona Ali\u2069، بإجمالي \u20681,265.50 ج.م\u2069. افتحه وأكّده مع العميل.",
        "From \u2068Mona Ali\u2069, \u20681,265.50 EGP\u2069 in total. Open it and confirm it with the customer.")
    _, (ar, en) = words("message", RECORDS["message"], "EG")
    assert ar.startswith("من زائر: \u2068Open on Friday? x") and en.startswith("From a visitor: \u2068Open on Friday? x")
    assert en.endswith("…\u2069") and "\n" not in en and len(en) < 200


def test_what_a_visitor_typed_stays_whole_in_its_own_direction():
    """An Arabic name in the English text pulled the amount after it to its other side: «From 377 ,أحمد EGP»."""
    typed = "أحمد\u202e علي\u2069"  # with marks of direction of their own, which would reach past the name
    order = SimpleNamespace(customer_name=typed, order_number="ORD-1", total_amount=Decimal("377"))
    message = SimpleNamespace(payload={"name": typed, "email": "", "message": "مواعيدكم؟"})
    request = SimpleNamespace(name=typed, service_name="صيانة", reference="ENQ-1")
    said = {kind: words(kind, record, "EG") for kind, record in (("order", order), ("message", message), ("request", request))}
    for title, body in said.values():
        for text in (*title, *body):
            assert text.count("\u2068") == text.count("\u2069") and "\u202e" not in text
        assert all("\u2068أحمد علي\u2069" in text for text in body)
    assert said["order"][0][1] == "New website order (\u2068ORD-1\u2069)"
    assert said["message"][1][1] == "From \u2068أحمد علي\u2069: \u2068مواعيدكم؟\u2069"
