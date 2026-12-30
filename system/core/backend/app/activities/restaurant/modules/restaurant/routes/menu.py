"""The menu: dishes, their sizes and additions, and what ran out."""
import uuid

from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.routes.products import read_picture
from app.activities.restaurant.modules.restaurant import schemas
from app.activities.restaurant.modules.restaurant.services import example, menu
from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.auth.models.user import User

SETUP = "restaurant:setup"
router = APIRouter(prefix="/menu")


@router.get("", response_model=schemas.MenuOut)
async def read_menu(branch_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm(SETUP, "restaurant:serve", "restaurant:kitchen"))):
    return await menu.menu(db, user, branch_id)


@router.post("/dishes", response_model=schemas.DishRef, status_code=201)
async def add_dish(data: schemas.DishNew, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm(SETUP))):
    """409 when a dish has that name: ask, then send it with `again`."""
    return schemas.DishRef(id=await menu.add_dish(db, user, data))


@router.put("/dishes/{product_id}", status_code=204)
async def save_dish(product_id: uuid.UUID, data: schemas.DishIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm(SETUP))):
    await menu.save_dish(db, user, product_id, data)


@router.delete("/dishes/{product_id}", status_code=204)
async def remove_dish(product_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm(SETUP))):
    await menu.remove_dish(db, user, product_id)


@router.put("/dishes/{product_id}/sold-out", status_code=204)
async def set_sold_out(product_id: uuid.UUID, data: schemas.SoldOutIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm(SETUP, "restaurant:kitchen"))):
    await menu.set_sold_out(db, user, product_id, data)


@router.post("/dishes/{product_id}/picture", status_code=204)
async def set_picture(product_id: uuid.UUID, file: UploadFile = File(...), db: AsyncSession = Depends(get_db), user: User = Depends(require_perm(SETUP))):
    content, kind = await read_picture(db, file)
    await menu.set_picture(db, user, product_id, content, file.filename or "img.png", kind)


@router.delete("/dishes/{product_id}/picture", status_code=204)
async def remove_picture(product_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm(SETUP))):
    await menu.remove_picture(db, user, product_id)


@router.post("/example", status_code=204)
async def start_with_an_example(db: AsyncSession = Depends(get_db), user: User = Depends(require_perm(SETUP))):
    await example.start(db, user)


@router.put("/groups/{group_id}/dishes", status_code=204)
async def put_group_on(group_id: uuid.UUID, data: schemas.GroupDishesIn, db: AsyncSession = Depends(get_db), _: User = Depends(require_perm(SETUP))):
    await menu.put_group_on(db, group_id, data.dishes)
