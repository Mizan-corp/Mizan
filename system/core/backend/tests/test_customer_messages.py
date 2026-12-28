"""The words of the messages to customers (framework/messages.py) and the order's (platform/site/order_messages.py)."""
import asyncio
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.framework import messages as M
from app.platform.site import order_messages as orders

STAGES = [{"id": "pending"}, {"id": "confirmed"}]


def test_an_optional_part_stays_only_with_all_its_values():
    body = "a[ {x}][ {x}{y}]."
    assert M.fill(body, {}) == "a."
    assert M.fill(body, {"x": "1"}) == "a 1."
    assert M.fill(body, {"x": "1", "y": "2"}) == "a 1 12."
    # What a customer or the team typed is never read as a field or a part.
    assert M.fill(body, {"x": "{y} [z]"}) == "a {y} [z]."


def test_every_message_says_the_same_fields_in_both_languages():
    sources = dict(M._sources())
    assert {s.record for s in sources.values()} == {"website_order", "repair_ticket"}
    ids = [m.id for s in sources.values() for m in s.messages]
    assert len(ids) == len(set(ids))
    for source in sources.values():
        for m in source.messages:
            assert sorted(M._FIELD.findall(m.ar)) == sorted(M._FIELD.findall(m.en)), m.id
            assert m.name and m.name_en and len(m.id) <= 64


async def _ready(**over) -> dict:
    order = SimpleNamespace(**{
        "id": uuid.uuid4(), "customer_name": "منى علي", "customer_phone": "01012345678", "delivery_address": None, "notes": None,
        "order_number": "ORD-202612-4919", "status": "pending", "delivery_type": "delivery", "total_amount": "1855.00",
        "payment_method": "cod", "payment_status": "unpaid", **over})
    names = {"ar": {"name": "وريا"}, "en": {"name": "Wirya"}}
    with (patch.object(orders.countries, "workspace_country", AsyncMock(return_value="EG")),
          patch.object(orders, "shop_of", AsyncMock(side_effect=lambda _, lang: names[lang]))):
        ready = (await orders.ready_of(None, [order], STAGES))[order.id]
    first = orders.MESSAGES.get(ready.says[0])
    return {"id": first.id, "ar": first.text("ar", ready.values), "en": first.text("en", ready.values), "says": ready.says}


def _said(**over) -> dict:
    return asyncio.run(_ready(**over))


@pytest.mark.parametrize(("over", "id_", "ar", "en"), [
    ({}, "order.received",
     "طلبك وصلنا، ورقمه ORD-202612-4919، والمطلوب عند الاستلام 1,855 ج.م. هنراجعه ونأكّده معاك قريب.",
     "We got your order ORD-202612-4919. Amount due when you receive it: 1,855 EGP. We will review it and confirm it with you soon."),
    ({"payment_status": "paid"}, "order.received",
     "طلبك وصلنا، ورقمه ORD-202612-4919. هنراجعه ونأكّده معاك قريب.",
     "We got your order ORD-202612-4919. We will review it and confirm it with you soon."),
    ({"status": "preparing"}, "order.confirmed",
     "طلبك رقم ORD-202612-4919 اتأكد وبنجهّزه، وهنبلّغك أول ما يخرج.",
     "Your order ORD-202612-4919 is confirmed and we are preparing it. We will let you know as soon as it leaves."),
    ({"status": "out_for_delivery"}, "order.out",
     "طلبك رقم ORD-202612-4919 خرج للتوصيل وهيوصلك قريب. المطلوب عند الاستلام 1,855 ج.م.",
     "Your order ORD-202612-4919 is out for delivery and will reach you soon. Amount due on delivery: 1,855 EGP."),
    ({"status": "out_for_delivery", "delivery_type": "pickup"}, "order.pickup",
     "طلبك رقم ORD-202612-4919 جاهز، تقدر تيجي تستلمه في الوقت اللي يناسبك. المطلوب عند الاستلام 1,855 ج.م.",
     "Your order ORD-202612-4919 is ready. You can pick it up whenever suits you. Amount due on pickup: 1,855 EGP."),
    ({"status": "completed"}, "order.about",
     "بخصوص طلبك رقم ORD-202612-4919 من موقعنا.", "About your order ORD-202612-4919 from our website."),
])
def test_an_orders_message_fits_where_it_stands(over, id_, ar, en):
    said = _said(**over)
    assert said["id"] == id_
    assert said["ar"] == f"أهلاً منى علي، معاك وريا. {ar}"
    assert said["en"] == f"Hello منى علي, this is Wirya. {en}"


def test_a_stage_the_order_has_not_reached_is_never_offered():
    assert _said()["says"] == ("order.received", "order.about")
    assert _said(status="confirmed")["says"] == ("order.confirmed", "order.received", "order.about")
