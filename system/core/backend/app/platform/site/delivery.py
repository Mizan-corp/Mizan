"""Delivery zones, fees and pickup (ADR-020 P2-D4).

The owner keeps here where the shop delivers and what it costs: one row per zone (its name in
both languages, its fee, an optional subtotal from which delivery is free, on/off and its place
in the list) and one setting for collecting at the shop. The visitor checkout reads the active
zones and pickup through `checkout_options` and charges through `delivery_charge`, both on the
server: the fee a visitor pays is never a posted number.

A workspace with no active zone and pickup off keeps the checkout it had: delivery with no fee.
"""
from __future__ import annotations

import json
import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.auth.models.user import User
from app.platform.site.models import SiteDeliveryZone

PICKUP_KEY = "site_pickup"
# The shop's warranty and returns lines on every product page (sf2 trial gap c), in both
# languages; empty lines are not shown. A product's own warranty (products.warranty) wins.
PROMISES_KEY = "site_promises"
PROMISE_FIELDS = ("warranty", "warranty_en", "returns", "returns_en")
MAX_ZONES = 50
MONEY_MAX = Decimal("9999999999")
NO_ZONE = "المنطقة دي مش موجودة."
ZONE_TAKEN = "فيه منطقة بنفس الاسم «{name}»."

delivery_router = APIRouter(prefix="/site/delivery", tags=["Site delivery"])


class ZoneIn(BaseModel):
    model_config = {"str_strip_whitespace": True}
    name: str = Field(..., min_length=1, max_length=128)
    name_en: str | None = Field(None, max_length=128)
    fee: Decimal = Field(Decimal("0"), ge=0, le=MONEY_MAX, decimal_places=2)
    free_above: Decimal | None = Field(None, gt=0, le=MONEY_MAX, decimal_places=2)
    active: bool = True
    # How long a delivery there takes, in days: both empty when the shop doesn't say, 0 for the
    # same day; one of them alone is that many days.
    days_min: int | None = Field(None, ge=0, le=60)
    days_max: int | None = Field(None, ge=0, le=60)

    @model_validator(mode="after")
    def _days_in_order(self):
        if self.days_min is None and self.days_max is not None:
            self.days_min = self.days_max
        if self.days_max is None and self.days_min is not None:
            self.days_max = self.days_min
        if self.days_min is not None and self.days_max < self.days_min:
            raise ValueError("أقل مدة توصيل لازم تكون أقل من أو قد أطول مدة.")
        return self


class OrderIn(BaseModel):
    ids: list[uuid.UUID] = Field(..., max_length=MAX_ZONES)


class PromisesIn(BaseModel):
    model_config = {"str_strip_whitespace": True}
    warranty: str | None = Field(None, max_length=160)
    warranty_en: str | None = Field(None, max_length=160)
    returns: str | None = Field(None, max_length=160)
    returns_en: str | None = Field(None, max_length=160)


class PickupIn(BaseModel):
    model_config = {"str_strip_whitespace": True}
    enabled: bool
    address: str | None = Field(None, max_length=300)
    address_en: str | None = Field(None, max_length=300)

    @model_validator(mode="after")
    def _address_when_on(self):
        if self.enabled and not (self.address or self.address_en):
            raise ValueError("اكتب عنوان المحل اللي العميل هيستلم منه.")
        return self


def _money(v) -> str:
    return str(Decimal(str(v)).quantize(Decimal("0.01")))


def zone_view(z: SiteDeliveryZone) -> dict:
    return {"id": str(z.id), "name": z.name, "name_en": z.name_en, "fee": _money(z.fee),
            "free_above": _money(z.free_above) if z.free_above is not None else None,
            "active": z.active, "position": z.position,
            "days_min": getattr(z, "days_min", None), "days_max": getattr(z, "days_max", None)}


async def zones(db: AsyncSession, *, active_only: bool = False) -> list[SiteDeliveryZone]:
    q = select(SiteDeliveryZone).order_by(SiteDeliveryZone.position, SiteDeliveryZone.created_at)
    if active_only:
        q = q.where(SiteDeliveryZone.active.is_(True))
    return list((await db.execute(q)).scalars().all())


async def pickup(db: AsyncSession) -> dict:
    from app.platform.settings.models import StoreSetting

    raw = await db.scalar(select(StoreSetting.value).where(StoreSetting.key == PICKUP_KEY))
    try:
        value = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        value = {}
    if not isinstance(value, dict):
        value = {}
    return {"enabled": value.get("enabled") is True, "address": value.get("address") or None,
            "address_en": value.get("address_en") or None}


async def promises(db: AsyncSession) -> dict:
    """{warranty, warranty_en, returns, returns_en}: each the owner's text or None."""
    from app.platform.settings.models import StoreSetting

    raw = await db.scalar(select(StoreSetting.value).where(StoreSetting.key == PROMISES_KEY))
    try:
        value = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        value = {}
    if not isinstance(value, dict):
        value = {}
    return {k: (value.get(k).strip()[:160] or None) if isinstance(value.get(k), str) else None for k in PROMISE_FIELDS}


async def view(db: AsyncSession) -> dict:
    return {"zones": [zone_view(z) for z in await zones(db)], "pickup": await pickup(db)}


async def checkout_options(db: AsyncSession) -> dict | None:
    """What the checkout offers: the active zones (in the owner's order) and pickup. None when
    there is neither, and the checkout stays delivery with no fee."""
    active = await zones(db, active_only=True)
    shop = await pickup(db)
    if not active and not shop["enabled"]:
        return None
    return {"zones": [zone_view(z) for z in active], "pickup": shop if shop["enabled"] else None}


def zone_fee(zone: dict, subtotal: Decimal) -> Decimal:
    """The fee of one zone (as `zone_view` gives it) for an order of `subtotal`."""
    free_above = zone.get("free_above")
    if free_above is not None and subtotal >= Decimal(str(free_above)):
        return Decimal("0")
    return Decimal(str(zone.get("fee") or 0)).quantize(Decimal("0.01"))


def delivery_charge(options: dict | None, choice: str | None, subtotal: Decimal) -> dict | None:
    """The delivery a posted `choice` ("zone:<id>" or "pickup") buys: {type, zone_id, zone_name,
    zone_name_en, fee}. None when the choice is not one the checkout offers (an inactive, deleted or made-up
    zone, or pickup while it is off). With no options at all, plain delivery with no fee."""
    if options is None:
        return {"type": "delivery", "zone_id": None, "zone_name": None, "zone_name_en": None, "fee": Decimal("0")}
    if choice == "pickup" and options.get("pickup"):
        return {"type": "pickup", "zone_id": None, "zone_name": None, "zone_name_en": None, "fee": Decimal("0")}
    if isinstance(choice, str) and choice.startswith("zone:"):
        for z in options["zones"]:
            if z["id"] == choice[5:]:
                return {"type": "delivery", "zone_id": uuid.UUID(z["id"]), "zone_name": z["name"],
                        "zone_name_en": z.get("name_en") or None, "fee": zone_fee(z, subtotal)}
    return None


async def _zone(db: AsyncSession, zone_id: uuid.UUID) -> SiteDeliveryZone:
    zone = await db.get(SiteDeliveryZone, zone_id)
    if zone is None:
        raise HTTPException(404, NO_ZONE)
    return zone


async def _name_free(db: AsyncSession, name: str, own: uuid.UUID | None = None) -> None:
    q = select(SiteDeliveryZone.id).where(func.lower(SiteDeliveryZone.name) == name.lower())
    if own is not None:
        q = q.where(SiteDeliveryZone.id != own)
    if await db.scalar(q) is not None:
        raise HTTPException(409, ZONE_TAKEN.format(name=name))


async def _audit(db, user, action: str, zone_id, details: dict, label: str) -> None:
    from app.platform.audit import service as audit

    await audit.log(db, "site_delivery", action, user.id, getattr(user, "full_name", None), zone_id, details, label)


@delivery_router.get("")
async def get_delivery(db: AsyncSession = Depends(get_db), _: User = Depends(require_perm("site.manage"))):
    """The zones (active or not) and pickup, as the owner keeps them."""
    return await view(db)


@delivery_router.post("/zones")
async def add_zone(data: ZoneIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("site.manage"))):
    if len(await zones(db)) >= MAX_ZONES:
        raise HTTPException(422, f"الموقع ياخد لحد {MAX_ZONES} منطقة توصيل.")
    await _name_free(db, data.name)
    last = await db.scalar(select(func.max(SiteDeliveryZone.position)))
    zone = SiteDeliveryZone(name=data.name, name_en=data.name_en or None, fee=data.fee, free_above=data.free_above,
                            days_min=data.days_min, days_max=data.days_max,
                            active=data.active, position=(last or 0) + 1)
    db.add(zone)
    await db.flush()
    await _audit(db, user, "create", zone.id, {"name": data.name, "fee": str(data.fee)}, f"منطقة توصيل جديدة: {data.name}")
    await db.commit()
    return await view(db)


@delivery_router.put("/zones/order")
async def order_zones(data: OrderIn, db: AsyncSession = Depends(get_db), _: User = Depends(require_perm("site.manage"))):
    rows = {z.id: z for z in await zones(db)}
    if set(data.ids) != set(rows) or len(data.ids) != len(rows):
        raise HTTPException(422, "رتّب كل المناطق مرة واحدة.")
    for i, zone_id in enumerate(data.ids):
        rows[zone_id].position = i + 1
    await db.commit()
    return await view(db)


@delivery_router.put("/zones/{zone_id}")
async def update_zone(zone_id: uuid.UUID, data: ZoneIn, db: AsyncSession = Depends(get_db),
                      user: User = Depends(require_perm("site.manage"))):
    zone = await _zone(db, zone_id)
    await _name_free(db, data.name, zone_id)
    before = zone_view(zone)
    zone.name, zone.name_en, zone.fee, zone.free_above, zone.active = (
        data.name, data.name_en or None, data.fee, data.free_above, data.active)
    zone.days_min, zone.days_max = data.days_min, data.days_max
    await _audit(db, user, "update", zone.id, {"before": before, "after": zone_view(zone)}, f"تعديل منطقة توصيل: {data.name}")
    await db.commit()
    return await view(db)


@delivery_router.delete("/zones/{zone_id}")
async def delete_zone(zone_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("site.manage"))):
    """Orders already placed for the zone keep its name and fee (no foreign key)."""
    zone = await _zone(db, zone_id)
    await _audit(db, user, "delete", zone.id, zone_view(zone), f"حذف منطقة توصيل: {zone.name}")
    await db.delete(zone)
    await db.commit()
    return await view(db)


@delivery_router.put("/pickup")
async def put_pickup(data: PickupIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("site.manage"))):
    from app.platform.settings.models import StoreSetting

    value = json.dumps({"enabled": data.enabled, "address": data.address or None, "address_en": data.address_en or None},
                       ensure_ascii=False)
    row = (await db.execute(select(StoreSetting).where(StoreSetting.key == PICKUP_KEY))).scalar_one_or_none()
    if row is None:
        db.add(StoreSetting(key=PICKUP_KEY, value=value))
    else:
        row.value = value
    await _audit(db, user, "pickup", None, json.loads(value), "الاستلام من المحل" + (" شغال" if data.enabled else " مقفول"))
    await db.commit()
    return await view(db)


@delivery_router.get("/promises")
async def get_promises(db: AsyncSession = Depends(get_db), _: User = Depends(require_perm("site.manage"))):
    return await promises(db)


@delivery_router.put("/promises")
async def put_promises(data: PromisesIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("site.manage"))):
    from app.platform.settings.models import StoreSetting

    clean = {k: getattr(data, k) or None for k in PROMISE_FIELDS}
    value = json.dumps(clean, ensure_ascii=False)
    row = (await db.execute(select(StoreSetting).where(StoreSetting.key == PROMISES_KEY))).scalar_one_or_none()
    if row is None:
        db.add(StoreSetting(key=PROMISES_KEY, value=value))
    else:
        row.value = value
    await _audit(db, user, "promises", None, clean, "الضمان والاسترجاع")
    await db.commit()
    return await promises(db)
