"""Delivery zones, fees and pickup (ADR-020 P2-D4).

The owner keeps here where the shop delivers and what it costs: one row per zone (its name in
both languages, its fee, an optional subtotal from which delivery is free, on/off and its place
in the list) and one setting for collecting at the shop. The visitor checkout reads the active
zones and pickup through `checkout_options` and charges through `delivery_charge`, both on the
server: the fee a visitor pays is never a posted number.

A workspace with no active zone and pickup off keeps the checkout it had. Such an order has no fee because
nobody set one, so the customer reads that delivery is agreed with the shop, never that it is free.
"""
from __future__ import annotations

import json
import uuid
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.auth.models.user import User
from app.platform.site.models import SiteDeliveryZone

# {"enabled", "place", "address", "address_en", "show_ready"}: on the settings page these are pickup, pickup_place,
# pickup_address, pickup_address_en and pickup_ready.
PICKUP_KEY = "site_pickup"
# The days of the week the shop doesn't deliver (sf6 trial): delivery dates skip them. Empty by
# default, so the dates are calendar days from today, as allwirya.live counts them.
CALENDAR_KEY = "site_delivery_calendar"
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")  # date.weekday() order
Weekday = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
# The shop's warranty and returns lines on every product page (sf2 trial gap c), in both
# languages; empty lines are not shown. A product's own warranty (products.warranty) wins.
PROMISES_KEY = "site_promises"
PROMISE_FIELDS = ("warranty", "warranty_en", "returns", "returns_en")
MAX_ZONES = 50
MONEY_MAX = Decimal("9999999999")
NO_ZONE = "المنطقة دي مش موجودة."
NO_REGION = "المحافظة دي مش من محافظات البلد."
NO_SHOP_ADDRESS = ("اكتب عنوان المحل في «بيانات المحل» الأول، أو اختار عنوان تاني.", "Write the shop's address in Shop details first, or choose another address.")
ZONE_TAKEN = "فيه منطقة بنفس الاسم «{name}»."

delivery_router = APIRouter(prefix="/site/delivery", tags=["Site delivery"])


class ZoneIn(BaseModel):
    model_config = {"str_strip_whitespace": True}
    # A zone is one of the country's governorates (`region`, the profile's id: its names come from
    # the profile unless the owner writes their own), or an area of the owner's own with a name.
    name: str | None = Field(None, max_length=128)
    name_en: str | None = Field(None, max_length=128)
    region: str | None = Field(None, max_length=16)
    fee: Decimal = Field(Decimal("0"), ge=0, le=MONEY_MAX, decimal_places=2)
    free_above: Decimal | None = Field(None, gt=0, le=MONEY_MAX, decimal_places=2)
    active: bool = True
    # How long a delivery there takes, in days: both empty when the shop doesn't say, 0 for the
    # same day; one of them alone is that many days.
    days_min: int | None = Field(None, ge=0, le=60)
    days_max: int | None = Field(None, ge=0, le=60)

    @model_validator(mode="after")
    def _named(self):
        if not self.name and not self.region:
            raise ValueError("اكتب اسم المنطقة أو اختار المحافظة.")
        return self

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
    # «اعرض مدة التجهيز للاستلام»: off, pickup says «هنبلغك لما طلبك يجهز» instead of a time.
    show_ready: bool = True
    address: str | None = Field(None, max_length=300)
    address_en: str | None = Field(None, max_length=300)

    @model_validator(mode="after")
    def _address_when_on(self):
        if self.enabled and not (self.address or self.address_en):
            raise ValueError("اكتب عنوان المحل اللي العميل هيستلم منه.")
        return self


class CalendarIn(BaseModel):
    # At most six: the shop delivers on at least one day of the week.
    closed_days: list[Weekday] = Field(default_factory=list, max_length=6)

    @model_validator(mode="after")
    def _once_each(self):
        self.closed_days = [d for d in WEEKDAYS if d in set(self.closed_days)]
        return self


def _money(v) -> str:
    return str(Decimal(str(v)).quantize(Decimal("0.01")))


def zone_view(z: SiteDeliveryZone) -> dict:
    return {"id": str(z.id), "name": z.name, "name_en": z.name_en, "region": getattr(z, "region", None),
            "fee": _money(z.fee),
            "free_above": _money(z.free_above) if z.free_above is not None else None,
            "active": z.active, "position": z.position,
            "days_min": getattr(z, "days_min", None), "days_max": getattr(z, "days_max", None)}


async def zones(db: AsyncSession, *, active_only: bool = False) -> list[SiteDeliveryZone]:
    q = select(SiteDeliveryZone).order_by(SiteDeliveryZone.position, SiteDeliveryZone.created_at)
    if active_only:
        q = q.where(SiteDeliveryZone.active.is_(True))
    return list((await db.execute(q)).scalars().all())


async def _kept(db: AsyncSession, key: str) -> dict:
    """What is kept under `key`; anything unreadable is empty."""
    from app.platform.settings.models import StoreSetting

    raw = await db.scalar(select(StoreSetting.value).where(StoreSetting.key == key))
    try:
        value = json.loads(raw) if raw else {}
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


async def _keep(db: AsyncSession, user, key: str, value: dict, what: str, label: str) -> None:
    from app.platform.settings.branding import upsert_setting

    await upsert_setting(db, key, json.dumps(value, ensure_ascii=False))
    await _audit(db, user, what, None, value, label)


async def shop_address(db: AsyncSession) -> tuple[str, str]:
    """The shop's address in its details, in Arabic and in English."""
    from app.platform.settings import business_profile

    details, _ = await business_profile.load(db)
    return details["address"].strip(), details["address_en"].strip()


async def pickup(db: AsyncSession) -> dict:
    """Whether customers can collect, and where. `place` "shop": the shop's address, as its details have it now."""
    value = await _kept(db, PICKUP_KEY)
    written = value.get("address") or value.get("address_en")
    place = value["place"] if value.get("place") in ("shop", "other") else "other" if written else "shop"
    address, address_en = await shop_address(db) if place == "shop" else (value.get("address"), value.get("address_en"))
    return {"enabled": value.get("enabled") is True, "place": place, "address": address or None, "address_en": address_en or None,
            # Absent on shops saved before the switch: on, as they behaved.
            "show_ready": value.get("show_ready") is not False}


async def set_pickup(db: AsyncSession, user, *, enabled: bool, place: str, address: str | None, address_en: str | None, show_ready: bool) -> None:
    """Keep how customers collect; the caller commits. The shop's address isn't copied: it is read where it is."""
    here = place == "shop"
    await _keep(db, user, PICKUP_KEY, {"enabled": enabled, "place": place, "address": None if here else address or None,
                                       "address_en": None if here else address_en or None, "show_ready": show_ready},
                "pickup", "الاستلام من المحل" + (" شغال" if enabled else " مقفول"))


async def set_closed_days(db: AsyncSession, user, days: list[str]) -> None:
    await _keep(db, user, CALENDAR_KEY, {"closed_days": days}, "calendar", "أيام من غير توصيل")


async def set_promises(db: AsyncSession, user, lines: dict[str, str | None]) -> None:
    await _keep(db, user, PROMISES_KEY, {k: lines.get(k) or None for k in PROMISE_FIELDS}, "promises", "الضمان والاسترجاع")


async def closed_days(db: AsyncSession) -> list[str]:
    """The weekdays the shop doesn't deliver ("fri", ...), in week order."""
    days = (await _kept(db, CALENDAR_KEY)).get("closed_days")
    days = {d for d in days if d in WEEKDAYS} if isinstance(days, list) else set()
    return [d for d in WEEKDAYS if d in days][:6]


async def calendar(db: AsyncSession) -> dict:
    """What the delivery dates are counted from: today in the time zone of the workspace's country
    profile (E1-03; Egypt: Africa/Cairo), on the platform clock, and the closed weekdays."""
    from zoneinfo import ZoneInfo

    from app.platform.settings import countries
    from app.platform.tenancy import clock

    zone = await countries.workspace_time_zone(db)
    today = clock.now().astimezone(ZoneInfo(zone)).date()
    return {"today": today.isoformat(), "closed": await closed_days(db)}


async def promises(db: AsyncSession) -> dict:
    """{warranty, warranty_en, returns, returns_en}: each the owner's text or None."""
    value = await _kept(db, PROMISES_KEY)
    return {k: (value.get(k).strip()[:160] or None) if isinstance(value.get(k), str) else None for k in PROMISE_FIELDS}


async def view(db: AsyncSession) -> dict:
    return {"zones": [zone_view(z) for z in await zones(db)], "pickup": await pickup(db),
            "closed_days": await closed_days(db)}


async def checkout_options(db: AsyncSession, lead: dict | None = None) -> dict | None:
    """What the checkout offers: the active zones (in the owner's order) and pickup. None when
    there is neither, and delivery is agreed with the shop after the order.

    `lead` is how long the order takes to get ready before it can leave (`order_lead`): with it,
    each zone's days are the order's delivery window (`with_lead`), so every page that prints a
    zone's days prints the window, and the options carry `lead` for the pickup line.

    Each zone carries the `calendar` its days are counted on, so the same zone prints dates
    («يصلك بين الأحد، 27 ديسمبر والأربعاء، 30 ديسمبر») wherever it goes: the product page, the cart
    line and the checkout."""
    active = await zones(db, active_only=True)
    shop = await pickup(db)
    if not active and not shop["enabled"]:
        return None
    cal = await calendar(db)
    out = {"zones": [{**with_lead(zone_view(z), lead), "calendar": cal} for z in active],
           "pickup": shop if shop["enabled"] else None, "calendar": cal}
    if lead:
        out["lead"] = lead
    return out


async def order_lead(db: AsyncSession, tenant_id, lines) -> dict | None:
    """How long an order of `lines` ((product id, quantity), ...) takes to get ready: None when
    every line is served from stock (inventory.storefront.stock.order_lead)."""
    from app.activities.general.modules.inventory.storefront.stock import order_lead as _lead

    return await _lead(db, tenant_id, lines)


# ── Delivery days, as the shop's pages say them (sf3 trial) ─────────────────────────────────

PHONE_DELIVERY = ("ميعاد التوصيل بنأكده معاك في التليفون", "We confirm the delivery date with you by phone")
PHONE_PICKUP = ("ميعاد الاستلام بنأكده معاك في التليفون", "We confirm the pickup date with you by phone")
NOTIFY_PICKUP = ("هنبلغك لما طلبك يجهز", "We'll tell you when it's ready")
AR_WEEKDAYS = ("الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد")
EN_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
AR_MONTHS = ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر",
             "نوفمبر", "ديسمبر")
EN_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
             "November", "December")


def _ar(lang) -> bool:
    return str(lang or "").split("-")[0] == "ar"


def _days(days_min, days_max) -> tuple[int, int] | None:
    try:
        lo = int(days_min) if days_min is not None else None
        hi = int(days_max) if days_max is not None else lo
    except (TypeError, ValueError):
        return None
    if lo is None and hi is None:
        return None
    lo = hi if lo is None else lo
    return (lo, hi) if lo <= hi else (hi, lo)


def days_span(lo: int, hi: int, lang: str) -> str:
    """A number of days the way allwirya.live writes it: «يوم»، «يومين»، «3 أيام»، «11 يوم»، and a
    range «1–2 أيام» / «10–14 يوم» (the noun agrees with the last number); "1 day", "1–2 days"."""
    if not _ar(lang):
        return f"{lo}\u2013{hi} days" if lo != hi else ("1 day" if hi == 1 else f"{hi} days")
    noun = "أيام" if hi <= 10 else "يوم"
    if lo != hi:
        return f"{lo}\u2013{hi} {noun}"
    if hi == 1:
        return "يوم"
    if hi == 2:
        return "يومين"
    return f"{hi} {noun}"


def days_text(days_min, days_max, lang: str) -> str:
    """How long a delivery takes; "" when not said. «يصلك في نفس اليوم», «يصلك خلال يومين»,
    «يصلك خلال 1–2 أيام»; "Arrives the same day", "Arrives in 1–2 days"."""
    d = _days(days_min, days_max)
    if d is None:
        return ""
    lo, hi = d
    ar = _ar(lang)
    if hi == 0:
        return "يصلك في نفس اليوم" if ar else "Arrives the same day"
    if lo == 0 and hi == 1:
        return "يصلك في نفس اليوم أو تاني يوم" if ar else "Arrives the same or the next day"
    lo = lo or hi
    return (f"يصلك خلال {days_span(lo, hi, lang)}" if ar else f"Arrives in {days_span(lo, hi, lang)}")


def with_lead(zone: dict, lead: dict | None) -> dict:
    """The zone as an order that needs `lead` sees it: its days are the preparation time plus the
    zone's own (2–4 = 1–2 to get ready + 1–2 on the road). A preparation time nobody set promises
    no day: the days go and `by_phone` says the date is confirmed by phone. A zone without days
    stays without days."""
    if not lead:
        return zone
    out = dict(zone)
    if lead.get("unknown"):
        out["days_min"] = out["days_max"] = None
        out["by_phone"] = True
        return out
    d = _days(zone.get("days_min"), zone.get("days_max"))
    if d is not None:
        out["days_min"], out["days_max"] = d[0] + int(lead["days_min"]), d[1] + int(lead["days_max"])
    return out


def open_day(today: date, n: int, closed=()) -> date:
    """The day a delivery `n` days from `today` arrives: the n-th day after today the shop
    delivers (today itself for 0, or the next day it delivers when today is closed)."""
    shut = {WEEKDAYS.index(d) for d in closed if d in WEEKDAYS}
    if len(shut) >= 7:
        shut = set()
    d, left = today, max(int(n), 0)
    if not left:
        while d.weekday() in shut:
            d += timedelta(days=1)
        return d
    while left:
        d += timedelta(days=1)
        if d.weekday() not in shut:
            left -= 1
    return d


def window_dates(zone: dict) -> tuple[date, date, date] | None:
    """(today, first day, last day) of the zone's window on its `calendar`; None when the zone
    has no days or no calendar."""
    cal = zone.get("calendar")
    d = _days(zone.get("days_min"), zone.get("days_max"))
    if not isinstance(cal, dict) or d is None:
        return None
    try:
        today = date.fromisoformat(str(cal.get("today")))
    except ValueError:
        return None
    closed = cal.get("closed") if isinstance(cal.get("closed"), list) else ()
    return today, open_day(today, d[0], closed), open_day(today, d[1], closed)


def day_name(d: date, lang: str) -> str:
    """«الأحد، 27 ديسمبر» / "Sunday 27 December" (allwirya.live's day format)."""
    if _ar(lang):
        return f"{AR_WEEKDAYS[d.weekday()]}، {d.day} {AR_MONTHS[d.month - 1]}"
    return f"{EN_WEEKDAYS[d.weekday()]} {d.day} {EN_MONTHS[d.month - 1]}"


def dates_text(today: date, a: date, b: date, lang: str) -> str:
    """«يصلك بين الأحد، 27 ديسمبر والأربعاء، 30 ديسمبر» / "Arrives Sunday 27 December – Wednesday
    30 December"; one day «يصلك الأحد، 27 ديسمبر»; today «يصلك النهارده»."""
    ar = _ar(lang)
    if a == b == today:
        return "يصلك النهارده" if ar else "Arrives today"
    if a == b:
        return f"يصلك {day_name(a, lang)}" if ar else f"Arrives {day_name(a, lang)}"
    return (f"يصلك بين {day_name(a, lang)} و{day_name(b, lang)}" if ar
            else f"Arrives {day_name(a, lang)} – {day_name(b, lang)}")


def short_dates(a: date, b: date, lang: str) -> str:
    """«27–30 ديسمبر», «30 ديسمبر – 2 يناير», "27–30 Dec"."""
    month = (lambda d: AR_MONTHS[d.month - 1]) if _ar(lang) else (lambda d: EN_MONTHS[d.month - 1][:3])
    if a == b:
        return f"{a.day} {month(a)}"
    if (a.year, a.month) == (b.year, b.month):
        return f"{a.day}\u2013{b.day} {month(b)}"
    return f"{a.day} {month(a)} \u2013 {b.day} {month(b)}"


def zone_days_text(zone: dict, lang: str, short: bool = False) -> str:
    """The days line under a zone: the dates of the window (the day count with the dates in
    brief where space is short: the cart line), the days alone when the zone carries no
    calendar, or that the date is confirmed by phone."""
    if zone.get("by_phone"):
        return PHONE_DELIVERY[0 if _ar(lang) else 1]
    win = window_dates(zone)
    if win is None:
        return days_text(zone.get("days_min"), zone.get("days_max"), lang)
    today, a, b = win
    if not short:
        return dates_text(today, a, b, lang)
    if a == b == today:
        return "يصلك النهارده" if _ar(lang) else "Arrives today"
    return f"{zone_count_text(zone, lang)} ({short_dates(a, b, lang)})"


def zone_count_text(zone: dict, lang: str) -> str:
    """The day count under a zone's dates on the product page, as allwirya.live shows it (sf8
    trial): «يصلك خلال 2–5 أيام», counted in calendar days to the dates. "" when the date is
    confirmed by phone, when the zone has no calendar (its line is the count already) and when it
    arrives today («يصلك النهارده» says it)."""
    if zone.get("by_phone"):
        return ""
    win = window_dates(zone)
    if win is None:
        return ""
    today, a, b = win
    if a == b == today:
        return ""
    return days_text((a - today).days, (b - today).days, lang)


def pickup_days_text(lead: dict | None, lang: str, pickup: dict | None = None) -> str:
    """When an order that needs `lead` can be picked up; "" when it is ready at once. When the
    owner turned «اعرض مدة التجهيز للاستلام» off: «هنبلغك لما طلبك يجهز», whatever the lead."""
    if isinstance(pickup, dict) and pickup.get("show_ready") is False:
        return NOTIFY_PICKUP[0 if _ar(lang) else 1]
    if not lead:
        return ""
    if lead.get("unknown"):
        return PHONE_PICKUP[0 if _ar(lang) else 1]
    lo, hi = int(lead["days_min"]), int(lead["days_max"])
    if hi == 0:
        return ""
    lo = lo or hi
    return (f"جاهز للاستلام خلال {days_span(lo, hi, lang)}" if _ar(lang)
            else f"Ready to pick up in {days_span(lo, hi, lang)}")


def zone_fee(zone: dict, subtotal: Decimal) -> Decimal:
    """The fee of one zone (as `zone_view` gives it) for an order of `subtotal`."""
    free_above = zone.get("free_above")
    if free_above is not None and subtotal >= Decimal(str(free_above)):
        return Decimal("0")
    return Decimal(str(zone.get("fee") or 0)).quantize(Decimal("0.01"))


def delivery_charge(options: dict | None, choice: str | None, subtotal: Decimal) -> dict | None:
    """The delivery a posted `choice` ("zone:<id>" or "pickup") buys: {type, zone_id, zone_name,
    zone_name_en, fee}. None when the choice is not one the checkout offers (an inactive, deleted or made-up
    zone, or pickup while it is off). With no options at all, delivery to be agreed: no zone, no fee."""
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


async def _names(db: AsyncSession, data: ZoneIn) -> tuple[str, str | None]:
    """The zone's names: the owner's, else its governorate's from the workspace's country profile.
    422 for a region the profile doesn't have."""
    if not data.region:
        return data.name, data.name_en or None
    from app.platform.settings import countries

    region = countries.region(await countries.workspace_country(db), data.region)
    if region is None:
        raise HTTPException(422, NO_REGION)
    return data.name or region["ar"], data.name_en or region["en"]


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
async def get_delivery(db: AsyncSession = Depends(get_db), _: User = Depends(require_perm("site.settings"))):
    """The zones (active or not) and pickup, as the owner keeps them."""
    return await view(db)


@delivery_router.post("/zones")
async def add_zone(data: ZoneIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("site.settings"))):
    if len(await zones(db)) >= MAX_ZONES:
        raise HTTPException(422, f"الموقع ياخد لحد {MAX_ZONES} منطقة توصيل.")
    name, name_en = await _names(db, data)
    await _name_free(db, name)
    last = await db.scalar(select(func.max(SiteDeliveryZone.position)))
    zone = SiteDeliveryZone(name=name, name_en=name_en, region=data.region or None, fee=data.fee,
                            free_above=data.free_above, days_min=data.days_min, days_max=data.days_max,
                            active=data.active, position=(last or 0) + 1)
    db.add(zone)
    await db.flush()
    await _audit(db, user, "create", zone.id, {"name": name, "fee": str(data.fee)}, f"منطقة توصيل جديدة: {name}")
    await db.commit()
    return await view(db)


@delivery_router.put("/zones/order")
async def order_zones(data: OrderIn, db: AsyncSession = Depends(get_db), _: User = Depends(require_perm("site.settings"))):
    rows = {z.id: z for z in await zones(db)}
    if set(data.ids) != set(rows) or len(data.ids) != len(rows):
        raise HTTPException(422, "رتّب كل المناطق مرة واحدة.")
    for i, zone_id in enumerate(data.ids):
        rows[zone_id].position = i + 1
    await db.commit()
    return await view(db)


@delivery_router.put("/zones/{zone_id}")
async def update_zone(zone_id: uuid.UUID, data: ZoneIn, db: AsyncSession = Depends(get_db),
                      user: User = Depends(require_perm("site.settings"))):
    zone = await _zone(db, zone_id)
    name, name_en = await _names(db, data)
    await _name_free(db, name, zone_id)
    before = zone_view(zone)
    zone.name, zone.name_en, zone.region, zone.fee, zone.free_above, zone.active = (
        name, name_en, data.region or None, data.fee, data.free_above, data.active)
    zone.days_min, zone.days_max = data.days_min, data.days_max
    await _audit(db, user, "update", zone.id, {"before": before, "after": zone_view(zone)}, f"تعديل منطقة توصيل: {name}")
    await db.commit()
    return await view(db)


@delivery_router.delete("/zones/{zone_id}")
async def delete_zone(zone_id: uuid.UUID, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("site.settings"))):
    """Orders already placed for the zone keep its name and fee (no foreign key)."""
    zone = await _zone(db, zone_id)
    await _audit(db, user, "delete", zone.id, zone_view(zone), f"حذف منطقة توصيل: {zone.name}")
    await db.delete(zone)
    await db.commit()
    return await view(db)


@delivery_router.put("/pickup")
async def put_pickup(data: PickupIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("site.settings"))):
    # The shop's own address stays its own: when it changes in the shop's details, it changes here too.
    ar, en = await shop_address(db)
    shops = (data.address or "") == ar and (data.address_en or "") in ("", en)
    place = "shop" if shops or not (data.address or data.address_en) else "other"
    await set_pickup(db, user, enabled=data.enabled, place=place, address=data.address, address_en=data.address_en, show_ready=data.show_ready)
    await db.commit()
    return await view(db)


@delivery_router.put("/calendar")
async def put_calendar(data: CalendarIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("site.settings"))):
    """The weekdays the shop doesn't deliver: the delivery dates skip them."""
    await set_closed_days(db, user, data.closed_days)
    await db.commit()
    return await view(db)


@delivery_router.get("/promises")
async def get_promises(db: AsyncSession = Depends(get_db), _: User = Depends(require_perm("site.settings"))):
    return await promises(db)


@delivery_router.put("/promises")
async def put_promises(data: PromisesIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("site.settings"))):
    await set_promises(db, user, {k: getattr(data, k) for k in PROMISE_FIELDS})
    await db.commit()
    return await promises(db)
