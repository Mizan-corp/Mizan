"""«ابدأ بمنيو مثال»: a menu to look at and change. What isn't changed goes with the shop's other samples in one press."""
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models.product import Category, Product
from app.activities.restaurant.modules.restaurant import schemas
from app.activities.restaurant.modules.restaurant.models import RestaurantDish
from app.activities.restaurant.modules.restaurant.samples import GROUPS
from app.activities.restaurant.modules.restaurant.services import menu
from app.core.exceptions import ConflictError
from app.framework import samples
from app.platform.auth.models.user import User
from app.platform.tenancy.context import bound_tenant_id

D = Decimal
SIZES = {"كشري": [("صغير", "Small", D(45)), ("وسط", "Medium", D(60)), ("كبير", "Large", D(75))]}
EXTRAS = schemas.GroupIn(name="إضافات", name_en="Extras", pick="any", choices=[
    schemas.ChoiceIn(name="دقة زيادة", name_en="Extra garlic sauce", price=D(5)), schemas.ChoiceIn(name="شطة", name_en="Hot sauce"),
    schemas.ChoiceIn(name="من غير بصل", name_en="No onions")])
MENU = (
    (("أطباق", "Mains"), (("كشري", "Koshary", D(45)), ("مكرونة بشاميل", "Pasta béchamel", D(85)), ("ملوخية بالفراخ", "Molokhia with chicken", D(140)),
                          ("طاجن بامية", "Okra stew", D(130)), ("محشي ورق عنب", "Stuffed vine leaves", D(90)))),
    (("مشويات", "Grills"), (("كفتة", "Kofta", D(160)), ("شيش طاووق", "Shish tawook", D(150)), ("نص فرخة على الفحم", "Half a grilled chicken", D(145)),
                            ("كبدة مشوية", "Grilled liver", D(135)))),
    (("سلطات", "Salads"), (("سلطة خضرا", "Green salad", D(30)), ("طحينة", "Tahini", D(25)), ("بابا غنوج", "Baba ghanoush", D(35)))),
    (("مشروبات", "Drinks"), (("شاي", "Tea", D(20)), ("قهوة تركي", "Turkish coffee", D(35)), ("ليمون بالنعناع", "Lemon and mint", D(45)), ("مانجا", "Mango juice", D(60)))),
    (("حلو", "Desserts"), (("رز بلبن", "Rice pudding", D(40)), ("أم علي", "Om Ali", D(65)), ("مهلبية", "Mehalabia", D(40)), ("كنافة", "Kunafa", D(70)))),
)


async def start(db: AsyncSession, user: User) -> None:
    if await db.scalar(select(RestaurantDish.product_id).limit(1)):
        raise ConflictError("المنيو فيه أصناف. المثال بيتحط على منيو فاضي.")
    tid = bound_tenant_id()
    own = set(await db.scalars(select(Category.id)))
    group = await menu.write_group(db, EXTRAS)
    dishes: list[Product] = []
    for (section, _), items in MENU:
        for name, name_en, price in items:
            product = await menu.new_dish(db, user, schemas.DishNew(name=name, price=price, section=section), len(dishes) + 1)
            product.name_en, product.is_demo = name_en, True
            await db.flush()
            await menu.offer(db, product.id, [g for g in (
                await menu.write_sizes(db, product.id, [schemas.SizeIn(name=n, name_en=en, price=p) for n, en, p in SIZES.get(name, ())], price),
                group if name in SIZES else None) if g])
            dishes.append(product)
    sections = [c for c in await db.scalars(select(Category).where(Category.id.in_({p.category_id for p in dishes}))) if c.id not in own]
    english = dict(section for section, _ in MENU)
    for c in sections:
        c.name_en, c.is_demo = english[c.name], True
    await samples.mark(db, tid, "products", [p.id for p in dishes])
    await samples.mark(db, tid, "categories", [c.id for c in sections])
    await samples.mark(db, tid, GROUPS, [group])
    await db.commit()
