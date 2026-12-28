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
        "من Mona Ali، بإجمالي 1,265.50 ج.م. افتحه وأكّده مع العميل.",
        "From Mona Ali, 1,265.50 EGP in total. Open it and confirm it with the customer.")
    _, (ar, en) = words("message", RECORDS["message"], "EG")
    assert ar.startswith("من زائر: Open on Friday? x") and en.startswith("From a visitor: Open on Friday? x")
    assert en.endswith("…") and "\n" not in en and len(en) < 200
