"""A shop's old address (<slug>.<domain>, ADR-008) opens the new one, and a till with a sale waiting there
loses nothing: it stays, sends it once, and only then moves.

The dev servers have no subdomains: the browser is given both addresses here, each served by the ERP's
dev server, so they are two real origins with storage of their own."""
import re

import pytest
from conftest import APP, DB, by_username, submit_sign_in
from playwright.sync_api import Page, Route, expect
from test_till_offline import SAVED, _sell, shop  # noqa: F401  (the fixture)

DOMAIN = "shops.test"


@pytest.fixture()
def addresses(page: Page, db: DB, shop):  # noqa: F811
    """Serve https://<anything>.shops.test, and rename the shop as the owner panel does."""
    def serve(route: Route) -> None:
        url = re.sub(r"^https://[^/]+", APP, route.request.url)
        answer = route.fetch(url=url, headers={**route.request.headers, "host": APP.split("//")[1], "origin": APP})
        if "javascript" in answer.headers.get("content-type", ""):
            env = f'import.meta.env = {{"VITE_WORKSPACE_DOMAIN": "{DOMAIN}", '
            route.fulfill(response=answer, body=answer.text().replace("import.meta.env = {", env, 1))
        else:
            route.fulfill(response=answer)

    page.context.route(re.compile(rf"^https://[^/]+\.{re.escape(DOMAIN)}/"), serve)
    new = f"{shop['slug']}-new"[:48]

    def rename() -> str:
        db.q("UPDATE tenants SET slug = %s WHERE slug = %s", (new, shop["slug"]))
        return new

    yield {"old": f"https://{shop['slug']}.{DOMAIN}", "new": f"https://{new}.{DOMAIN}", "rename": rename}
    page.context.unroute_all(behavior="ignoreErrors")  # a test may end while its page still loads: an answer cut off here fails the next test


def _sign_in(page: Page, shop: dict) -> None:  # noqa: F811
    """On the sign-in page the address led to; conftest's erp_sign_in opens the shop's own instead."""
    def submit() -> None:
        by_username(page)
        page.get_by_label("اسم المستخدم").fill(shop["login"])
        page.get_by_label("كلمة السر", exact=True).fill(shop["password"])
        page.locator("button[type=submit]").last.click()

    assert submit_sign_in(page, submit).ok
    page.wait_for_url(lambda url: "/login" not in url)


def test_a_sale_waiting_at_the_old_address_is_sent_once_before_the_till_moves(page: Page, shop, addresses):  # noqa: F811
    old, new = addresses["old"], addresses["new"]
    page.goto(f"{old}/login")
    _sign_in(page, shop)
    with page.expect_response(lambda r: "/api/pos/offline" in r.url and r.ok):
        page.goto(f"{old}/pos")
    expect(page.get_by_label("بحث أو باركود")).to_be_visible()
    before = shop["sold"]()

    # The connection to the server is lost, a sale is made, and meanwhile the owner changes the address.
    down = re.compile(r"/api/(?!tenants/resolve)")
    page.context.route(down, lambda route: route.abort())
    page.context.set_offline(True)
    _sell(page, shop["barcode"])
    expect(page.get_by_role("dialog", name=SAVED)).to_be_visible()
    page.get_by_role("button", name="فاتورة جديدة").click()
    addresses["rename"]()
    page.context.set_offline(False)  # the page loads again, and so does what says where the shop is

    # Reopened: it knows it has moved, and stays with its sale.
    page.reload()
    notice = page.get_by_role("status").filter(has_text="تغيّر عنوان محلك إلى")
    expect(notice).to_contain_text("على هذا الجهاز بيع لم يكتمل")
    assert page.url.startswith(old)
    assert shop["sold"]() == before

    page.context.unroute(down)
    expect(notice).to_contain_text("سجّل دخولك هناك مرة واحدة", timeout=60_000)
    assert shop["sold"]() == before + 1
    notice.get_by_role("button", name="افتح العنوان الجديد").click()
    page.wait_for_url(re.compile(re.escape(new)))
    _sign_in(page, shop)
    page.wait_for_timeout(3000)
    assert shop["sold"]() == before + 1

    # With nothing left there, the old address leads on by itself, to the same page.
    page.goto(f"{old}/sales?q=1")
    page.wait_for_url(re.compile(re.escape(f"{new}/sales?q=1")))


def test_an_address_nobody_had_is_still_not_found(page: Page, addresses):
    page.goto(f"https://nobody-had-this.{DOMAIN}/")
    expect(page.get_by_text("تعذر العثور على المنشأة")).to_be_visible(timeout=30_000)
