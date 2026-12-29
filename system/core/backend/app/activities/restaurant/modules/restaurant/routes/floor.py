"""Halls and tables. Every change answers with the branch's halls as they are now."""
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.restaurant.modules.restaurant import schemas
from app.activities.restaurant.modules.restaurant.services import floor
from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.features import require_feature
from app.platform.auth.models.user import User

router = APIRouter(dependencies=[Depends(require_feature(floor.FEATURE))])
setup = require_perm("restaurant:setup")


@router.get("/halls", response_model=schemas.FloorOut)
async def read_halls(branch_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("restaurant:setup", "restaurant:serve"))):
    return await floor.floor(db, user, branch_id)


@router.post("/halls", response_model=schemas.FloorOut, status_code=201)
async def add_hall(data: schemas.HallNew, db: AsyncSession = Depends(get_db), user: User = Depends(setup)):
    return await floor.add_hall(db, user, data)


@router.put("/halls/{hall_id}", response_model=schemas.FloorOut)
async def rename_hall(hall_id: uuid.UUID, data: schemas.HallIn, db: AsyncSession = Depends(get_db), user: User = Depends(setup)):
    return await floor.rename_hall(db, user, hall_id, data.name)


@router.delete("/halls/{hall_id}", response_model=schemas.FloorOut)
async def remove_hall(hall_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(setup)):
    return await floor.remove_hall(db, user, hall_id)


@router.put("/halls/{hall_id}/order", response_model=schemas.FloorOut)
async def order_tables(hall_id: uuid.UUID, data: schemas.TableOrderIn, db: AsyncSession = Depends(get_db), user: User = Depends(setup)):
    return await floor.order_tables(db, user, hall_id, data.tables)


@router.post("/tables", response_model=schemas.FloorOut, status_code=201)
async def add_tables(data: schemas.TablesNew, db: AsyncSession = Depends(get_db), user: User = Depends(setup)):
    return await floor.add_tables(db, user, data)


@router.put("/tables/{table_id}", response_model=schemas.FloorOut)
async def save_table(table_id: uuid.UUID, data: schemas.TableIn, db: AsyncSession = Depends(get_db), user: User = Depends(setup)):
    return await floor.save_table(db, user, table_id, data)


@router.delete("/tables/{table_id}", response_model=schemas.FloorOut)
async def remove_table(table_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(setup)):
    return await floor.remove_table(db, user, table_id)
