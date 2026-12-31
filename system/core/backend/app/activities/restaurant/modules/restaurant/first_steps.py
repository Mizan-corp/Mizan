"""A new restaurant's first steps on the home screen, for platform/tenancy/first_steps.py. Its screens' words are in the module's index.ts."""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models import Product
from app.activities.restaurant.modules.restaurant.models import RestaurantDish, RestaurantHallTable, RestaurantOrder, RestaurantOrderLine, RestaurantStation
from app.activities.restaurant.modules.restaurant.services.paper import ON_PAPER
from app.framework import features
from app.platform.printing.papers import working
from app.platform.tenancy.first_steps import FirstSteps


async def steps(db: AsyncSession) -> list[tuple[str, bool]]:
    async def any_of(query) -> bool:
        return await db.scalar(query.limit(1)) is not None

    tables = (await features.of_workspace(db)).anywhere("restaurant.tables")
    out = [("menu", await any_of(select(RestaurantDish.product_id).join(Product, Product.id == RestaurantDish.product_id)
                                 .where(Product.is_active, Product.is_demo.is_(False), Product.retail_price > 0)))]
    if tables:
        out.append(("tables", await any_of(select(RestaurantHallTable.id).where(RestaurantHallTable.archived.is_(False)))))
    ready = (await db.execute(select(RestaurantStation.id, RestaurantStation.how).where(RestaurantStation.archived.is_(False), RestaurantStation.how.is_not(None)))).all()
    prints = {f"restaurant.{s.id}" for s in ready if s.how in ON_PAPER}
    # Chosen paper is half of it: somebody has to have seen one come out there.
    out.append(("paper", False) if prints - await working(db, prints) else ("kitchen", bool(ready)))
    ordered = await any_of(select(RestaurantOrder.id).join(RestaurantOrderLine, RestaurantOrderLine.order_id == RestaurantOrder.id).where(RestaurantOrderLine.state != "cancelled"))
    return [*out, ("order" if tables else "takeaway", ordered)]


# A dish is written in the menu and sold from the hall, so the shop's own steps would send him to the wrong places.
FIRST_STEPS = FirstSteps(steps, instead_of=("product", "printer", "sale", "website"))
