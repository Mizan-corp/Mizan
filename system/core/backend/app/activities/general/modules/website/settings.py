"""What the website module keeps on the settings pages (settings.json): which of the shop's details its site shows,
the first WhatsApp message a visitor finds written, and how orders reach customers. Each is kept where the site reads
it: the shop's details (platform/settings/business_profile.py) and its delivery (platform/site/delivery.py)."""
from __future__ import annotations

from decimal import Decimal
from html import escape
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.framework.settings import Preview, Refused, counted
from app.platform.settings import business_profile
from app.platform.site import delivery
from app.platform.site.service import get_settings

GREETINGS = ("greeting_ar", "greeting_en")
PICKUP = ("pickup", "pickup_place", "pickup_address", "pickup_address_en", "pickup_ready")
WEEK = ("sat", "sun", "mon", "tue", "wed", "thu", "fri")


async def _wears_logo(db: AsyncSession, details: dict[str, str]) -> bool:
    """A site that follows the workspace's look (a switch in the Studio) wears its logo by itself."""
    return bool(details["logo_url"]) and (await get_settings(db)).get("follow_workspace") is True


async def _collecting(db: AsyncSession) -> dict[str, Any]:
    kept = await delivery.pickup(db)
    own = kept["place"] == "other"
    return {"pickup": kept["enabled"], "pickup_place": kept["place"], "pickup_ready": kept["show_ready"],
            "pickup_address": (own and kept["address"]) or "", "pickup_address_en": (own and kept["address_en"]) or ""}


async def values(db: AsyncSession) -> dict[str, Any]:
    details, shown = await business_profile.load(db)
    closed = await delivery.closed_days(db)
    return {**shown, "logo": shown["logo"] or await _wears_logo(db, details), **{key: details[key] for key in GREETINGS},
            **await _collecting(db), "closed_days": ",".join(day for day in WEEK if day in closed),
            **{key: line or "" for key, line in (await delivery.promises(db)).items()}}


async def save(db: AsyncSession, changes: dict[str, Any], user) -> None:
    if greetings := {key: value for key, value in changes.items() if key in GREETINGS}:
        await business_profile.save(db, greetings)
    if changes.get("logo") is False and await _wears_logo(db, (await business_profile.load(db))[0]):
        raise Refused({"logo": ("موقعك واخد شكل النظام، فاللوجو ظاهر فيه. تقدر تغيّر ده من الاستوديو.",
                                "Your website follows the system's look, so it shows the logo. You can change that in the Studio.")})
    if any(key in changes for key in PICKUP):
        await _save_collecting(db, {**await _collecting(db), **{key: changes[key] for key in PICKUP if key in changes}}, user)
    if "closed_days" in changes:
        await delivery.set_closed_days(db, user, [d for d in delivery.WEEKDAYS if d in (changes["closed_days"] or "").split(",")])
    if any(key in changes for key in delivery.PROMISE_FIELDS):
        lines = {**await delivery.promises(db), **{key: (changes[key] or "").strip() for key in delivery.PROMISE_FIELDS if key in changes}}
        await delivery.set_promises(db, user, lines)
    if switches := {key: value for key, value in changes.items() if key in business_profile.DETAILS}:
        await business_profile.show(db, switches)


async def _save_collecting(db: AsyncSession, new: dict[str, Any], user) -> None:
    here, address, address_en = new["pickup_place"] == "shop", new["pickup_address"].strip(), new["pickup_address_en"].strip()
    if new["pickup"] and here and not any(await delivery.shop_address(db)):
        raise Refused({"pickup_place": delivery.NO_SHOP_ADDRESS})
    if new["pickup"] and not here and not address:
        raise Refused({"pickup_address": ("اكتب العنوان اللي العميل هيستلم منه.", "Write the address customers collect from.")})
    await delivery.set_pickup(db, user, enabled=new["pickup"], place=new["pickup_place"], address=address, address_en=address_en,
                              show_ready=new["pickup_ready"])


async def now(db: AsyncSession) -> dict[str, tuple[str, str]]:
    n = len(await delivery.zones(db, active_only=True))
    return {"delivery": (counted(n, "منطقة توصيل واحدة", "منطقتين توصيل", "مناطق توصيل", "منطقة توصيل") if n else "مفيش مناطق توصيل",
                         f"{n} delivery area{'' if n == 1 else 's'}" if n else "No delivery areas")}


async def preview(db: AsyncSession, section: str, values: dict[str, Any], lang: str, user) -> Preview:
    """What a customer chooses from at the checkout: the areas kept, and collecting as it is on the page now."""
    from app.platform.settings import countries

    ar = lang != "en"
    currency = countries.profile(await countries.workspace_country(db))["currency"]["symbol"]["ar" if ar else "en"]

    def line(name: str, under: str, price: Decimal) -> str:
        cost = f"{price:,.2f}".removesuffix(".00") if price else ""
        cost = (f"{cost} {currency}" if ar else f"{currency} {cost}") if cost else "مجاني" if ar else "Free"
        return f"<li><i></i><span><b>{escape(name)}</b>{f'<small>{escape(under)}</small>' if under else ''}</span><em>{escape(cost)}</em></li>"

    lines = []
    for zone in map(delivery.zone_view, await delivery.zones(db, active_only=True)):
        free = Decimal(zone["free_above"]) if zone["free_above"] else None
        under = [delivery.days_text(zone["days_min"], zone["days_max"], lang)]
        if free:
            over = f"{free:,.2f}".removesuffix(".00")
            under.append(f"مجاني من {over} {currency}" if ar else f"free from {currency} {over}")
        lines.append(line(zone["name"] if ar else zone["name_en"] or zone["name"], " · ".join(x for x in under if x), Decimal(zone["fee"])))
    if values["website.pickup"]:
        shop = await delivery.shop_address(db) if values["website.pickup_place"] == "shop" else (values["website.pickup_address"], values["website.pickup_address_en"])
        where = (shop[0] or shop[1] if ar else shop[1] or shop[0]) or ("العنوان مش مكتوب" if ar else "Address not written")
        lines.append(line("استلام من المحل" if ar else "Collect from the shop", where, Decimal(0)))
    empty = "التوصيل بنتفق عليه بعد الطلب." if ar else "Delivery is agreed after the order."
    body = f"<ul>{''.join(lines)}</ul>" if lines else f"<p>{empty}</p>"
    return Preview(f"""<!doctype html><html lang="{'ar' if ar else 'en'}" dir="{'rtl' if ar else 'ltr'}"><meta charset="utf-8"><style>
body{{margin:0;padding:5mm;font:14px/1.6 "IBM Plex Sans Arabic",system-ui,sans-serif;color:#1c1917;background:#fff}}
h1{{font-size:15px;margin:0 0 3mm}}ul{{list-style:none;margin:0;padding:0;display:grid;gap:2mm}}p{{margin:0}}
li{{display:flex;gap:3mm;align-items:start;border:1px solid #d6d3d1;border-radius:2.5mm;padding:2.5mm 3mm}}
i{{flex:none;width:4mm;height:4mm;border:1px solid #78716c;border-radius:50%;margin-top:1mm}}span{{flex:1;min-width:0;overflow-wrap:anywhere}}
b{{font-weight:600}}small{{display:block;color:#57534e;font-size:12.5px}}em{{font-style:normal;white-space:nowrap}}
</style><h1>{'هتستلم إزاي؟' if ar else 'How will you get it?'}</h1>{body}</html>""", 95)
