"""Reviewing and approving a stocktake: what moved since the count is counted once, a first count is what he
has and never a gain, and a second approval changes nothing."""
import asyncio
import time
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest

from app.activities.general.modules.inventory.models.stock import MovementType
from app.platform.tenancy.clock import current_month
from tests.test_c_stock_pur import cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_count_at_once import _open_books, _products
from tests.test_product_counting import _account, _add, _arrive, _client, _count, _known, _sell, _shop, _sql

URL = "/inventory/stocktakes"


async def _post(c, env, path, body=None, who="manager", ok=200):
    r = await c.post(f"{URL}{path}", headers=env["h"][who], json=body)
    assert r.status_code == ok, r.text
    return r.json() if r.content else None


async def _open(c, env, **more) -> str:
    return (await _post(c, env, "", {"warehouse_id": str(env["a"]), "scope": "all", **more}, ok=201))["id"]


async def _enter(c, env, st, counted: dict, who="storekeeper", op="set", at=None, products=(), **more):
    now = datetime.now(UTC)
    return await _post(c, env, f"/{st}/entries", {"sent_at": now.isoformat(), "products": list(products), "entries": [
        {"id": str(uuid.uuid4()), "product_id": str(p), "op": op, "qty": str(q), "counted_at": (at or now).isoformat(), **more}
        for p, q in counted.items()]}, who)


async def _review(c, env, st) -> dict:
    r = await c.get(f"{URL}/{st}/review", headers=env["h"]["manager"])
    assert r.status_code == 200, r.text
    return r.json()


async def _line(c, env, st, pid) -> dict:
    return next(x for x in (await _review(c, env, st))["lines"] if x["product_id"] == str(pid))


async def _approve(c, env, st, ok=200, version=None, who="manager"):
    """Nobody here says «خلّصت»: what that asks of the owner is in test_stocktake_two_phones.py."""
    version = version or (await _review(c, env, st))["version"]
    return await _post(c, env, f"/{st}/approve", {"version": version, "without_phones": True}, who, ok)


async def _decide(c, env, st, choices: dict):
    r = await c.put(f"{URL}/{st}/decisions", headers=env["h"]["manager"],
                    json={"items": [{"product_id": str(p), "decision": d} for p, d in choices.items()]})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("known", [False, True])
async def test_counted_11_then_sold_1_leaves_10(known):
    env = await _shop()
    async with _client() as c:
        pid = await _add(env, c, "ماوس")
        if known:
            await _count(env, c, {pid: 12})
        st = await _open(c, env)
        await _enter(c, env, st, {pid: 11})
        await _sell(env, c, pid)
        x = await _line(c, env, st, pid)
        assert (x["first"], D(x["counted"]), D(x["on_hand"])) == (not known, D(11), D(10))
        # Never counted: nothing to compare with. Counted before: 12 were recorded when he found 11.
        assert (x["expected"] and D(x["expected"]), x["difference"] and D(x["difference"])) == ((D(12), D(-1)) if known else (None, None))
        await _approve(c, env, st)
    assert await _known(env, pid) == D(10)


async def test_a_first_count_is_what_he_has_at_cost_and_no_gain():
    env = await _shop(accounting=True)
    await _open_books(env)
    async with _client() as c:
        a, b = await _add(env, c, "ماوس", cost_price="50"), await _add(env, c, "كيبورد", cost_price="100")
        before = await _account(env, "inventory")
        income = await _account(env, "other_income")
        st = await _open(c, env)
        await _enter(c, env, st, {a: 4, b: 2})
        seen = await _review(c, env, st)
        mine = [x for x in seen["lines"] if x["product_id"] in (a, b)]
        assert [(x["name"], D(x["value"]), x["status"]) for x in mine] == [("كيبورد", D(200), "first"), ("ماوس", D(200), "first")]
        assert D(seen["totals"]["first"]["value"]) == D(400) and seen["totals"]["short"]["products"] == seen["totals"]["over"]["products"] == 0
        assert all(x["expected"] is None and x["difference"] is None for x in mine)
        done = await _approve(c, env, st)
        assert done["status"] == "approved" and D(done["totals"]["first"]["value"]) == D(400)
        past = (await c.get(URL, params={"warehouse_id": str(env["a"])}, headers=env["h"]["manager"])).json()[0]
        assert (past["net"], past["products"], past["counted_by"]) == (None, 2, ["storekeeper"])
    assert await _account(env, "inventory") - before == D(400) and await _account(env, "other_income") == income
    refs = await _sql(env, "SELECT DISTINCT ref_type, ref_id::text AS ref, movement_type::text AS kind FROM stock_movements WHERE product_id = ANY(:p)",
                      p=[uuid.UUID(a), uuid.UUID(b)])
    assert [(r.ref_type, r.ref, r.kind) for r in refs] == [("stocktake", st, "opening_stock")]


async def test_a_later_count_posts_its_difference_and_what_nobody_counted_stays():
    env = await _shop()
    async with _client() as c:
        short, over, same, left, gone = [await _add(env, c, n) for n in ("ناقص", "زايد", "مظبوط", "ما اتعدش", "خلص")]
        await _count(env, c, {short: 10, over: 5, same: 7, left: 9, gone: 3})
        st = await _open(c, env)
        await _enter(c, env, st, {short: 8, over: 6, same: 7})
        await _post(c, env, f"/{st}/done", who="storekeeper", ok=204)
        seen = await _decide(c, env, st, {gone: "none"})
        assert {x["product_id"]: x["status"] for x in seen["lines"]} == {
            short: "difference", over: "difference", same: "same", gone: "none_left"}
        assert (D(seen["totals"]["short"]["value"]), D(seen["totals"]["over"]["value"]), seen["totals"]["same"]) == (D(-300), D(60), 1)
        assert next(x for x in seen["left"] if x["product_id"] == left)["recorded"] is not None and not seen["first_time"]
        done = await _approve(c, env, st)
        assert done["lines"] and {(x["product_id"], x["status"]) for x in done["lines"]} == {(x["product_id"], x["status"]) for x in seen["lines"]}
        past = (await c.get(URL, params={"warehouse_id": str(env["a"])}, headers=env["h"]["manager"])).json()[0]
        assert D(past["net"]) == D(-240)
    assert [await _known(env, p) for p in (short, over, same, left, gone)] == [D(8), D(6), D(7), D(9), D(0)]


async def test_a_record_doesnt_change_with_what_is_sold_or_priced_after():
    env = await _shop()
    async with _client() as c:
        pid = await _add(env, c, "ماوس", cost_price="50")
        st = await _open(c, env)
        await _enter(c, env, st, {pid: 4})
        done = await _approve(c, env, st)
        await _sell(env, c, pid)
        await _sql(env, "UPDATE products SET avg_cost = 70, cost_price = 70 WHERE id = :p", p=uuid.UUID(pid))
        again = await _review(c, env, st)
        keep = ("status", "counted", "on_hand", "unit_cost", "value")
        assert [[x[k] for k in keep] for x in again["lines"]] == [[x[k] for k in keep] for x in done["lines"]]


async def test_two_approvals_at_once_and_a_third_later_post_once():
    env = await _shop()
    async with _client() as c:
        pid = await _add(env, c, "ماوس")
        st = await _open(c, env)
        await _enter(c, env, st, {pid: 6})
        version = (await _review(c, env, st))["version"]
        answers = await asyncio.gather(*(_approve(c, env, st, version=version) for _ in range(2)))
        assert [a["status"] for a in answers] == ["approved", "approved"]
        await _sell(env, c, pid)
        await _approve(c, env, st, version=version)
    assert await _known(env, pid) == D(5)
    assert (await _sql(env, "SELECT count(*) AS n FROM stock_movements WHERE ref_id = :s", s=uuid.UUID(st)))[0].n == 1


async def test_sales_while_it_is_approved_are_neither_lost_nor_counted_twice():
    env = await _shop()
    async with _client() as c:
        pid = await _add(env, c, "ماوس")
        st = await _open(c, env)
        await _enter(c, env, st, {pid: 20})
        version = (await _review(c, env, st))["version"]
        await asyncio.gather(*(_sell(env, c, pid) for _ in range(4)), _approve(c, env, st, version=version), *(_sell(env, c, pid) for _ in range(4)))
    assert await _known(env, pid) == D(12)


async def test_a_count_that_arrives_after_he_looked_stops_the_approval():
    env = await _shop()
    async with _client() as c:
        pid = await _add(env, c, "ماوس")
        st = await _open(c, env)
        await _enter(c, env, st, {pid: 6})
        version = (await _review(c, env, st))["version"]
        await _enter(c, env, st, {pid: 1}, op="add")
        await _approve(c, env, st, version=version, ok=409)
        assert await _known(env, pid) is None
        await _approve(c, env, st)
        assert await _known(env, pid) == D(7)
        late = await _enter(c, env, st, {pid: 1}, op="add")
        assert late["late"] and (await _review(c, env, st))["late"] == 1
    assert await _known(env, pid) == D(7)


async def test_a_sale_between_two_counts_of_it_waits_for_his_word():
    env = await _shop()
    async with _client() as c:
        pid = await _add(env, c, "ماوس")
        other = await _add(env, c, "كيبورد")
        st = await _open(c, env)
        await _enter(c, env, st, {pid: 5, other: 1})
        await _sell(env, c, pid)
        await _enter(c, env, st, {pid: 4}, who="manager")
        x = await _line(c, env, st, pid)
        assert (x["status"], x["ask"], len(x["by_person"])) == ("look", "sold_while_counting", 2)
        kept = await _decide(c, env, st, {pid: "keep"})
        assert next(x for x in kept["lines"] if x["product_id"] == pid)["status"] == "first"
        await _decide(c, env, st, {pid: None})
        await _approve(c, env, st)
    assert await _known(env, pid) is None and await _known(env, other) == D(1)


async def test_a_recount_and_leaving_it_as_it_is():
    env = await _shop()
    async with _client() as c:
        a, b = await _add(env, c, "ماوس"), await _add(env, c, "كيبورد")
        await _count(env, c, {a: 10, b: 10})
        st = await _open(c, env)
        await _enter(c, env, st, {a: 1, b: 1})
        await _post(c, env, f"/{st}/recount/{a}")
        assert a not in {x["product_id"] for x in (await _review(c, env, st))["lines"]}
        await _enter(c, env, st, {a: 9}, round=1)
        seen = await _decide(c, env, st, {b: "skip"})
        assert seen["totals"]["left_out"] == 1 and D(seen["totals"]["short"]["value"]) == D(-60)
        await _approve(c, env, st)
        assert (await _line(c, env, st, b))["status"] == "skipped"
    assert (await _known(env, a), await _known(env, b)) == (D(9), D(10))


async def test_a_slip_of_the_finger_on_a_first_count_is_asked_about():
    env = await _shop()
    async with _client() as c:
        ids = [await _add(env, c, f"صنف {i}") for i in range(5)]
        st = await _open(c, env)
        await _enter(c, env, st, dict(zip(ids, (5, 7, 6, 600, "2.5"), strict=True)))
        asks = {x["product_id"]: x["ask"] for x in (await _review(c, env, st))["lines"]}
        assert [asks[i] for i in ids] == [None, None, None, "slip", "slip"]
        kept = await _decide(c, env, st, {ids[3]: "keep"})
        assert next(x for x in kept["lines"] if x["product_id"] == ids[3])["ask"] is None


async def test_a_later_count_ten_times_the_expected_is_asked_about_before_it_becomes_stock():
    env = await _shop()
    async with _client() as c:
        slip, less, same = [await _add(env, c, f"فلاشة {i}") for i in range(3)]
        await _count(env, c, {slip: 9, less: 6, same: 8})
        st = await _open(c, env)
        await _enter(c, env, st, {slip: 110, less: 3, same: 8})
        lines = {x["product_id"]: x for x in (await _review(c, env, st))["lines"]}
        assert [lines[i]["ask"] for i in (slip, less, same)] == ["slip", None, None]
        assert (lines[slip]["status"], D(lines[slip]["difference"])) == ("difference", D(101))
        kept = await _decide(c, env, st, {slip: "keep"})
        assert next(x for x in kept["lines"] if x["product_id"] == slip)["ask"] is None


async def test_products_added_while_counting_come_with_a_name_and_a_quantity():
    env = await _shop()
    mine, theirs, plain = (str(uuid.uuid4()) for _ in range(3))
    async with _client() as c:
        known = await _add(env, c, "ماوس", barcode="6221000000017")
        st = await _open(c, env)
        new = {"id": mine, "name": "لمبة ليد", "barcode": "6221000000024"}
        said = await _enter(c, env, st, {mine: 3}, products=[new])
        pid = said["products"][0]["product_id"]
        await _enter(c, env, st, {mine: 1}, op="add", products=[new])  # the answer was lost, so it came again
        # Another phone met the same new barcode, and named a product the shop has.
        said = await _enter(c, env, st, {theirs: 2, plain: 4}, who="manager", products=[
            {"id": theirs, "name": "لمبه", "barcode": "6221000000024"}, {"id": plain, "name": "x", "barcode": "6221000000017"}])
        assert [p["product_id"] for p in said["products"]] == [pid, known]
        r = await c.post(f"{URL}/{st}/entries", headers=env["h"]["storekeeper"], json={
            "sent_at": datetime.now(UTC).isoformat(), "products": [{"id": str(uuid.uuid4()), "name": "6221000000031"}],
            "entries": [{"id": str(uuid.uuid4()), "product_id": known, "op": "add", "qty": "1", "counted_at": datetime.now(UTC).isoformat()}]})
        assert r.status_code == 422  # a barcode typed as a name
        x = await _line(c, env, st, pid)
        assert (x["name"], D(x["counted"]), x["needs_price"], x["needs_cost"]) == ("لمبة ليد", D(6), True, True)
        await _approve(c, env, st)
        todo = (await c.get(f"{URL}/unfinished", params={"warehouse_id": str(env["a"])}, headers=env["h"]["manager"])).json()["products"]
        assert [(p["name"], D(p["qty"]), D(p["retail_price"])) for p in todo] == [("لمبة ليد", D(6), D(0))]
    assert await _known(env, pid) == D(6)


async def test_the_same_new_name_from_two_phones_is_one_product_and_cancelling_keeps_it():
    env = await _shop()
    async with _client() as c:
        st = await _open(c, env)
        ids = [str(uuid.uuid4()) for _ in range(2)]
        await asyncio.gather(*(_enter(c, env, st, {i: 2}, who=w, products=[{"id": i, "name": "كشاف"}])
                               for i, w in zip(ids, ("manager", "storekeeper"), strict=True)))
        await _post(c, env, f"/{st}/cancel")
    rows = await _sql(env, "SELECT id FROM products WHERE name = 'كشاف'")
    assert len(rows) == 1 and await _known(env, rows[0].id) is None


async def test_a_new_barcode_for_a_product_he_has_becomes_one_of_its_barcodes():
    env = await _shop()
    async with _client() as c:
        pid = await _add(env, c, "ماوس", barcode="6221000000017")
        st = await _open(c, env)
        new = str(uuid.uuid4())
        await _enter(c, env, st, {new: 2}, products=[{"id": new, "name": "ماوس", "barcode": "6221000000048", "same_as": pid}])
        assert (await _line(c, env, st, pid))["counted"] and len(await _sql(env, "SELECT 1 FROM products WHERE name = 'ماوس'")) == 1
        listed = (await c.get(f"{URL}/{st}/products", headers=env["h"]["storekeeper"])).json()["products"]
        assert "6221000000048" in next(p for p in listed if p["id"] == pid)["barcodes"]


async def test_whoever_counts_never_gets_the_recorded_number_unless_he_is_shown_it():
    env = await _shop()
    async with _client() as c:
        a, b = await _add(env, c, "ماوس"), await _add(env, c, "كيبورد")
        await _count(env, c, {a: 10})
        for show in (False, True):
            st = await _open(c, env, show_recorded=show)
            got = (await c.get(f"{URL}/{st}/products", headers=env["h"]["storekeeper"])).json()
            row = {p["id"]: p["recorded"] for p in got["products"]}
            assert got["shows_recorded"] is show and row[b] is None and (row[a] and D(row[a])) == (D(10) if show else None)
            for path in ("review", f"history/{a}"):
                assert (await c.get(f"{URL}/{st}/{path}", headers=env["h"]["storekeeper"])).status_code == 403
            await _post(c, env, f"/{st}/approve", {"version": "x"}, "storekeeper", 403)
            await _post(c, env, f"/{st}/cancel")


async def test_services_and_what_is_never_counted_stay_out():
    env = await _shop()
    async with _client() as c:
        service, never, counted, new = [await _add(env, c, n, **f) for n, f in (
            ("تركيب", {"kind": "service"}), ("شنط", {"never_count": True}), ("ماوس", {}), ("كيبورد", {}))]
        await _count(env, c, {counted: 3})
        st = await _open(c, env, scope="uncounted")
        got = {p["id"]: p["planned"] for p in (await c.get(f"{URL}/{st}/products", headers=env["h"]["storekeeper"])).json()["products"]}
        assert got[new] and not {service, never} & set(got)
        assert got[counted] is False  # known to the device if scanned, but not asked for
        said = await _enter(c, env, st, {service: 1, never: 1, counted: 3})
        assert len(said["refused"]) == 2 and len(said["saved"]) == 1  # scanned from outside the plan, it joins in


@pytest.mark.parametrize("scope", ["category", "shelf", "uncounted"])
async def test_a_count_of_a_part_opens_beside_products_with_no_category_or_shelf(scope):
    """Neither is asked for when a product is added, and NULL is not «not in this part»: the page failed on it."""
    env = await _shop()
    async with _client() as c:
        inside, bare, counted = await _add(env, c, "ماوس"), await _add(env, c, "كيبورد"), await _add(env, c, "شاشة")
        t = env["tenant_id"]
        category = (await _sql(env, "INSERT INTO categories (id, tenant_id, name) VALUES (gen_random_uuid(), :t, 'إكسسوارات') RETURNING id", t=t))[0].id
        await _sql(env, "UPDATE products SET category_id = NULL, shelf_number = NULL WHERE tenant_id = :t", t=t)
        await _sql(env, "UPDATE products SET category_id = :c, shelf_number = 'A1' WHERE tenant_id = :t AND id = :p", c=category, t=t, p=inside)
        await _count(env, c, {counted: 3})
        st = await _open(c, env, scope=scope, **{"category": {"category_id": str(category)}, "shelf": {"shelf": "A1"}}.get(scope, {}))
        r = await c.get(f"{URL}/{st}/products", headers=env["h"]["storekeeper"])
        assert r.status_code == 200, r.text
        planned = {p["id"]: p["planned"] for p in r.json()["products"]}
        assert (planned[inside], planned[bare], planned[counted]) == (True, scope == "uncounted", False)
        assert (bare in {x["product_id"] for x in (await _review(c, env, st))["left"]}) is (scope == "uncounted")
        under_way = (await c.get(f"{URL}/overview", params={"warehouse_id": str(env["a"])}, headers=env["h"]["manager"])).json()["open"]
        assert under_way["planned"] == sum(planned.values())


async def test_the_page_says_how_much_is_counted():
    env = await _shop()
    async with _client() as c:
        async def page():
            return (await c.get(f"{URL}/overview", params={"warehouse_id": str(env["a"])}, headers=env["h"]["storekeeper"])).json()
        before = await page()
        pid = await _add(env, c, "ماوس", shelf_number="A2")
        assert before["open"] is None and {"shelf_number": "A2", "products": 1, "counted": 0, "last_counted_at": None} in (await page())["shelves"]
        st = await _open(c, env)
        await _enter(c, env, st, {pid: 1})
        now = (await page())["open"]
        assert (now["id"], now["products"], now["planned"], now["counted_by"]) == (st, 1, before["products"] + 1, ["storekeeper"])
        await _approve(c, env, st)
        after = await page()
        assert (after["products"], after["counted"]) == (before["products"] + 1, before["counted"] + 1)


async def test_the_record_prints_for_who_approves_or_keeps_the_books():
    env = await _shop()
    async with _client() as c:
        first, known = await _add(env, c, "ماوس <b>", cost_price="50"), await _add(env, c, "كيبورد", unit="كرتونة 24")
        await _count(env, c, {known: 10})
        st = await _open(c, env)
        await _enter(c, env, st, {first: 4, known: 8})

        async def page(who="manager", lang="ar"):
            token = (await c.post("/auth/print-token", headers=env["h"][who], json={})).json()["token"]
            return await c.get(f"{URL}/print/{st}", params={"token": token, "lang": lang})
        assert (await page()).status_code == 404  # not approved yet
        await _approve(c, env, st)
        ar, en = await page(), await page(lang="en")
        assert ar.status_code == en.status_code == 200, ar.text
        assert "محضر جرد" in ar.text and "ماوس &lt;b&gt;" in ar.text and "رصيد أول المدة" in ar.text
        assert "Stock count record" in en.text and 'dir="ltr">−120.00' in en.text and 'dir="ltr">200.00' in en.text
        # The number in the shop's own unit isn't read with the count.
        assert all('−2</bdi> <small>× <bdi>كرتونة 24</bdi></small>' in p.text for p in (ar, en))
        # Two lists, and the signatures once, in the last of them: never alone on the next page.
        assert ar.text.count("<table class=\"lines\">") == 2 and ar.text.count("<footer") == 1
        assert ar.text.rindex('<table class="lines">') < ar.text.index("<footer") < ar.text.rindex("</table>")
        # It holds costs: refused to who neither approves nor keeps the books. The accountant reads every branch. Who
        # may approve opens it in the branch they work in, and in another it doesn't exist.
        assert [(await page(who)).status_code for who in ("storekeeper", "cashier", "accountant")] == [403, 403, 200]
        await _sql(env, "UPDATE sys_roles SET grants = CAST('[\"inventory:approve_count\"]' AS jsonb) WHERE tenant_id = :t AND code LIKE 'storekeeper-%'", t=env["tenant_id"])
        assert (await page("storekeeper")).status_code == 200
        await _sql(env, "UPDATE user_warehouses SET warehouse_id = :b WHERE user_id IN (SELECT id FROM users WHERE tenant_id = :t AND role = 'storekeeper')", b=env["b"], t=env["tenant_id"])
        away = await page("storekeeper")
        assert (away.status_code, away.json()["detail"]) == (404, "الجرد غير موجود")


async def test_why_a_number_is_what_it_is():
    env = await _shop()
    async with _client() as c:
        pid = await _add(env, c, "ماوس")
        await _count(env, c, {pid: 9})
        st = await _open(c, env)
        await _enter(c, env, st, {pid: 6})
        await _sell(env, c, pid)
        await _arrive(env, pid, MovementType.purchase, 5)
        r = await c.get(f"{URL}/{st}/history/{pid}", headers=env["h"]["manager"])
        events = r.json()["events"]
        assert [(e["what"], D(e["qty"])) for e in events] == [("typed", D(6)), ("sale", D(1)), ("purchase", D(5))]
        assert events[0]["who"] == "storekeeper" and events[1]["ref"]
        await _approve(c, env, st)
        assert await _known(env, pid) == D(10)
        assert len((await c.get(f"{URL}/{st}/history/{pid}", headers=env["h"]["manager"])).json()["events"]) == 3


async def test_nothing_counted_cant_be_approved_and_neither_can_a_closed_month():
    env = await _shop(accounting=True)
    async with _client() as c:
        st = await _open(c, env)
        await _approve(c, env, st, ok=400)
        pid = await _add(env, c, "ماوس")
        await _enter(c, env, st, {pid: 1})
        await _sql(env, "INSERT INTO accounting_periods (id, tenant_id, month, status) VALUES (gen_random_uuid(), :t, :m, 'closed')",
                   t=env["tenant_id"], m=current_month())
        await _approve(c, env, st, ok=400)
        assert (await _review(c, env, st))["status"] == "open" and await _known(env, pid) is None


async def test_five_thousand_products_are_approved_in_seconds():
    env = await _shop(accounting=True)
    await _open_books(env)
    ids = await _products(env, 5000)
    async with _client() as c:
        st = await _open(c, env)
        for i in range(0, 5000, 500):
            await _enter(c, env, st, {p: 3 for p in ids[i:i + 500]}, at=datetime.now(UTC) - timedelta(seconds=1))
        t0 = time.monotonic()
        seen = await _review(c, env, st)
        t1 = time.monotonic()
        await _approve(c, env, st, version=seen["version"])
        t2 = time.monotonic()
        print(f"review {t1 - t0:.1f}s, approve and review again {t2 - t1:.1f}s")
        assert len(seen["lines"]) == 5000 and t1 - t0 < 15 and t2 - t1 < 40
    assert (await _sql(env, "SELECT count(*) AS n, sum(qty) AS q FROM stock_balances WHERE product_id = ANY(:p)", p=ids))[0] == (5000, D(15000))
