"""Stocktaking: people count a branch together and the owner approves (rules in stocktake/)."""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models import Stocktake
from app.activities.general.modules.inventory.models.stocktake import APPROVED, OPEN
from app.activities.general.modules.inventory.schemas.stocktake import (
    ApproveIn, CountedProducts, DecisionsIn, DoneIn, EntriesIn, EntriesOut, HereIn, HistoryOut, LateDecisionIn, OverviewOut, PastStocktake, RecountOut,
    ReviewOut, StocktakeDetail, StocktakeOut, StocktakeStart, UnfinishedOut,
)
from app.activities.general.modules.inventory.services.counting import APPROVE
from app.activities.general.modules.inventory.stocktake import approval, devices, late, overview, printing, service
from app.core.exceptions import ForbiddenError
from app.db.base import get_db
from app.dependencies import get_print_user, require_open_period, require_perm, verify_warehouse_access
from app.platform.auth.models.user import User
from app.platform.permissions.access import can
from app.platform.permissions.branches import COMPANY_FIGURES, reads_every_branch
from app.platform.printing.routes import PrintRoute, allow, guard, not_found
from app.platform.printing.sheet import shop_on_paper

router = APIRouter(prefix="/inventory/stocktakes", tags=["stocktakes"])
COUNT = "inventory:count"
counts, approves = require_perm(COUNT, APPROVE), require_perm(APPROVE)
# An accountant reads what was approved, in every branch, and changes nothing.
reads, reads_record = require_perm(COUNT, APPROVE, COMPANY_FIGURES), require_perm(APPROVE, COMPANY_FIGURES)
documents = APIRouter(prefix="/inventory/stocktakes/print", tags=["stocktakes"], route_class=PrintRoute)


async def _mine(db: AsyncSession, stocktake_id: uuid.UUID, user: User) -> Stocktake:
    found = await service.find(db, stocktake_id)
    await verify_warehouse_access(db, user, found.warehouse_id)
    return found


async def _seen(db: AsyncSession, stocktake_id: uuid.UUID, user: User) -> Stocktake:
    return await service.find(db, stocktake_id) if reads_every_branch(user) else await _mine(db, stocktake_id, user)


def _sees_money(user: User) -> bool:
    return can(user, APPROVE, COMPANY_FIGURES)


def _me(user: User, device_id: uuid.UUID | None) -> devices.Me | None:
    return (user.id, device_id) if device_id else None


@router.get("", response_model=list[PastStocktake])
async def list_stocktakes(warehouse_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(reads)):
    if not reads_every_branch(user):
        await verify_warehouse_access(db, user, warehouse_id)
    found = await overview.past(db, warehouse_id)
    return found if _sees_money(user) else [{**x, "net": None} for x in found]


@router.get("/overview", response_model=OverviewOut)
async def get_overview(warehouse_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(counts)):
    """How far the branch is, and the count under way (its `net` is null until it is approved)."""
    await verify_warehouse_access(db, user, warehouse_id)
    return await overview.overview(db, warehouse_id)


@router.get("/unfinished", response_model=UnfinishedOut)
async def get_unfinished(warehouse_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(approves)):
    await verify_warehouse_access(db, user, warehouse_id)
    return {"products": await overview.unfinished(db, warehouse_id)}


@router.post("", response_model=StocktakeOut, status_code=201)
async def start(data: StocktakeStart, db: AsyncSession = Depends(get_db), user: User = Depends(approves)):
    await verify_warehouse_access(db, user, data.warehouse_id)
    found = await service.start(db, data, user)
    await db.commit()
    return found


@router.get("/{stocktake_id}", response_model=StocktakeDetail)
async def get_stocktake(stocktake_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(reads)):
    found = {**await overview.one(db, (await _seen(db, stocktake_id, user)).id), "people": await service.people(db, stocktake_id),
             "phones": await devices.unfinished(db, stocktake_id)}
    return found if _sees_money(user) else {**found, "net": None}


@router.get("/{stocktake_id}/products", response_model=CountedProducts)
async def get_products(stocktake_id: uuid.UUID, device_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db), user: User = Depends(counts)):
    await _mine(db, stocktake_id, user)
    return await service.products(db, stocktake_id, user, device_id)


@router.post("/{stocktake_id}/entries", response_model=EntriesOut)
async def add_entries(stocktake_id: uuid.UUID, data: EntriesIn, db: AsyncSession = Depends(get_db), user: User = Depends(counts)):
    await _mine(db, stocktake_id, user)
    answer = await service.add_entries(db, stocktake_id, data, user)
    if answer["late"]:
        await late.tell(db, stocktake_id, user)
    await db.commit()
    return answer


@router.post("/{stocktake_id}/here", status_code=204)
async def here(stocktake_id: uuid.UUID, data: HereIn, db: AsyncSession = Depends(get_db), user: User = Depends(counts)):
    """The count is open on this phone, and this much is still on it: on opening it, and every half a minute."""
    await _mine(db, stocktake_id, user)
    await service.here(db, stocktake_id, data, user)
    await db.commit()


@router.post("/{stocktake_id}/done", status_code=204)
async def done(stocktake_id: uuid.UUID, data: DoneIn | None = None, db: AsyncSession = Depends(get_db), user: User = Depends(counts)):
    """«خلّصت», said by a person of the phone in their hand."""
    await _mine(db, stocktake_id, user)
    await service.done(db, stocktake_id, user.id, data.device_id if data else None)
    await db.commit()


@router.post("/{stocktake_id}/recount/{product_id}", response_model=RecountOut)
async def recount(stocktake_id: uuid.UUID, product_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(approves)):
    await _mine(db, stocktake_id, user)
    number = await service.recount(db, stocktake_id, product_id, user)
    await db.commit()
    return {"round": number}


@router.get("/{stocktake_id}/review", response_model=ReviewOut)
async def get_review(stocktake_id: uuid.UUID, device_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db),
                     user: User = Depends(reads_record)):
    """An open stocktake as it would be approved now (for who approves), or an approved one as it was."""
    found = await _seen(db, stocktake_id, user)
    if found.status == OPEN and not can(user, APPROVE):
        raise ForbiddenError("الجرد ده لسه ما اتعتمدش. هتلاقيه هنا لما يتعتمد.")
    return await approval.review(db, stocktake_id, _me(user, device_id))


@router.get("/{stocktake_id}/history/{product_id}", response_model=HistoryOut)
async def get_history(stocktake_id: uuid.UUID, product_id: uuid.UUID, db: AsyncSession = Depends(get_db),
                      user: User = Depends(approves)):
    await _mine(db, stocktake_id, user)
    return {"events": await approval.history(db, stocktake_id, product_id)}


@router.put("/{stocktake_id}/decisions", response_model=ReviewOut)
async def decide(stocktake_id: uuid.UUID, data: DecisionsIn, device_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db), user: User = Depends(approves)):
    await _mine(db, stocktake_id, user)
    await approval.decide(db, stocktake_id, data.items, user)
    await db.commit()
    return await approval.review(db, stocktake_id, _me(user, device_id))


@router.post("/{stocktake_id}/approve", response_model=ReviewOut)
async def approve(stocktake_id: uuid.UUID, data: ApproveIn, db: AsyncSession = Depends(get_db),
                  user: User = Depends(approves), _=Depends(require_open_period)):
    """409 when something was counted since the review he looked at (`version`), or when a phone hasn't finished
    and he didn't say he approves without it."""
    await _mine(db, stocktake_id, user)
    await approval.approve(db, stocktake_id, data.version, user, device_id=data.device_id, without_phones=data.without_phones)
    await db.commit()
    return await approval.review(db, stocktake_id)


@router.post("/{stocktake_id}/late/{product_id}", response_model=ReviewOut)
async def settle_late(stocktake_id: uuid.UUID, product_id: uuid.UUID, data: LateDecisionIn, db: AsyncSession = Depends(get_db),
                      user: User = Depends(approves), _=Depends(require_open_period)):
    """What becomes of a product's counts that arrived after the approval: added to the stock, or left. 409 when more
    of them arrived than he saw (`entries`)."""
    await _mine(db, stocktake_id, user)
    await late.settle(db, stocktake_id, product_id, data.decision, data.entries, user)
    await db.commit()
    return await approval.review(db, stocktake_id)


@router.post("/{stocktake_id}/cancel", response_model=StocktakeOut)
async def cancel(stocktake_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(approves)):
    await _mine(db, stocktake_id, user)
    found = await service.cancel(db, stocktake_id, user)
    await db.commit()
    return found


@documents.get("/{stocktake_id}", response_class=HTMLResponse)
async def print_record(stocktake_id: uuid.UUID, lang: Literal["ar", "en"] = "ar", db: AsyncSession = Depends(get_db),
                       user: User = Depends(get_print_user)):
    """An approved stocktake to print and sign: it holds costs, so for who approves or keeps the books, in a branch he reads."""
    allow(user, (APPROVE, COMPANY_FIGURES))
    found = await db.get(Stocktake, stocktake_id)
    if found is None or found.status != APPROVED:
        raise not_found("الجرد")
    await guard(db, user, [found.warehouse_id], "الجرد")
    page = printing.record(await shop_on_paper(db, lang), await overview.one(db, found.id), await approval.review(db, found.id))
    return HTMLResponse(page, headers={"Cache-Control": "private, no-store"})
