"""The menu: a dish is a product, so its name, price and section are changed where every product's are."""
import uuid
from collections.abc import Sequence
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models.product import Category, Product
from app.activities.general.modules.inventory.schemas.product import ProductCreate, ProductUpdate
from app.activities.general.modules.inventory.services import products
from app.activities.general.modules.inventory.services.catalog import find_or_create_category
from app.activities.general.modules.inventory.services.stock import SERVICE
from app.activities.restaurant.modules.restaurant import schemas
from app.activities.restaurant.modules.restaurant.models import (
    RestaurantDish, RestaurantDishOption, RestaurantOption, RestaurantOptionGroup, RestaurantOrder, RestaurantOrderLine, RestaurantSoldOut,
    RestaurantStationItem,
)
from app.activities.restaurant.modules.restaurant.services.branch import branch
from app.activities.restaurant.modules.restaurant.services.in_use import option_in_use
from app.activities.restaurant.modules.restaurant.services.stations import set_dish_station
from app.core.exceptions import ConflictError, NotFoundError
from app.platform.audit.service import log as audit_log
from app.platform.auth.models.user import User
from app.platform.tenancy import clock
from app.platform.tenancy.context import bound_tenant_id

NO_DISH, NO_GROUP = "الصنف ده مش في المنيو.", "المجموعة دي مش موجودة. افتح الصفحة تاني."


# ── Reading it ──────────────────────────────────────────────────────────────────────────────────

async def _most_sent(db: AsyncSession, branch_id: uuid.UUID) -> Sequence[uuid.UUID]:
    return (await db.scalars(select(RestaurantOrderLine.product_id).join(RestaurantOrder, RestaurantOrder.id == RestaurantOrderLine.order_id)
                             .where(RestaurantOrder.branch_id == branch_id, RestaurantOrder.day >= clock.today() - timedelta(days=30), RestaurantOrderLine.state != "cancelled")
                             .group_by(RestaurantOrderLine.product_id).order_by(func.sum(RestaurantOrderLine.qty).desc(), RestaurantOrderLine.product_id).limit(20))).all()


async def menu(db: AsyncSession, user: User, branch_id: uuid.UUID) -> schemas.MenuOut:
    """The company's menu, with what ran out and who makes what in this branch."""
    await branch(db, user, branch_id)
    rows = (await db.execute(select(Product, RestaurantDish.position).join(RestaurantDish, RestaurantDish.product_id == Product.id)
                             .where(Product.is_active).order_by(RestaurantDish.position, Product.name))).all()
    links = (await db.scalars(select(RestaurantDishOption).order_by(RestaurantDishOption.position))).all()
    groups = {g.id: g for g in await db.scalars(select(RestaurantOptionGroup).order_by(RestaurantOptionGroup.name))}
    choices: dict[uuid.UUID, list[RestaurantOption]] = {}
    for option in await db.scalars(select(RestaurantOption).where(RestaurantOption.archived.is_(False)).order_by(RestaurantOption.position)):
        choices.setdefault(option.group_id, []).append(option)
    out = set(await db.scalars(select(RestaurantSoldOut.product_id).where(RestaurantSoldOut.branch_id == branch_id)))
    made_at = dict((await db.execute(select(RestaurantStationItem.product_id, RestaurantStationItem.station_id)
                                     .where(RestaurantStationItem.branch_id == branch_id, RestaurantStationItem.product_id.is_not(None)))).all())
    on: dict[uuid.UUID, list[uuid.UUID]] = {}
    for link in links:
        on.setdefault(link.product_id, []).append(link.group_id)
    listed = {p.id for p, _ in rows}

    def dish(p: Product) -> schemas.DishOut:
        sizes = next((choices.get(g, []) for g in on.get(p.id, []) if groups[g].sizes), [])
        return schemas.DishOut(
            id=p.id, name=p.name, name_en=p.name_en, section_id=p.category_id, price=p.retail_price if p.retail_price > 0 else None,
            made_here=p.kind == SERVICE, sizes=[schemas.ChoiceOut(id=s.id, name=s.name, name_en=s.name_en, price=p.retail_price + s.price) for s in sizes],
            groups=[g for g in on.get(p.id, []) if not groups[g].sizes], sold_out=p.id in out, station_id=made_at.get(p.id),
            image_url=p.image_url, is_demo=p.is_demo)

    sections = await db.scalars(select(Category).where(Category.id.in_({p.category_id for p, _ in rows if p.category_id})).order_by(Category.name))
    return schemas.MenuOut(
        sections=[schemas.SectionOut(id=c.id, name=c.name, name_en=c.name_en) for c in sections],
        dishes=[dish(p) for p, _ in rows],
        top=[p for p in await _most_sent(db, branch_id) if p in listed][:12],
        groups=[schemas.GroupOut(id=g.id, name=g.name, name_en=g.name_en, pick="one" if g.at_most == 1 and g.at_least else "any",
                                 choices=[schemas.ChoiceOut(id=c.id, name=c.name, name_en=c.name_en, price=c.price) for c in choices.get(g.id, [])],
                                 dishes=[link.product_id for link in links if link.group_id == g.id and link.product_id in listed])
                for g in groups.values() if not g.sizes])


# ── Writing it ──────────────────────────────────────────────────────────────────────────────────

async def _section(db: AsyncSession, name: str | None) -> uuid.UUID | None:
    return (await find_or_create_category(db, name))[0] if name else None


async def _dish(db: AsyncSession, product_id: uuid.UUID) -> Product:
    """The dish's product, held until the change is saved: two people on one dish wait for each other."""
    found = await db.scalar(select(Product).join(RestaurantDish, RestaurantDish.product_id == Product.id)
                            .where(Product.id == product_id, Product.is_active).with_for_update(of=RestaurantDish))
    if found is None:
        raise NotFoundError(NO_DISH)
    return found


async def new_dish(db: AsyncSession, user: User, data: schemas.DishNew, position: int) -> Product:
    product = await products.add_product(db, ProductCreate(name=data.name, retail_price=data.price or Decimal(0), kind=SERVICE,
                                                           category_id=await _section(db, data.section)), user)
    db.add(RestaurantDish(product_id=product.id, position=position))
    await db.flush()
    return product


async def add_dish(db: AsyncSession, user: User, data: schemas.DishNew) -> uuid.UUID:
    """One line of the menu. A dish has no stock of its own, so it is a product that isn't counted."""
    if not data.again and await db.scalar(select(Product.id).join(RestaurantDish, RestaurantDish.product_id == Product.id)
                                          .where(Product.is_active, func.lower(Product.name) == data.name.lower()).limit(1)):
        raise ConflictError(f"«{data.name}» مكتوب في المنيو قبل كده.")
    product = await new_dish(db, user, data, (await db.scalar(select(func.max(RestaurantDish.position))) or 0) + 1)
    await audit_log(db, "restaurant_dish", "create", user.id, user.full_name, product.id, {"name": data.name}, f"إضافة {data.name} للمنيو")
    await db.commit()
    return product.id


def _no_twins(rows: Sequence[schemas.SizeIn | schemas.ChoiceIn], group: str) -> None:
    names = [r.name.lower() for r in rows]
    if twin := next((r.name for r in rows if names.count(r.name.lower()) > 1), None):
        raise ConflictError(f"«{twin}» مكتوب مرتين في «{group}».")


async def _write_choices(db: AsyncSession, group_id: uuid.UUID, rows: list[tuple[schemas.SizeIn | schemas.ChoiceIn, Decimal]]) -> None:
    """The group's choices as sent, in order. One that isn't among them is archived."""
    there = {o.id: o for o in await db.scalars(select(RestaurantOption).where(RestaurantOption.group_id == group_id, RestaurantOption.archived.is_(False)))}
    for place, (row, price) in enumerate(rows, 1):
        option = there.pop(row.id, None) if row.id else None
        if option is None:
            option = RestaurantOption(group_id=group_id)
            db.add(option)
        if "name_en" in row.model_fields_set:  # not sent, it stays as it is
            option.name_en = row.name_en
        option.name, option.price, option.position = row.name, price, place
    for gone in there.values():
        gone.archived = True


async def write_sizes(db: AsyncSession, product_id: uuid.UUID, sizes: list[schemas.SizeIn], lowest: Decimal) -> uuid.UUID | None:
    """The dish's own sizes, kept as what each adds to the lowest one's price."""
    found = await db.scalar(select(RestaurantOptionGroup).join(RestaurantDishOption, RestaurantDishOption.group_id == RestaurantOptionGroup.id)
                            .where(RestaurantDishOption.product_id == product_id, RestaurantOptionGroup.sizes))
    if not sizes and found is None:
        return None
    if found is None:
        found = RestaurantOptionGroup(id=uuid.uuid4(), name="الحجم", sizes=True, at_least=1, at_most=1)
        db.add(found)
        await db.flush()
    gone = set(await db.scalars(select(RestaurantOption.id).where(RestaurantOption.group_id == found.id, RestaurantOption.archived.is_(False)))) - {s.id for s in sizes}
    if busy := await option_in_use(db, gone):
        raise ConflictError(f"في طلب مفتوح عليه الحجم «{busy}». اقفله الأول وبعدين شيل الحجم.")
    await _write_choices(db, found.id, [(s, s.price - lowest) for s in sizes])
    return found.id if sizes else None


async def write_group(db: AsyncSession, data: schemas.GroupIn) -> uuid.UUID:
    if data.id is None:
        group = RestaurantOptionGroup(id=uuid.uuid4())
        db.add(group)
    else:
        group = await db.scalar(select(RestaurantOptionGroup).where(RestaurantOptionGroup.id == data.id, RestaurantOptionGroup.sizes.is_(False)).with_for_update())
        if group is None:
            raise NotFoundError(NO_GROUP)
    if "name_en" in data.model_fields_set:
        group.name_en = data.name_en
    group.name, group.at_least, group.at_most = data.name, *((1, 1) if data.pick == "one" else (0, None))
    await db.flush()
    await _write_choices(db, group.id, [(c, c.price) for c in data.choices])
    return group.id


async def offer(db: AsyncSession, product_id: uuid.UUID, groups: list[uuid.UUID]) -> None:
    """These groups on the dish, in this order, and no other."""
    await db.execute(delete(RestaurantDishOption).where(RestaurantDishOption.tenant_id == bound_tenant_id(), RestaurantDishOption.product_id == product_id))
    db.add_all(RestaurantDishOption(product_id=product_id, group_id=g, position=i) for i, g in enumerate(groups))


async def save_dish(db: AsyncSession, user: User, product_id: uuid.UUID, data: schemas.DishIn) -> None:
    product = await _dish(db, product_id)
    _no_twins(data.sizes, "الأحجام")
    for group in data.groups:
        _no_twins(group.choices, group.name)
    price = min((s.price for s in data.sizes), default=data.price or Decimal(0))
    wanted = [g for g in [await write_sizes(db, product_id, data.sizes, price), *[await write_group(db, g) for g in data.groups]] if g]
    if len(set(wanted)) < len(wanted):
        raise ConflictError("نفس المجموعة متحطة على الصنف مرتين.")
    await offer(db, product_id, wanted)
    product.is_demo = False  # an example someone wrote over is theirs, and stays when the samples go
    if data.station:
        await set_dish_station(db, user, product_id, data.station.branch_id, data.station.station_id)
    section = await _section(db, data.section)
    kind = SERVICE if data.made_here else "stocked"
    # Saves all of it: the product's own rules and its record of what changed are the last to say no.
    await products.update_product(db, product_id, ProductUpdate(
        name=data.name, name_en=(data.name_en or "") if "name_en" in data.model_fields_set else None, retail_price=price, category_id=section, clear_category=section is None, kind=kind if kind != product.kind else None), user)


async def remove_dish(db: AsyncSession, user: User, product_id: uuid.UUID) -> None:
    """Off the menu. A dish made here is nothing else, so its product stops too; a bottle of water stays a product."""
    product = await _dish(db, product_id)
    name, made_here = product.name, product.kind == SERVICE
    await db.execute(delete(RestaurantDish).where(RestaurantDish.tenant_id == bound_tenant_id(), RestaurantDish.product_id == product_id))
    await audit_log(db, "restaurant_dish", "delete", user.id, user.full_name, product_id, {"name": name}, f"شيل {name} من المنيو")
    if made_here:
        await products.delete_product(db, product_id, user)
    else:
        await db.commit()


async def put_group_on(db: AsyncSession, group_id: uuid.UUID, dishes: list[uuid.UUID]) -> None:
    """«حطها على أصناف تانية»: the group is on these dishes, and on no other."""
    if await db.scalar(select(RestaurantOptionGroup.id).where(RestaurantOptionGroup.id == group_id, RestaurantOptionGroup.sizes.is_(False)).with_for_update()) is None:
        raise NotFoundError(NO_GROUP)
    wanted = set(dishes)
    if len(set(await db.scalars(select(RestaurantDish.product_id).where(RestaurantDish.product_id.in_(wanted))))) < len(wanted):
        raise NotFoundError(NO_DISH)
    there = set(await db.scalars(select(RestaurantDishOption.product_id).where(RestaurantDishOption.group_id == group_id)))
    await db.execute(delete(RestaurantDishOption).where(RestaurantDishOption.tenant_id == bound_tenant_id(), RestaurantDishOption.group_id == group_id,
                                                        RestaurantDishOption.product_id.in_(there - wanted)))
    last = dict((await db.execute(select(RestaurantDishOption.product_id, func.max(RestaurantDishOption.position))
                                  .where(RestaurantDishOption.product_id.in_(wanted - there)).group_by(RestaurantDishOption.product_id))).all())
    db.add_all(RestaurantDishOption(product_id=p, group_id=group_id, position=last.get(p, 0) + 1) for p in wanted - there)
    await db.commit()


async def set_sold_out(db: AsyncSession, user: User, product_id: uuid.UUID, data: schemas.SoldOutIn) -> None:
    """It ran out in this branch, or it's back. Saying the same thing twice changes nothing."""
    await _dish(db, product_id)
    await branch(db, user, data.branch_id)
    row = await db.get(RestaurantSoldOut, (product_id, data.branch_id))
    if data.sold_out and row is None:
        db.add(RestaurantSoldOut(product_id=product_id, branch_id=data.branch_id, said_by=user.id))
    elif not data.sold_out and row is not None:
        await db.delete(row)
    await db.commit()


async def set_picture(db: AsyncSession, user: User, product_id: uuid.UUID, content: bytes, filename: str, content_type: str) -> None:
    await _dish(db, product_id)
    await products.upload_product_image(db, product_id, content, filename, content_type, user)


async def remove_picture(db: AsyncSession, user: User, product_id: uuid.UUID) -> None:
    await _dish(db, product_id)
    await products.remove_product_image(db, product_id, user)
