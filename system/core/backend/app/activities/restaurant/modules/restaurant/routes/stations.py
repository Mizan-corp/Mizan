"""Who prepares what. A branch's first station is always there; more of them are a feature."""
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.restaurant.modules.restaurant import schemas
from app.activities.restaurant.modules.restaurant.services import stations
from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.features import require_feature
from app.platform.auth.models.user import User

router = APIRouter(prefix="/stations")
setup = require_perm("restaurant:setup")
more = [Depends(require_feature(stations.FEATURE))]


@router.get("", response_model=schemas.StationsOut)
async def read_stations(branch_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("restaurant:setup", "restaurant:serve", "restaurant:kitchen"))):
    return await stations.stations(db, user, branch_id)


@router.put("/main", response_model=schemas.StationsOut)
async def save_main(data: schemas.MainStationIn, db: AsyncSession = Depends(get_db), user: User = Depends(setup)):
    return await stations.save_main(db, user, data)


@router.post("", response_model=schemas.StationsOut, status_code=201, dependencies=more)
async def add_station(data: schemas.StationNew, db: AsyncSession = Depends(get_db), user: User = Depends(setup)):
    return await stations.add_station(db, user, data)


@router.put("/{station_id}", response_model=schemas.StationsOut)
async def save_station(station_id: uuid.UUID, data: schemas.StationIn, db: AsyncSession = Depends(get_db), user: User = Depends(setup)):
    return await stations.save_station(db, user, station_id, data)


@router.delete("/{station_id}", response_model=schemas.StationsOut, dependencies=more)
async def remove_station(station_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(setup)):
    return await stations.remove_station(db, user, station_id)
