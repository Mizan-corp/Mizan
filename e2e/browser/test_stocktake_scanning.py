"""A barcode reader on a count that is still opening. The bug (30 Dec 2026): what was scanned in the first seconds
after a reload was lost, and nobody was told: a lost count is a wrong stock."""
import time

from playwright.sync_api import Page, Route, expect
from test_till_offline import shop  # noqa: F401  (a fixture)
from test_till_scanning import _scan, goods  # noqa: F401  (a fixture)

from conftest import erp_sign_in, workspace_url

KEPT = "اللي مسحته محفوظ، وهيتعدّ أول ما القايمة تفتح: {n}"
SLOW = 2.0


def test_scans_from_the_first_moment_after_a_reload_are_all_counted(page: Page, shop, goods):  # noqa: F811
    api = shop["api"]
    branch = api.get("/stock/warehouses").json()[0]["id"]
    count = api.post("/inventory/stocktakes", json={"warehouse_id": branch, "scope": "all"})
    count.raise_for_status()
    count = count.json()["id"]
    first, second, third = goods

    def counted() -> dict[str, float]:
        listed = api.get(f"/inventory/stocktakes/{count}/products").json()["products"]
        return {p["barcode"]: sum(float(q) for q in p["counted"].values()) for p in listed if p["barcode"] in goods and p["counted"]}

    assert erp_sign_in(page, shop).ok
    address = workspace_url(shop["slug"], f"/inventory/stocktakes/{count}/count")
    page.goto(address)
    page.locator("#st-scan").wait_for()

    # A slow line: every answer comes late, so the app itself is slow to start.
    def late(route: Route) -> None:
        time.sleep(0.4)
        route.continue_()

    held: list[Route] = []
    page.route("**/inventory/stocktakes/*/products**", lambda route: held.append(route))
    page.route("**/me/**", late)
    page.reload(wait_until="commit")
    page.locator("#root > *").first.wait_for(state="attached")  # the app has begun; its page hasn't
    began, n = time.monotonic(), 0
    while time.monotonic() - began < SLOW or not held:
        _scan(page, (first, second)[n % 2])
        n += 1
        page.wait_for_timeout(200)
    expect(page.get_by_text(KEPT.format(n=n))).to_be_visible()

    page.reload(wait_until="commit")  # and once more before the list ever came
    page.locator("#root > *").first.wait_for(state="attached")
    _scan(page, third)
    expect(page.get_by_text(KEPT.format(n=n + 1))).to_be_visible(timeout=30_000)
    page.unroute("**/inventory/stocktakes/*/products**")
    for route in held[-1:]:
        route.continue_()
    expect(page.locator("#st-scan")).to_be_visible(timeout=30_000)
    expect(page.get_by_text("محفوظ", exact=True)).to_be_visible()
    wanted = {first: (n + 1) // 2, second: n // 2, third: 1}
    for _ in range(40):  # it sends what waits by itself
        if counted() == wanted:
            break
        page.wait_for_timeout(250)
    assert counted() == wanted
