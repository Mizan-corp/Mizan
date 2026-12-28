"""The bars of a code (platform/printing/barcodes.py), read back by a scanner's library (zxing-cpp)."""
import random
import sys
from decimal import Decimal
from pathlib import Path

import zxingcpp
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.printing.barcodes import _128, encode, check_digit  # noqa: E402


def scan(code: str) -> list[str]:
    bars = encode(code)
    row = [0] * bars.quiet + [int(b) for b in bars.bits] + [0] * bars.quiet
    image = Image.new("L", (len(row), 1))
    image.putdata([0 if bar else 255 for bar in row])
    return [found.text for found in zxingcpp.read_barcodes(image.resize((len(row) * 2, 60), Image.Resampling.NEAREST))]


def test_every_kind_of_code_scans_back_as_it_is():
    kinds = {"6221001234567"[:12] + check_digit("622100123456"): "ean13", "96385074": "ean8",
             "1234567890": "code128", "12345678901": "code128", "SKU-7/a b~": "code128", "7": "code128",
             # A valid EAN-13 starting with 0, which many readers shorten to 12 digits; wrong check digits.
             "012345678901" + check_digit("012345678901"): "code128", "6221001234560": "code128", "96385070": "code128"}
    for code, kind in kinds.items():
        assert encode(code).kind == kind, code
        assert scan(code) == [code]


def test_every_symbol_scans():
    random.seed(7)
    letters = [chr(c) for c in range(33, 127)]
    random.shuffle(letters)
    codes = ["".join(letters[i:i + 8]) for i in range(0, len(letters), 8)]
    codes += ["".join(f"{n:02d}" for n in range(i, i + 5)) for i in range(0, 100, 5)]
    firsts = [f"{first}{random.randrange(10 ** 11):011d}" for first in range(1, 10) for _ in range(5)]
    codes += [c + check_digit(c) for c in firsts]
    assert [c for c in codes if scan(c) != [c]] == []
    assert len(_128) == 107 and all(sum(map(int, w)) == 11 for w in _128[:106])


def test_what_has_no_bars_and_what_does_not_fit():
    assert encode("") is None and encode("باركود") is None and encode("١٢٣") is None and encode("a\nb") is None
    ten, long = encode("1234567890"), encode("A-LONG-SUPPLIER-CODE-42")
    assert ten.module_mm(Decimal(38), Decimal(1)) == Decimal("0.25")
    assert ten.module_mm(Decimal(60), Decimal(1)) == Decimal("0.5")
    assert long.module_mm(Decimal(50), Decimal(1)) is None
