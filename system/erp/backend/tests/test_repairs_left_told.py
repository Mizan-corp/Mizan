"""What is left to pay, told to a customer who paid before the invoice: at the end of the message that the device is ready,
and under the price on the site's tracking page. Nobody else reads anything new."""
import uuid
from decimal import Decimal as D

import pytest

from app.activities.general.modules.repairs import tracking
from app.activities.general.modules.repairs.service import LADDER
from app.platform.site import render
from tests.test_money_flows_sales import cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_record_sale import _in_shop
from tests.test_repairs_bill import Desk, _shop
from tests.test_repairs_branch_told import _ready_words
from tests.test_repairs_deposit import _back, _take
from tests.test_repairs_inspection import _ask

READY, READY_EN = "جاهز، تقدر تيجي تستلمه.", "is ready. You can come and pick it up."


async def _page(env, desk) -> dict | None:
    return (await _in_shop(env, lambda s: tracking.visitor_view(s, uuid.UUID(desk.ticket[1:]))))["paid"]


async def test_the_ready_message_ends_with_what_is_left():
    env = await _shop()
    desk = await Desk(env).book("1850")
    await desk.ready()
    assert (await _ready_words(desk))["text"].endswith(READY), "nothing paid: it says what it always said"
    await _take(desk, "100")
    said = await _ready_words(desk)
    assert said["text"].endswith(f"{READY} دفعت 100 ج.م، والباقي عليك 1,750 ج.م.")
    assert said["text_en"].endswith(f"{READY_EN} You’ve paid 100 EGP. 1,750 EGP is left to pay.")
    await _take(desk, "1750")
    said = await _ready_words(desk)
    assert said["text"].endswith(f"{READY} دفعت المبلغ كله، ومفيش حاجة باقية عليك.")
    assert said["text_en"].endswith(f"{READY_EN} You’ve paid in full, so there is nothing left to pay.")
    await desk.price("1800")
    said = await _ready_words(desk)
    assert said["text"].endswith(f"{READY} ليك عندنا 50 ج.م.") and said["text_en"].endswith(f"{READY_EN} We owe you 50 EGP.")
    # Given back in full: nothing was paid any more.
    await desk.by("boss").ok("POST", f"{desk.ticket}/deposits/give-back", **_back(desk))
    assert (await _ready_words(desk))["text"].endswith(READY)


async def test_nothing_is_said_of_a_price_they_did_not_agree_to():
    desk = await Desk(await _shop()).book()
    await _take(desk, "100")
    await desk.ready()
    assert (await _ready_words(desk))["text"].endswith(READY), "no price yet"
    for answer in (None, "declined"):
        await _ask(desk, "1850", answer)
        assert (await _ready_words(desk))["text"].endswith(READY), answer


async def test_the_page_says_what_was_paid_at_every_stage_until_there_is_an_invoice():
    env = await _shop()
    desk = await Desk(env).book()
    assert await _page(env, desk) is None
    await _take(desk, "100")
    seen = await _page(env, desk)
    assert (seen["amount"], seen["left"]) == (100, None), "no price: only what was paid"
    await desk.price("1850")
    seen = await _page(env, desk)
    assert (seen["amount"], seen["left"], seen["currency"]) == (100, 1750, "EGP")
    await desk.ready()
    assert (await _page(env, desk))["left"] == 1750
    await desk.ok("POST", f"{desk.ticket}/invoice", **desk.bill())
    assert await _page(env, desk) is None, "the invoice says it"


async def test_a_cancelled_ticket_leaves_nothing_to_pay():
    env = await _shop()
    desk = await Desk(env).book("1850")
    await _take(desk, "100")
    await desk.ok("POST", f"{desk.ticket}/cancel", held="later")
    seen = await _page(env, desk)
    assert (seen["amount"], seen["left"]) == (100, None)


@pytest.mark.parametrize(("left", "ar", "en"), [
    (D("1750"), "الباقي عليك: <bdi>1,750 ج.م</bdi>", "Left to pay: <bdi>1,750 EGP</bdi>"), (D(0), "مدفوع بالكامل", "Paid in full"),
    (D(-50), "ليك عندنا: <bdi>50 ج.م</bdi>", "We owe you: <bdi>50 EGP</bdi>"), (None, "", "")])
def test_how_the_page_writes_it(left, ar, en):
    node = {"type": "maintenance_track", "id": "t", "settings": {}, "content": {}}
    result = {"device_label": "Lenovo", "tracking_code": None, "step_key": "ready", "step_name": "جاهز", "step_name_en": "Ready", "step_position": 5,
              "step_total": len(LADDER), "public_note": None, "price": None, "branch": None, "updated_on": None}

    def page(lang, **over):
        return render._render_node(node, lang, "desktop", track={"result": {**result, **over}})
    paid = {"amount": D(100), "left": left, "currency": "EGP"}
    price = {"id": "p", "amount": D(1850), "currency": "EGP", "purpose": "repair", "inspection": None, "note": None, "state": "approved", "on": "2026-12-29"}
    for lang, first, second in (("ar", "دفعت: <bdi>100 ج.م</bdi>", ar), ("en", "Paid: <bdi>100 EGP</bdi>", en)):
        for shown in (page(lang, paid=paid), page(lang, paid=paid, price=price)):
            assert f"<p>{first}</p>" in shown and shown.count("mz-track-price\"") == 1
            assert not second or f'<p class="mz-track-amount">{second}</p>' in shown  # what they came to read, as heavy as the price
        assert first not in page(lang, price=price) and "mz-track-price" not in page(lang)
