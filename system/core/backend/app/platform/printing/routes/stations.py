"""The printing station's page, and what tells a sender that a paper didn't come out (stations.py)."""
import uuid
from typing import Annotated

from fastapi import Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import get_current_user
from app.platform.auth.models.user import User
from app.platform.printing import schemas, stations
from app.platform.printing.routes import router


@router.get("/stations", response_model=schemas.PlacesOut)
async def read_places(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    return await stations.places(db, user)


@router.post("/stations/turn", response_model=schemas.TurnOut)
async def turn(data: schemas.TurnIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    return await stations.turn(db, user, data)


@router.post("/stations/leave", status_code=204)
async def leave(data: schemas.LeaveIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await stations.leave(db, user, data)


@router.post("/stations/try", status_code=204)
async def try_it(data: schemas.TryIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await stations.try_it(db, user, data)


@router.post("/stations/works", status_code=204)
async def works(data: schemas.WorksIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await stations.works(db, user, data)


@router.post("/stations/old", status_code=204)
async def settle_old(data: schemas.OldIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await stations.settle_old(db, user, data)


@router.get("/papers", response_model=list[schemas.LastPaper])
async def last(branch_id: uuid.UUID, place: Annotated[list[str], Query(max_length=20)], db: AsyncSession = Depends(get_db),
               user: User = Depends(get_current_user)):
    return await stations.last(db, user, branch_id, place)


@router.get("/papers/late", response_model=schemas.LateOut)
async def late(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    return await stations.late(db, user)


@router.post("/papers/known", status_code=204)
async def known(data: schemas.KnownIn, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await stations.known(db, user, data)


@router.post("/papers/{paper_id}/again", status_code=204)
async def again(paper_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await stations.again(db, user, paper_id)
