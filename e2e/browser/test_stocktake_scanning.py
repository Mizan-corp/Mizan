"""A barcode reader on a count that is still opening. The bug (30 Dec 2026): what was scanned in the first seconds
after a reload was lost, and nobody was told: a lost count is a wrong stock."""
import time

from conftest import erp_sign_in, workspace_url
from playwright.sync_api import Page, Route, expect
from test_till_offline import shop  # noqa: F401  (a fixture)
from test_till_scanning import _scan, goods  # noqa: F401  (a fixture)

KEPT = "الباركودات اللي قريتها محفوظة، وهتتعدّ أول ما القايمة تفتح: {n}"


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

    # A slow line: the page's own code comes late, and its list later still.
    waiting: dict[str, list[Route]] = {"code": [], "list": []}
    slow = {"code", "list"}

    def hold(what: str):
        return lambda route: waiting[what].append(route) if what in slow else route.continue_()

    def let_go(what: str) -> None:
        slow.discard(what)
        for route in waiting[what]:
            route.continue_()

    page.route("**/CountPage*", hold("code"))
    page.route("**/inventory/stocktakes/*/products**", hold("list"))

    def scans(seconds: float, so_far: int = 0) -> int:
        began = time.monotonic()
        while time.monotonic() - began < seconds:
            _scan(page, (first, second)[so_far % 2])
            so_far += 1
            page.wait_for_timeout(200)
        return so_far

    page.reload(wait_until="commit")
    page.locator("#root > *").first.wait_for(state="attached")  # the app has begun; its page hasn't
    n = scans(1.5)
    let_go("code")
    n = scans(1.5, n)
    expect(page.get_by_text(KEPT.format(n=n))).to_be_visible()

    waiting["list"].clear()
    page.reload(wait_until="commit")  # and once more before the list ever came
    page.locator("#root > *").first.wait_for(state="attached")
    _scan(page, third)
    expect(page.get_by_text(KEPT.format(n=n + 1))).to_be_visible(timeout=30_000)
    let_go("list")
    expect(page.locator("#st-scan")).to_be_visible(timeout=30_000)
    expect(page.get_by_text("محفوظ", exact=True)).to_be_visible()
    wanted = {first: (n + 1) // 2, second: n // 2, third: 1}
    for _ in range(40):  # it sends what waits by itself
        if counted() == wanted:
            break
        page.wait_for_timeout(250)
    assert counted() == wanted
