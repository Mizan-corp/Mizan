"""How a quantity in a product's own unit is said in Arabic, and what of it can't be sold: «8 علب، و3 علب صلاحيتها منتهية».

The units' forms are app/catalog/units.json, which the screens read too (their words: lib/unitWords.ts, kept the same).
A unit that isn't there, or isn't counted, stays as the shop typed it: «8 كجم». «عدد» is no unit to say. `en`: the word, for one and
for more, of the units Mizan itself offers, on an English paper or screen.
"""
import json
from decimal import Decimal
from pathlib import Path

UNITS = json.loads((Path(__file__).resolve().parents[1] / "catalog" / "units.json").read_text(encoding="utf-8"))
# One (feminine, masculine), two, more.
_CANNOT = {"expired": ("صلاحيتها منتهية", "صلاحيته منتهية", "صلاحيتهم منتهية", "صلاحيتها منتهية"),
           "held": ("محجوزة", "محجوز", "محجوزين", "محجوزة"),
           "needs_date": tuple(f"{w} رقم تشغيلة وتاريخ صلاحية" for w in ("محتاجة", "محتاج", "محتاجين", "محتاجة"))}


def _form(n: Decimal, unit: str) -> int:
    """Which form `n` of the unit takes: 1, 2, 3 (to ten) or 11 (up, and whatever isn't counted in whole ones)."""
    if "two" not in UNITS.get(unit, {}) or n != int(n):
        return 11
    return int(n) if n in (1, 2) else 3 if 3 <= n % 100 <= 10 else 11


def stands_apart(unit: str) -> bool:
    """A unit the shop made up with a number in it is kept apart from the count: «30 × كرتونة 24», not «30 24 كرتونة»."""
    return unit not in UNITS and any(c.isdecimal() for c in unit)


def in_units(n: Decimal, unit: str, *, the: bool = False) -> str:
    """«علبة واحدة»، «علبتين»، «8 علب»، «11 علبة»; `the`: «العلبة»، «العلبتين»، «الـ8 علب»."""
    unit, form = unit.strip(), _form(n, unit.strip())
    if form == 1:
        return f"ال{unit}" if the else f"{unit} {'واحدة' if unit.endswith('ة') else 'واحد'}"
    if form == 2:
        return ("ال" if the else "") + UNITS[unit]["two"]
    word = "" if unit == "عدد" else f" × \u2068{unit}\u2069" if stands_apart(unit) else f" {UNITS[unit]['few'] if form == 3 else unit}"
    return f"{'الـ' if the else ''}{Decimal(str(n)).normalize():f}{word}"


def stock_words(left: Decimal, unit: str, cut: dict[str, Decimal]) -> str:
    """What a branch can sell of a product, and what it has beside that ({"expired": 3, "held": 0}) and can't."""
    none = left <= 0 and any(cut.values())
    apart = []
    for why, n in cut.items():
        if n:
            form = _form(n, unit.strip())
            say = _CANNOT[why][0 if form == 1 and unit.strip().endswith("ة") else 1 if form == 1 else 2 if form == 2 else 3]
            apart.append(f"{in_units(n, unit, the=none)} {say}")
    return "مفيش منه حاجة تتباع في الفرع ده: " + "، و".join(apart) if none else "، و".join([f"المتاح {in_units(max(left, Decimal(0)), unit)}", *apart])
