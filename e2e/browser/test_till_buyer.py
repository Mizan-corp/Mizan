"""The new till when the tax authority asks who bought it: asked last, it never holds the sale, and the national ID is
left nowhere."""
import re

import pytest
from conftest import erp_sign_in, workspace_url
from playwright.sync_api import Browser, Page, Request, Route, expect
from test_till_counter import BOX, CASH, PAY, _last_sale, _lines, goods  # noqa: F401  (a fixture)
from test_till_offline import shop  # noqa: F401  (a fixture)
from test_till_scanning import _scan

ID, NAME, NUMBER = "29001011234567", "الاسم زي البطاقة", "الرقم القومي"
SIZES = {"counter": (1366, 768), "tablet": (820, 1180), "phone": (390, 760)}


def _asked_from(route: Route) -> None:
    """No shop has it yet: the answer is given what the server will say."""
    answer = route.fetch()
    route.fulfill(response=answer, json={**answer.json(), "buyer_details_from": "150.00"})


@pytest.fixture
def till(browser: Browser, shop, goods, request):  # noqa: F811
    width, height = SIZES[request.param]
    touch = request.param != "counter"
    context = browser.new_context(viewport={"width": width, "height": height}, has_touch=touch, is_mobile=touch, locale="ar-EG")
    page = context.new_page()
    page.route("**/pos/settings", _asked_from)
    assert erp_sign_in(page, shop).ok
    with page.expect_response(lambda r: "/api/pos/offline" in r.url and r.ok) as kept, page.expect_response("**/pos/settings"):
        page.goto(workspace_url(shop["slug"], "/pos/new"))
    kept.value.finished()
    expect(page.get_by_label(BOX)).to_be_visible()
    yield page
    page.unroute_all(behavior="ignoreErrors")  # the till may be asking again as the test ends: cut off here, it fails the next one
    context.close()


def _kept_by_the_browser(page: Page) -> str:
    return page.evaluate("""async () => {
      const all = [JSON.stringify(localStorage), JSON.stringify(sessionStorage)];
      for (const { name, version } of await indexedDB.databases()) {
        const db = await new Promise((ok, no) => { const r = indexedDB.open(name, version); r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); });
        for (const store of db.objectStoreNames) all.push(JSON.stringify(await new Promise((ok, no) => {
          const r = db.transaction(store).objectStore(store).getAll(); r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); })));
        db.close();
      }
      return all.join("\\n");
    }""")


@pytest.mark.parametrize("till", ["counter"], indirect=True)
def test_asked_by_the_keyboard_and_left_nowhere(till: Page, shop, goods):  # noqa: F811
    sent: list[Request] = []
    till.on("request", lambda r: sent.append(r) if r.method != "GET" else None)
    rice, oil, _ = goods
    before = shop["sold"]()
    _scan(till, rice)
    _scan(till, oil)
    till.keyboard.press("F2")  # 125.00: under it
    expect(till.get_by_text(re.compile("اتباعت"))).to_be_visible(timeout=30_000)

    _scan(till, f"2*{oil}")
    till.keyboard.press("F2")
    expect(till.get_by_label(NAME)).to_be_focused()
    till.keyboard.press("F2")  # pressed twice: not skipped
    expect(till.get_by_text(re.compile("اكتب الاسم أو الرقم"))).to_be_visible()
    till.keyboard.type("أحمد سمير")
    till.keyboard.press("Enter")
    expect(till.get_by_label(NUMBER)).to_be_focused()
    till.keyboard.type(ID[:6])
    _scan(till, rice, (120, 60))  # one more, over the number: it is a line, and the number stays
    expect(_lines(till)).to_have_count(2)
    till.keyboard.press("F2")  # not all of it yet
    expect(till.get_by_text("الرقم القومي 14 رقم، والمكتوب 6.")).to_be_visible()
    expect(till.get_by_label(NUMBER)).to_be_focused()
    expect(till.get_by_label(NUMBER)).to_have_value(ID[:6])
    till.get_by_label(NUMBER).press("End")
    till.keyboard.type(ID[6:])
    expect(till.get_by_text("تمام، 14 رقم.")).to_be_visible()
    till.keyboard.press("F2")
    expect(till.get_by_text(re.compile("اتباعت"))).to_be_visible(timeout=30_000)
    assert float(_last_sale(shop)["net_total"]) == 205
    assert shop["sold"]() == before
    assert not [r.url for r in sent if ID in (r.post_data or "") or ID in r.url]
    assert ID not in _kept_by_the_browser(till)


@pytest.mark.parametrize("till", ["tablet", "phone"], indirect=True)
def test_left_for_later_by_touch(till: Page, shop, goods):  # noqa: F811
    oil = list(goods)[1]
    _scan(till, f"2*{oil}")
    till.get_by_role("button", name=re.compile("^ادفع")).tap()
    till.get_by_role("button", name=PAY).tap()
    expect(till.get_by_label(NUMBER)).to_be_visible()
    till.get_by_label(NUMBER).tap()
    for d in ID[:5]:
        till.get_by_role("button", name=d, exact=True).last.tap()
    expect(till.get_by_text("5 من 14")).to_be_visible()
    till.get_by_role("button", name="هكمّلها بعدين").tap()
    expect(till.get_by_text(re.compile("اتباعت"))).to_be_visible(timeout=30_000)
    assert float(_last_sale(shop)["net_total"]) == 160
