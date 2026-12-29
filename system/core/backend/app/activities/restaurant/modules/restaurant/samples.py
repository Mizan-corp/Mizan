"""The restaurant: the example menu, for framework/samples.py. Its dishes are sample products (inventory/samples.py)."""
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.framework.samples import Plan, Samples, Table, ids_of

GROUPS = "restaurant_option_groups"


async def plan(db: AsyncSession, tid: uuid.UUID, p: Plan) -> None:
    """An example's additions stay while a dish that stays offers them."""
    for group in await ids_of(db, "SELECT group_id FROM restaurant_dish_options WHERE tenant_id = :t AND NOT product_id = ANY(:gone)",
                              t=tid, gone=list(p.remove["products"])):
        p.hold(GROUPS, group)


SAMPLES = Samples(
    tables=(Table(GROUPS, column="group_id", parts=(("restaurant_options", "group_id"),), tagged=False),),
    # On the menu, out of it for today, made at the bar: that is the dish itself, not a use of its product or section.
    passive=("restaurant_dishes", "restaurant_dish_options", "restaurant_sold_out", "restaurant_station_items"),
    plan=plan,
)
