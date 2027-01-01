"""Goods that leave the shelf before their invoice: a part put on a repair, what a website order takes when it is
taken on. Each is a `sale` movement named after its record (`ref_type`, `ref_id`), with no `sale_id` until an invoice
takes it (stock.put_on_sale). Until then it is off the shelf, stocktaking doesn't look for it, and nothing was sold:
the books still count it as the shop's goods (accounting/services/reports.py, goods_out)."""
from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models.stock import MovementType, StockMovement
from app.activities.general.modules.inventory.services import stock
from app.activities.general.modules.inventory.services.small_unit import InStock, in_stock
from app.platform.tenancy.context import bound_tenant_id

# The records goods may leave for. A website order's come back under a name of their own.
RECORDS = ("site_order", "site_order_cancel", "repair_ticket")


async def leave(db: AsyncSession, *, record: str, record_id: uuid.UUID, product_id: uuid.UUID, warehouse_id: uuid.UUID,
                qty: Decimal, user_id: uuid.UUID) -> uuid.UUID:
    """`qty` of a product leaves for a record, as in a sale: a product counted in the branch can't go below zero, one
    not counted yet can always leave. The caller commits. Returns the movement, which the invoice's line names."""
    if record not in RECORDS:
        raise ValueError(f"goods don't leave for {record}")
    movement, _ = await stock.apply_movement(
        db, product_id=product_id, warehouse_id=warehouse_id, movement_type=MovementType.sale,
        qty=await in_stock(db, product_id, qty), created_by=user_id,
        ref_id=record_id, ref_type=record)
    return movement.id


async def come_back(db: AsyncSession, movement_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """What left by that movement comes back at the cost it left at. On an invoice it comes back by a return instead."""
    left = (await db.execute(select(StockMovement).where(
        StockMovement.id == movement_id, StockMovement.tenant_id == bound_tenant_id()).with_for_update())).scalar_one()
    if left.sale_id is not None or left.ref_type not in RECORDS:
        raise ValueError(f"stock movement {movement_id} is not goods out ahead of their invoice")
    await stock.apply_movement(
        db, product_id=left.product_id, warehouse_id=left.warehouse_id, movement_type=MovementType.return_in, qty=InStock(left.qty),
        unit_cost=left.unit_cost, created_by=user_id, ref_id=left.ref_id, ref_type=left.ref_type)


async def on_an_invoice(db: AsyncSession, movement_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """Of these movements, those an invoice took."""
    return set((await db.execute(select(StockMovement.id).where(
        StockMovement.tenant_id == bound_tenant_id(), StockMovement.id.in_(movement_ids), StockMovement.sale_id.isnot(None)))).scalars())
