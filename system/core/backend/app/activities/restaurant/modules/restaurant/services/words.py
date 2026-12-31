"""What an order is called, and what goes under a dish, on the restaurant's papers."""
from collections.abc import Iterable
from typing import Protocol

from app.activities.restaurant.modules.restaurant.models import RestaurantHallTable, RestaurantOrder

_WORDS = {"ar": {"table": "ترابيزة {}", "takeaway": "تيك أواي {}", "between": "، "},
          "en": {"table": "Table {}", "takeaway": "Takeaway {}", "between": ", "}}


class Named(Protocol):
    name: str
    name_en: str | None


def named(x: Named, lang: str) -> str:
    """Its name in that language, or the one it has."""
    return (x.name_en if lang == "en" else None) or x.name


def title(order: RestaurantOrder, table: RestaurantHallTable | None, lang: str) -> str:
    return _WORDS[lang]["table"].format(table.name) if table else _WORDS[lang]["takeaway"].format(order.number)


def joined(said: Iterable[str | None], lang: str) -> str:
    return _WORDS[lang]["between"].join(x for x in said if x)
