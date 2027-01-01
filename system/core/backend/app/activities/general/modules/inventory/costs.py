"""Who sees what goods cost (INV-8), in one place. A field of an answer that holds a cost is a `Cost`: whoever asks is sent
null without the right, whichever route answers, a new one too. An answer written by hand asks `sees_costs`.
tests/test_costs_only_for_who_may.py calls every route as a cashier and looks for one that got through."""
from decimal import Decimal
from typing import Annotated

from pydantic import PlainSerializer

from app.platform.permissions.access import asking, can

COST_PERMISSIONS = ("inventory", "purchases", "reports")


def sees_costs(user) -> bool:
    return user is not None and can(user, *COST_PERMISSIONS)


Cost = Annotated[Decimal | None, PlainSerializer(lambda cost: cost if sees_costs(asking.get()) else None, return_type=Decimal | None)]
