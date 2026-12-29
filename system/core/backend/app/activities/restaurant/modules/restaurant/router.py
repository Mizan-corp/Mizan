"""API router for Restaurant module with full PostgreSQL persistence, Recipe BOM & Food Costing."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException

from app.framework.activation import require_module
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.loader import registry
from app.platform.auth.models.user import User
from app.activities.restaurant.modules.restaurant.models import (
    RestaurantRecipe,
    RestaurantRecipeItem,
    RestaurantTable,
    RestaurantWasteLog,
)

router = APIRouter(
    prefix="/modules/restaurant",
    tags=["Restaurant Module"],
    dependencies=[Depends(require_module("restaurant"))],
)


class UpdateTableStatusRequest(BaseModel):
    status: Literal["available", "occupied", "reserved"]
    guests: int | None = Field(None, ge=1)
    order_total: float | None = Field(None, ge=0)
    opened_at: str | None = None


class RecipeItemInput(BaseModel):
    raw_item_name: str
    qty_per_portion: float = Field(gt=0)
    unit: str = Field(min_length=1)
    unit_cost: float = Field(ge=0)
    yield_loss_pct: float = 0.0


class CreateRecipeRequest(BaseModel):
    menu_item_name: str
    category: str = Field(min_length=1)
    sale_price: float = Field(gt=0)
    yield_portions: int = Field(1, ge=1)
    prep_time_minutes: int = Field(ge=0)
    station: str = Field(min_length=1)
    notes: str | None = None
    ingredients: list[RecipeItemInput] = []


class RecordWasteRequest(BaseModel):
    item_name: str = Field(min_length=1)
    qty: float = Field(gt=0)
    unit: str = Field(min_length=1)
    estimated_cost: float = Field(ge=0)
    reason: Literal["prep_waste", "expired", "spoiled", "customer_return"]
    notes: str | None = None


class DepleteOrderRequest(BaseModel):
    items: list[dict]  # list of { "recipe_id": str, "qty": int }


# ============================================================================
# Tables & Floor Plan
# ============================================================================

@router.get("/tables")
async def get_restaurant_tables(
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_perm("restaurant:serve")),
):
    """Retrieve active dining tables from PostgreSQL."""
    stmt = select(RestaurantTable).order_by(RestaurantTable.number)
    res = await db.execute(stmt)
    tables = res.scalars().all()
    return [
        {
            "id": t.id,
            "number": t.number,
            "capacity": t.capacity,
            "section": t.section,
            "status": t.status,
            "order_total": t.order_total,
            "guests": t.guests,
            "opened_at": t.opened_at,
        }
        for t in tables
    ]


@router.post("/tables/{table_id}/status")
async def update_table_status(
    table_id: str,
    data: UpdateTableStatusRequest,
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_perm("restaurant:serve")),
):
    """Update table occupancy or reservation state."""
    stmt = select(RestaurantTable).where(RestaurantTable.id == table_id)
    res = await db.execute(stmt)
    table = res.scalar_one_or_none()
    if not table:
        raise HTTPException(status_code=404, detail="طاولة غير موجودة")

    table.status = data.status
    if data.guests is not None:
        table.guests = data.guests
    if data.order_total is not None:
        table.order_total = data.order_total
    if data.opened_at is not None:
        table.opened_at = data.opened_at
    elif data.status == "available":
        table.opened_at = None
        table.guests = 0
        table.order_total = 0.0

    await db.commit()
    await db.refresh(table)
    return table


class TableCheckOut(BaseModel):
    """What a table owes, from what was recorded: null where nothing was."""
    number: str
    section: str
    guests: int | None
    opened_at: str | None
    subtotal: float
    service_percent: float
    service_amount: float


@router.get("/tables/{table_id}/check", response_model=TableCheckOut)
async def get_table_check(table_id: str, db: AsyncSession = Depends(get_db), _user=Depends(require_perm("restaurant:serve"))):
    """A table's bill. Service is added only at the percentage the shop set."""
    table = await db.scalar(select(RestaurantTable).where(RestaurantTable.id == table_id))
    if not table:
        raise HTTPException(status_code=404, detail="طاولة غير موجودة")
    if table.status != "occupied" or table.order_total <= 0:
        raise HTTPException(status_code=409, detail="لا يوجد حساب مسجل على هذه الطاولة")
    percent = float((await registry.get_settings(db, "restaurant"))["values"].get("default_service_charge") or 0)
    return TableCheckOut(number=table.number, section=table.section, guests=table.guests or None, opened_at=table.opened_at,
                         subtotal=table.order_total, service_percent=percent,
                         service_amount=round(table.order_total * percent / 100, 2))


# ============================================================================
# Recipe BOM & Food Costing (RES-02, RES-05, RES-10)
# ============================================================================

@router.get("/recipes")
async def get_restaurant_recipes(
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_perm("restaurant:recipes")),
):
    """Retrieve all menu recipes with Bill of Materials and calculated food costs."""
    recipes_res = await db.execute(select(RestaurantRecipe).order_by(RestaurantRecipe.category, RestaurantRecipe.menu_item_name))
    recipes = recipes_res.scalars().all()

    items_res = await db.execute(select(RestaurantRecipeItem))
    items = items_res.scalars().all()

    items_by_recipe: dict[str, list] = {}
    for it in items:
        items_by_recipe.setdefault(it.recipe_id, []).append(it)

    results = []
    for r in recipes:
        r_items = items_by_recipe.get(r.id, [])
        total_calculated_cost = 0.0
        ingredient_list = []

        for it in r_items:
            # yield loss multiplier: e.g. 5% loss requires (1 + 0.05) qty
            effective_qty = it.qty_per_portion * (1.0 + (it.yield_loss_pct / 100.0))
            cost = effective_qty * it.unit_cost
            total_calculated_cost += cost
            ingredient_list.append({
                "id": it.id,
                "raw_item_name": it.raw_item_name,
                "qty_per_portion": it.qty_per_portion,
                "unit": it.unit,
                "unit_cost": it.unit_cost,
                "yield_loss_pct": it.yield_loss_pct,
                "line_cost": round(cost, 2),
            })

        # A dish with no price has no cost percentage and no margin.
        food_cost_pct = round((total_calculated_cost / r.sale_price) * 100.0, 1) if r.sale_price > 0 else None
        margin_pct = None if food_cost_pct is None else round(100.0 - food_cost_pct, 1)

        # Status badge based on food cost threshold
        if food_cost_pct is None:
            cost_status = None
        elif food_cost_pct <= 32.0:
            cost_status = "optimal"  # مثالي
        elif food_cost_pct <= 38.0:
            cost_status = "acceptable"  # مقبول
        else:
            cost_status = "high"  # مرتفع يتطلب مراجعة

        results.append({
            "id": r.id,
            "menu_item_name": r.menu_item_name,
            "category": r.category,
            "sale_price": r.sale_price,
            "yield_portions": r.yield_portions,
            "prep_time_minutes": r.prep_time_minutes,
            "station": r.station,
            "notes": r.notes,
            "ingredients": ingredient_list,
            "ingredient_count": len(ingredient_list),
            "calculated_cost": round(total_calculated_cost, 2),
            "food_cost_pct": food_cost_pct,
            "margin_pct": margin_pct,
            "cost_status": cost_status,
        })

    return results


@router.post("/recipes")
async def create_restaurant_recipe(
    data: CreateRecipeRequest,
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_perm("restaurant:recipes")),
):
    """Create a new recipe with its Bill of Materials ingredients."""
    recipe_id = f"rec-{uuid.uuid4().hex[:8]}"
    recipe = RestaurantRecipe(
        id=recipe_id,
        menu_item_name=data.menu_item_name,
        category=data.category,
        sale_price=data.sale_price,
        yield_portions=data.yield_portions,
        prep_time_minutes=data.prep_time_minutes,
        station=data.station,
        notes=data.notes,
    )
    db.add(recipe)

    for ing in data.ingredients:
        item = RestaurantRecipeItem(
            recipe_id=recipe_id,
            raw_item_name=ing.raw_item_name,
            qty_per_portion=ing.qty_per_portion,
            unit=ing.unit,
            unit_cost=ing.unit_cost,
            yield_loss_pct=ing.yield_loss_pct,
        )
        db.add(item)

    await db.commit()
    await db.refresh(recipe)
    return {"detail": f"تم إنشاء وصفة «{recipe.menu_item_name}» بنجاح", "id": recipe.id}


@router.post("/recipes/deplete")
async def backflush_deplete_order_ingredients(
    data: DepleteOrderRequest,
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_perm("restaurant:recipes")),
):
    """What the ordered meals need in raw ingredients, and what that costs. Nothing leaves the stock."""
    depleted_summary: dict[str, dict] = {}
    total_batch_cost = 0.0

    for item in data.items:
        rec_id = item.get("recipe_id")
        order_qty = item.get("qty", 1)

        stmt = select(RestaurantRecipeItem).where(RestaurantRecipeItem.recipe_id == rec_id)
        res = await db.execute(stmt)
        recipe_items = res.scalars().all()

        for ing in recipe_items:
            effective_qty = ing.qty_per_portion * (1.0 + (ing.yield_loss_pct / 100.0)) * order_qty
            cost = effective_qty * ing.unit_cost
            total_batch_cost += cost

            if ing.raw_item_name not in depleted_summary:
                depleted_summary[ing.raw_item_name] = {
                    "raw_item_name": ing.raw_item_name,
                    "unit": ing.unit,
                    "total_qty_depleted": 0.0,
                    "total_cost": 0.0,
                }

            depleted_summary[ing.raw_item_name]["total_qty_depleted"] += round(effective_qty, 3)
            depleted_summary[ing.raw_item_name]["total_cost"] += round(cost, 2)

    return {
        "items_count": len(data.items),
        "total_depleted_cost": round(total_batch_cost, 2),
        "depleted_ingredients": list(depleted_summary.values()),
    }


# ============================================================================
# Food Waste & Spoilage Tracking (RES-08)
# ============================================================================

@router.get("/waste")
async def get_food_waste_logs(
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_perm("restaurant:waste")),
):
    """Retrieve food waste and spoilage records with reason classifications."""
    stmt = select(RestaurantWasteLog).order_by(RestaurantWasteLog.created_at.desc())
    res = await db.execute(stmt)
    logs = res.scalars().all()

    total_cost = sum(l.estimated_cost for l in logs)
    reason_map = {
        "prep_waste": "هادر تحضير وتشغيل",
        "expired": "انتهاء صلاحية",
        "spoiled": "تلف وتخزين",
        "customer_return": "مرتجع من العميل",
    }

    return {
        "total_waste_cost": round(total_cost, 2),
        "count": len(logs),
        "logs": [
            {
                "id": l.id,
                "item_name": l.item_name,
                "qty": l.qty,
                "unit": l.unit,
                "estimated_cost": l.estimated_cost,
                "reason_code": l.reason,
                "reason_label": reason_map.get(l.reason, l.reason),
                "notes": l.notes,
                "logged_by": l.logged_by,
                "created_at": l.created_at,
            }
            for l in logs
        ],
    }


@router.post("/waste")
async def record_food_waste(
    data: RecordWasteRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_perm("restaurant:waste")),
):
    """Record a new food waste or spoilage event."""
    today = datetime.now().strftime("%Y-%m-%d")
    waste = RestaurantWasteLog(
        item_name=data.item_name,
        qty=data.qty,
        unit=data.unit,
        estimated_cost=data.estimated_cost,
        reason=data.reason,
        notes=data.notes,
        logged_by=user.full_name or user.username,
        created_at=today,
    )
    db.add(waste)
    await db.commit()
    await db.refresh(waste)

    return {
        "detail": f"تم تسجيل هادر «{waste.item_name}» بقيمة {waste.estimated_cost:.2f} ج.م بنجاح",
        "id": waste.id,
    }


# ============================================================================
# Restaurant Summary KPIs
# ============================================================================

@router.get("/summary")
async def get_restaurant_summary(
    db: AsyncSession = Depends(get_db),
    _user=Depends(require_perm("restaurant:recipes")),
):
    """Summary dashboard metrics for restaurant management."""

    tables_res = await db.execute(select(RestaurantTable))
    tables = tables_res.scalars().all()
    occupied = [t for t in tables if t.status == "occupied"]

    recipes_res = await db.execute(select(RestaurantRecipe))
    recipes = recipes_res.scalars().all()

    waste_res = await db.execute(select(RestaurantWasteLog))
    waste = waste_res.scalars().all()

    return {
        "total_tables": len(tables),
        "occupied_tables": len(occupied),
        "occupancy_rate_pct": round((len(occupied) / len(tables) * 100) if tables else 0, 1),
        "active_hall_revenue": sum(t.order_total for t in occupied),
        "total_recipes": len(recipes),
        "total_waste_cost": round(sum(w.estimated_cost for w in waste), 2),
    }
