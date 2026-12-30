"""The messages the shop sends a customer about a website order, in Arabic and in English
(framework/messages.py). Every screen that offers them, and the queue, take them from here."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.language import customer_lang
from app.framework.messages import LANGS, Message, Messages, Ready
from app.framework.stages import stages_for
from app.platform.messaging import queue
from app.platform.settings import countries
from app.platform.settings.countries import money
from app.platform.settings.shop_name import shop_of
from app.platform.tenancy.context import bound_tenant_id

RECORD = "website_order"

_AR, _EN = "أهلاً[ {customer}][، معاك {shop}].", "Hello[ {customer}][, this is {shop}]."
WORDS = (
    Message("order.received", "وصلنا الطلب", "We got it",
            f"{_AR} طلبك وصلنا، ورقمه {{ref}}[، والمطلوب عند الاستلام {{due}}]. هنراجعه ونأكّده معاك قريب.",
            f"{_EN} We got your order {{ref}}.[ Amount due when you receive it: {{due}}.] "
            "We will review it and confirm it with you soon.", on=True),
    Message("order.confirmed", "اتأكد الطلب", "Order confirmed",
            f"{_AR} طلبك رقم {{ref}} اتأكد وبنجهّزه، وهنبلّغك أول ما يخرج.",
            f"{_EN} Your order {{ref}} is confirmed and we are preparing it. We will let you know as soon as it leaves.", on=True),
    Message("order.out", "خرج للتوصيل", "Out for delivery",
            f"{_AR} طلبك رقم {{ref}} خرج للتوصيل وهيوصلك قريب.[ المطلوب عند الاستلام {{due}}.]",
            f"{_EN} Your order {{ref}} is out for delivery and will reach you soon.[ Amount due on delivery: {{due}}.]",
            on=True, lasts=timedelta(hours=12)),
    Message("order.pickup", "جاهز للاستلام", "Ready for pickup",
            f"{_AR} طلبك رقم {{ref}} جاهز، تقدر تيجي تستلمه في الوقت اللي يناسبك.[ المطلوب عند الاستلام {{due}}.]",
            f"{_EN} Your order {{ref}} is ready. You can pick it up whenever suits you.[ Amount due on pickup: {{due}}.]",
            on=True, lasts=timedelta(days=4)),
    Message("order.about", "تواصل عادي", "Just get in touch",
            f"{_AR} بخصوص طلبك رقم {{ref}} من موقعنا.", f"{_EN} About your order {{ref}} from our website."),
)


def fits(status: str, delivery_type: str | None, first: str) -> str:
    """The message that fits an order at `status`."""
    if status == first:
        return "order.received"
    if status in ("confirmed", "preparing"):
        return "order.confirmed"
    if status == "out_for_delivery":
        return "order.out" if (delivery_type or "delivery") == "delivery" else "order.pickup"
    return "order.about"


async def ready_of(db: AsyncSession, orders, stages: list[dict] | None = None) -> dict[uuid.UUID, Ready]:
    first = (stages if stages is not None else await stages_for(db, RECORD))[0]["id"]
    country = await countries.workspace_country(db)
    shop = {lang: (await shop_of(db, lang))["name"] for lang in LANGS}

    def values(o, lang: str) -> dict[str, str | None]:
        due = o.payment_method == "cod" and o.payment_status != "paid"
        return {"customer": (o.customer_name or "").strip(), "shop": shop[lang], "ref": o.order_number,
                "due": money.format(money.exact(o.total_amount), lang, country=country) if due else None}

    return {o.id: Ready(
        customer=o.customer_name or "", phone=o.customer_phone, ref=o.order_number, link=f"/website/orders?order={o.id}",
        lang=customer_lang(o.customer_name, o.delivery_address, o.notes),
        # A message about a stage the order hasn't reached is never offered.
        says=tuple(dict.fromkeys((fits(o.status, o.delivery_type, first), "order.received", "order.about"))),
        values={lang: values(o, lang) for lang in LANGS}) for o in orders}


async def _ready(db: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, Ready]:
    from app.activities.general.modules.storefront.models import StorefrontOrder as O

    return await ready_of(db, (await db.execute(
        select(O).where(O.tenant_id == bound_tenant_id(), O.id.in_(ids)))).scalars().all())


async def messages_of(db: AsyncSession, orders, stages: list[dict] | None = None) -> dict[uuid.UUID, dict]:
    """What the screens offer to send about each of `orders`."""
    return await queue.written(db, MESSAGES, await ready_of(db, orders, stages))


async def _unfinished(db: AsyncSession) -> bool:
    from app.platform.site.arrivals import unfinished_orders

    return await unfinished_orders(db, bound_tenant_id(), await stages_for(db, RECORD)) > 0


MESSAGES = Messages(
    record=RECORD, permission="site.orders", messages=WORDS, ready=_ready, unfinished=_unfinished, title="رسايل طلبات الموقع", title_en="Website order messages",
    sample={"ar": {"customer": "نهى محمد", "ref": "ORD-1042", "due": "445 ج.م"}, "en": {"customer": "Noha Mohamed", "ref": "ORD-1042", "due": "445 EGP"}})
