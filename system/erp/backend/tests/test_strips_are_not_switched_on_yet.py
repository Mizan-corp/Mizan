"""Nothing may make a product one that is also sold by a smaller unit (inventory/services/small_unit.py) before everything that reads
its stock knows. Until then its 17 strips are worth 17 boxes on every screen and report named here, and in the books.

Each part takes itself out of PARTS when it is done, and each place out of PLACES. With both empty the switch may be built."""
import re
from pathlib import Path

from app.activities.general.modules.inventory.models.stock import StockMovement
from main import app

SYSTEM = Path(__file__).resolve().parents[3]
APP = SYSTEM / "core/backend/app"
GENERAL = "activities/general/modules/"

PARTS = {"the cost of a strip", "a product changes over and back", "what reads a quantity", "the count", "the cart"}
# What multiplies a product's stock, or what left it, by the cost or the price of a box.
PLACES = {GENERAL + p for p in (
    "accounting/posting/inventory.py", "accounting/posting/sales.py", "accounting/services/gap.py", "accounting/services/opening.py",
    "accounting/services/reports.py",
    "inventory/exports.py", "inventory/routes/export.py", "inventory/services/stock.py", "inventory/stocktake/approval.py",
    "inventory/stocktake/overview.py", "inventory/transfers/overview.py", "reporting/routes/admin_overview.py", "reporting/routes/export.py",
    "purchases/pricing.py", "reporting/service.py", "sales/services/sales.py")}
SCREENS = {"activities/general/modules/inventory/InventoryPage.tsx"}
# A paper's own lines, each at its own price; the samples.
OWN = {GENERAL + p for p in ("inventory/samples.py", "purchases/printing.py", "purchases/service.py", "sales/seed.py")}

_QTY = r"\b(?:qty|quantity|sent|arrived|lost|back|difference|on_hand|counted|expected)\w*"
_PRICE = r"\b(?:avg_cost|cost_price|unit_cost|retail_price|wholesale_price)\b"
_WORTH = re.compile(rf"{_QTY}[^\n;=<>]{{0,60}}?\*[^\n;]{{0,60}}?{_PRICE}|{_PRICE}[^\n;]{{0,40}}?\*[^\n;]{{0,40}}?{_QTY}")
_NAMES = {"per_unit", "small_unit", "small_price"}
_NAME = rf"\b(?:{'|'.join(sorted(_NAMES))})"
_SWITCH = re.compile(rf"UPDATE products\b[^;]*?\bSET\b(?:(?!\bWHERE\b)[^;])*?{_NAME}\s*=|INSERT INTO products\s*\([^)]*{_NAME}|\.{_NAME[2:]}\s*=[^=]|\bProduct\([^)]*{_NAME}\s*=")


def _code():
    return {str(p.relative_to(APP)): p.read_text() for p in APP.rglob("*.py")}


def _asked(schemas: dict, node, seen: set) -> set:
    """Every field name a request may carry, through the schemas it names."""
    if isinstance(node, list):
        return set().union(*(_asked(schemas, x, seen) for x in node))
    if not isinstance(node, dict):
        return set()
    names = set(node.get("properties", {})) if isinstance(node.get("properties"), dict) else set()
    name = str(node.get("$ref", "")).rpartition("/")[2]
    if name and name not in seen:
        seen.add(name)
        names |= _asked(schemas, schemas[name], seen)
    return names.union(*(_asked(schemas, x, seen) for x in node.values()))


def test_every_place_that_prices_a_stock_is_named():
    found = {path for path, code in _code().items() if any(_WORTH.search(line) for line in code.split("\n"))}
    assert found - PLACES - OWN == set(), "it multiplies a stock by a box's cost or price: wrong for one kept in strips, so name it in PLACES"
    assert {p for p in PLACES | OWN if not (APP / p).is_file()} | {p for p in SCREENS if not (SYSTEM / "erp/frontend/src" / p).is_file()} == set(), "moved: name it where it is now"


def test_nothing_switches_it_on_while_a_place_is_left():
    if not (PARTS or PLACES or SCREENS):
        return
    assert [path for path, code in _code().items() if _SWITCH.search(code)] == []
    api = app.openapi()
    asked = {f"{method} {path}": _asked(api["components"]["schemas"], op.get("requestBody", {}), set())
             for path, ops in api["paths"].items() for method, op in ops.items()}
    assert "retail_price" in asked["post /products"] and "unit_price" in asked["post /sales"]  # it did read them, a sale's lines too
    assert {route: names & _NAMES for route, names in asked.items() if names & _NAMES} == {}


def test_a_movement_keeps_its_whole_cost_before_the_switch():
    """A strip of a box at 33.33 costs 0.3333 when the box holds 100, and a movement's `unit_cost` has two places: what is worked out from it
    again (an import undone, a sale cancelled, the opening entry) would be wrong, not late. So the amount the books took is kept beside it."""
    assert "the cost of a strip" in PARTS or "whole_cost" in StockMovement.__table__.c


def test_the_search_knows_a_switch_when_it_sees_one():
    for code in ("UPDATE products SET unit = 'علبة', small_unit = 'شريط', per_unit = 3 WHERE id = :p", "INSERT INTO products (id, name, per_unit) VALUES",
                 "product.per_unit = data.count", "Product(name=name, per_unit=3)"):
        assert _SWITCH.search(code), code
    for code in ("SELECT per_unit FROM products WHERE per_unit = 3", "UPDATE products SET avg_cost = 0 WHERE per_unit = 3", "if product.per_unit == 3:"):
        assert not _SWITCH.search(code), code
    assert _WORTH.search("SUM(b.qty * COALESCE(p.retail_price, 0))") and not _WORTH.search("SELECT qty, retail_price FROM products")
