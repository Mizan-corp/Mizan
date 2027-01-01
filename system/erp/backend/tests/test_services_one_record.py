"""A service of the shop is one record: written under «الخدمات», and the till, a repair's price and its invoice sell it from
there. Through the API and against the database."""
import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest

from app.activities.general.modules.inventory.services.service_items import alike
from app.activities.general.modules.inventory.storefront import medicines
from app.activities.general.modules.pos import offline
from tests.test_money_flows_sales import cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_record_sale import _another_user, _in_shop, _sql
from tests.test_repairs_bill import READY, Desk, _shop
from tests.test_reporting import _auth, _client

KEEPER = ("helpdesk:view", "helpdesk:manage", "inventory", "site.design")
TILL = ("pos", "sales", "shifts", "quotations")


class Shop:
    def __init__(self, env):
        self.env = env

    async def call(self, who, method, path, body=None, **params):
        async with _client() as c:
            return await c.request(method, path, headers=_auth(self.env[who], self.env["tenant_id"]), params=params or None,
                                   **({"json": body} if body is not None else {}))

    async def ok(self, who, method, path, body=None, **params):
        r = await self.call(who, method, path, body, **params)
        assert r.status_code in (200, 201, 204), r.text
        return r.json() if r.content else {}

    async def no(self, status, says, who, method, path, body=None, **params) -> dict:
        r = await self.call(who, method, path, body, **params)
        assert (r.status_code, says in r.text) == (status, True), r.text
        return r.json()

    async def service(self, name="تنضيف لابتوب", price="80", kind="starting_at", **over) -> dict:
        return await self.ok("keeper", "POST", "/helpdesk/offerings", written(name, price, kind, **over))

    async def change(self, service: dict, **to) -> dict:
        was = {k: v for k, v in service.items() if k not in ("id", "is_active")}
        return await self.ok("keeper", "PATCH", f"/helpdesk/offerings/{service['id']}", {"expected": was, "values": {**was, **to}})

    async def stop(self, service: dict, active=False) -> None:
        await self.ok("keeper", "PATCH", f"/helpdesk/offerings/{service['id']}/archive", {"is_active": active})

    async def item(self, service: dict):
        rows = await _sql(self.env, "SELECT id, name, name_en, kind, retail_price, price_from, is_active FROM products WHERE tenant_id = :t AND offering_id = :s",
                          t=self.env["tenant_id"], s=uuid.UUID(service["id"]))
        assert len(rows) <= 1
        return rows[0] if rows else None

    async def product(self, name, price="100", **over) -> str:
        return (await self.ok("keeper", "POST", "/products", {"name": name, "kind": "service", "retail_price": price, **over}))["id"]

    def sale(self, product, price, **over) -> dict:
        line = {"product_id": str(product), "qty": "1", "unit_price": price, **over.pop("line", {})}
        return {"warehouse_id": str(self.env["warehouse_id"]), "shift_id": str(self.env["cashier_shift"]), "items": [line],
                "payment_method": "cash", "local_id": str(uuid.uuid4()), **over}

    async def line(self, sale: dict):
        return (await _sql(self.env, "SELECT unit_price, list_price, product_id, note FROM sale_items WHERE sale_id = :s", s=uuid.UUID(sale["id"])))[0]


def written(name, price, kind, **over) -> dict:
    return {"name": name, "name_en": "", "description": "", "description_en": "", "starting_amount": price, "currency": "EGP", "price_kind": kind,
            "icon": "", **over}


async def _open(modules=("repairs", "helpdesk")) -> Shop:
    env = await _shop(modules)
    env["keeper"] = await _another_user(env, *KEEPER)
    env["cashier"], env["senior"] = await _another_user(env, *TILL), await _another_user(env, *TILL, "sales:override_price")
    for who in ("keeper", "cashier", "senior"):
        await _sql(env, "INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :w)", u=env[who], w=env["warehouse_id"])
    for who in ("cashier", "senior"):
        env[f"{who}_shift"] = uuid.uuid4()
        await _sql(env, "INSERT INTO shifts (id, tenant_id, cashier_id, warehouse_id, status, initial_amount, started_at) "
                        "VALUES (:id, :t, :u, :w, 'open', 0, now())", id=env[f"{who}_shift"], t=env["tenant_id"], u=env[who], w=env["warehouse_id"])
    if "helpdesk" in modules:
        await _setting(env, "helpdesk", service_catalog=True)
    return Shop(env)


async def _setting(env, module, **values) -> None:
    await _sql(env, "INSERT INTO store_settings (id, tenant_id, key, value) VALUES (:i, :t, :k, :v) ON CONFLICT (tenant_id, key) DO UPDATE SET value = EXCLUDED.value",
               i=uuid.uuid4(), t=env["tenant_id"], k=f"mod_settings_{module}", v=json.dumps(values))


# ── The service and its item ─────────────────────────────────────────────────────────────────────

async def test_a_service_with_a_price_makes_its_item_and_the_item_follows_it():
    shop = await _open()
    made = await shop.service(name_en="Laptop cleaning")
    item = await shop.item(made)
    assert tuple(item)[1:] == ("تنضيف لابتوب", "Laptop cleaning", "service", D("80.00"), True, True)
    made = await shop.change(made, name="تنضيف", starting_amount="90", price_kind="fixed")
    assert tuple(await shop.item(made))[1:] == ("تنضيف", "Laptop cleaning", "service", D("90.00"), False, True)
    await shop.stop(made)
    assert (await shop.item(made)).is_active is False
    await shop.stop(made, active=True)
    back = await shop.item(made)
    assert (back.id, back.is_active) == (item.id, True)
    # Priced after a look: nothing to sell it at, until it has a price again.
    made = await shop.change(made, price_kind="quote", starting_amount="0")
    assert (await shop.item(made)).is_active is False
    await shop.change(made, price_kind="starting_at", starting_amount="70")
    assert tuple(await shop.item(made))[4:] == (D("70.00"), True, True)


@pytest.mark.parametrize("price, over", [("0", {"kind": "quote"}), ("0", {"kind": "fixed"}), ("80", {"currency": "USD"})])
async def test_a_service_nobody_can_be_charged_for_as_it_is_written_is_not_sold(price, over):
    shop = await _open()
    made = await shop.service(price=price, **over)
    assert await shop.item(made) is None and (await shop.ok("keeper", "GET", "/helpdesk/offerings/unsold"))["items"] == []


async def test_the_items_name_price_and_end_change_on_the_service_only():
    shop = await _open()
    made = await shop.service()
    path, there = f"/products/{(await shop.item(made)).id}", "من صفحة «الخدمات»"
    for change in ({"retail_price": "10"}, {"name": "غيره"}, {"name_en": "Other"}, {"kind": "stocked"}, {"is_active": False}):
        await shop.no(409, there, "keeper", "PUT", path, change)
    await shop.no(409, there, "keeper", "DELETE", path)
    # What the rest of its page saves goes through, with the same name and price sent along.
    got = await shop.ok("keeper", "PUT", path, {"name": "تنضيف لابتوب", "retail_price": "80", "barcode": "S-80", "tax_code": "exempt"})
    assert (got["barcode"], got["tax_code"], got["offering_id"], got["price_from"]) == ("S-80", "exempt", made["id"], True)


async def test_a_shop_without_products_keeps_its_services_all_the_same():
    shop = await _open()
    await _sql(shop.env, "UPDATE tenants SET active_modules = '[\"core\", \"helpdesk\"]' WHERE id = :t", t=shop.env["tenant_id"])
    made = await shop.service()
    assert await shop.item(made) is None


# ── Written twice ────────────────────────────────────────────────────────────────────────────────

def test_which_names_may_be_one_service():
    one = lambda a, b: alike((a, None), (b, None))  # noqa: E731
    assert one("تنضيف لابتوب", "تنضيف اللابتوب") and one("تنضيف", "تنضيف لابتوب") and one("صيانة شاشة", "صيانه  شاشه")
    assert alike(("تنضيف", "Cleaning"), ("نظافة", "cleaning"))
    assert not one("تنضيف لابتوب", "تنضيف كمبيوتر") and not one("ويندوز", "فتح باسورد") and not alike(("أ", ""), ("ب", None))


async def test_a_service_written_twice_is_asked_about_once_and_never_joined_by_itself():
    shop = await _open()
    windows, clean = await shop.product("تسطيب ويندوز", "120", barcode="W-1"), await shop.product("تنضيف", "60")
    same, other, new = await shop.service("تسطيب ويندوز", "100", "fixed"), await shop.service("تنضيف لابتوب"), await shop.service("فتح باسورد", "50", "fixed")
    assert await shop.item(same) is None and await shop.item(other) is None and await shop.item(new) is not None
    left = (await shop.ok("keeper", "GET", "/helpdesk/offerings/unsold"))["items"]
    assert [(s["id"], [(a["id"], a["price"]) for a in s["alike"]]) for s in left] == [
        (same["id"], [(windows, "120.00")]), (other["id"], [(clean, "60.00")])]
    # Saving it again doesn't answer the question for anybody.
    await shop.change(same, description="نسخة أصلية")
    assert await shop.item(same) is None
    answer = {"services": [{"id": same["id"], "same_as": windows}, {"id": other["id"]}]}
    await shop.no(403, "", "cashier", "POST", "/helpdesk/offerings/sell", answer)
    assert (await shop.ok("keeper", "POST", "/helpdesk/offerings/sell", answer))["items"] == []
    joined, apart = await shop.item(same), await shop.item(other)
    assert (str(joined.id), joined.retail_price, joined.price_from) == (windows, D("100.00"), False)  # the service's price counts
    assert str(apart.id) != clean and apart.retail_price == D("80.00")
    assert (await _sql(shop.env, "SELECT barcode, retail_price FROM products WHERE id = ANY(:i) ORDER BY name DESC", i=[uuid.UUID(windows), uuid.UUID(clean)])) \
        == [(None, D("60.00")), ("W-1", D("100.00"))]
    said = await _sql(shop.env, "SELECT details FROM audit_log WHERE entity_id = :p AND action_type = 'update'", p=uuid.UUID(windows))
    assert len(said) == 1 and "retail_price" in said[0][0]


async def test_a_sample_service_is_not_offered_for_sale():
    from app.framework import samples

    shop = await _open()
    await shop.product("تسطيب ويندوز", "120"), await shop.product("تنضيف", "60")
    sample, own = await shop.service("تسطيب ويندوز", "100", "fixed"), await shop.service()
    await _in_shop(shop.env, lambda s: samples.mark(s, shop.env["tenant_id"], "helpdesk_offerings", [uuid.UUID(sample["id"])]))
    assert [s["id"] for s in (await shop.ok("keeper", "GET", "/helpdesk/offerings/unsold"))["items"]] == [own["id"]]


async def test_an_item_is_one_services_and_an_answer_about_one_that_changed_is_refused_whole():
    shop = await _open()
    windows = await shop.product("ويندوز")
    first, second = await shop.service("ويندوز 10"), await shop.service("ويندوز 11")
    sell = "/helpdesk/offerings/sell"
    await shop.no(422, "", "keeper", "POST", sell, {"services": [{"id": first["id"], "same_as": windows}, {"id": second["id"], "same_as": windows}]})
    await shop.ok("keeper", "POST", sell, {"services": [{"id": first["id"], "same_as": windows}]})
    third = await shop.product("ويندوز 11 برو")
    await shop.ok("keeper", "DELETE", f"/products/{third}")
    for gone in (windows, third, str(shop.env["product_id"])):
        await shop.no(409, "حدّث الصفحة", "keeper", "POST", sell, {"services": [{"id": second["id"], "same_as": gone}]})
    assert await shop.item(second) is None


# ── At the till ──────────────────────────────────────────────────────────────────────────────────

async def test_a_service_that_starts_from_a_price_is_sold_from_it_up_and_its_line_keeps_it():
    shop = await _open()
    starts, fixed = await shop.item(await shop.service()), await shop.item(await shop.service("فتح باسورد", "50", "fixed"))
    up = await shop.line(await shop.ok("cashier", "POST", "/sales", shop.sale(starts.id, "120")))
    assert (up.unit_price, up.list_price) == (D("120.00"), D("80.00"))
    same = await shop.line(await shop.ok("cashier", "POST", "/sales", shop.sale(starts.id, "80")))
    assert (same.unit_price, same.list_price) == (D("80.00"), None)
    await shop.no(400, "بتبدأ من 80.00", "cashier", "POST", "/sales", shop.sale(starts.id, "79.99"))
    for price in ("50.01", "49"):
        await shop.no(400, "هو 50.00", "cashier", "POST", "/sales", shop.sale(fixed.id, price))
    # Below it takes what selling at another price always took: the shop's setting and the person's permission.
    below = {**shop.sale(starts.id, "70"), "shift_id": str(shop.env["senior_shift"])}
    await shop.no(400, "بتبدأ من 80.00", "senior", "POST", "/sales", below)
    await _setting(shop.env, "pos", allow_price_override=True)
    await shop.no(400, "بتبدأ من 80.00", "cashier", "POST", "/sales", shop.sale(starts.id, "70"))
    low = await shop.line(await shop.ok("senior", "POST", "/sales", below))
    assert (low.unit_price, low.list_price) == (D("70.00"), D("80.00"))


async def test_a_draft_and_a_quotation_keep_where_the_price_started():
    shop = await _open()
    starts = await shop.item(await shop.service())
    body = {"warehouse_id": str(shop.env["warehouse_id"]), "items": [{"product_id": str(starts.id), "qty": "1", "unit_price": "95"}]}
    for path in ("/sales/draft", "/sales/quotations"):
        assert (await shop.line(await shop.ok("cashier", "POST", path, body))).list_price == D("80.00")


async def test_a_sale_kept_on_the_till_is_taken_from_the_start_it_was_given():
    shop = await _open()
    made = await shop.service()
    item = await shop.item(made)
    kept = await shop.ok("cashier", "GET", "/pos/offline", warehouse_id=str(shop.env["warehouse_id"]))
    p = next(x for x in kept["products"] if x["id"] == str(item.id))
    assert (p["kind"], p["price_from"]) == ("service", True)
    offer = {"at": kept["at"], "retail": p["retail_price"], "wholesale": p["wholesale_price"], "sig": p["offer_sig"]}
    await shop.change(made, starting_amount="200", price_kind="fixed")
    sale = lambda price, given: shop.sale(item.id, price, line={"offer": given})  # noqa: E731
    for price in ("120", "80"):
        await shop.ok("cashier", "POST", "/sales", sale(price, offer))
    await shop.no(400, "", "cashier", "POST", "/sales", sale("79", offer))
    await shop.no(400, "", "cashier", "POST", "/sales", sale("120", None))
    # Nothing the till says of it is believed without the server's signature.
    goods = next(x for x in kept["products"] if x["id"] == str(shop.env["product_id"]))
    made_up = {"at": kept["at"], "retail": goods["retail_price"], "wholesale": goods["wholesale_price"], "price_from": True, "sig": goods["offer_sig"]}
    above = str(D(goods["retail_price"]) + 1)
    await shop.no(400, "", "cashier", "POST", "/sales", shop.sale(shop.env["product_id"], above, line={"offer": made_up}))


async def test_what_the_till_was_told_counts_not_what_the_service_costs_today():
    """A till that lost its connection knew «من 80». It is 130 by the time its sales arrive, in the week and after it."""
    shop = await _open()
    made = await shop.service()
    item = await shop.item(made)
    await shop.ok("keeper", "PUT", f"/products/{item.id}", {"barcode": "S-80"})
    scanned = (await shop.ok("cashier", "GET", "/pos/scan/S-80", warehouse_id=str(shop.env["warehouse_id"])))["product"]
    assert (scanned["kind"], scanned["price_from"], D(scanned["retail_price"])) == ("service", True, D("80"))
    kept = await shop.ok("cashier", "GET", "/pos/offline", warehouse_id=str(shop.env["warehouse_id"]))
    p = next(x for x in kept["products"] if x["id"] == str(item.id))
    offer = {"at": kept["at"], "retail": p["retail_price"], "wholesale": p["wholesale_price"], "sig": p["offer_sig"]}
    made = await shop.change(made, starting_amount="130")
    sale = lambda price, given, **line: shop.sale(item.id, price, line={"offer": given, **line})  # noqa: E731
    for price, start in (("120", D("80.00")), ("80", None), ("150", D("80.00"))):
        line = await shop.line(await shop.ok("cashier", "POST", "/sales", sale(price, offer, list_price="999")))
        assert (line.unit_price, line.list_price) == (D(price), start)
    assert (await shop.line(await shop.ok("cashier", "POST", "/sales", shop.sale(item.id, "150")))).list_price == D("130.00")

    # Too late to be taken at it: the answer says what changed, not that the cashier did what they may not.
    old = (datetime.now(UTC) - timedelta(days=offline.OFFER_DAYS, minutes=1)).isoformat(timespec="seconds")
    sig = await _in_shop(shop.env, lambda s: _signed(item.id, D("80"), D("0"), old))
    late = {**offer, "at": old, "sig": sig}
    for price in ("120", "80"):
        said = await shop.no(400, f"كان بيبدأ من 80.00 واتباع بـ {price}.00 وبقى بيبدأ من 130.00", "cashier", "POST", "/sales", sale(price, late))
        assert f"it started from 80.00, was sold at {price}.00 and now starts from 130.00" in said["detail_en"]
    await shop.no(400, "«تنضيف لابتوب» بتبدأ من 130.00", "cashier", "POST", "/sales", sale("70", late))
    await shop.change(made, price_kind="fixed")
    await shop.no(400, "وبقى 130.00", "cashier", "POST", "/sales", sale("120", late))
    # Sent again by whoever may sell at another price: the line keeps the start the customer was told.
    await _setting(shop.env, "pos", allow_price_override=True)
    sent = await shop.ok("senior", "POST", "/sales", {**sale("120", late), "shift_id": str(shop.env["senior_shift"])})
    assert (await shop.line(sent)).list_price == D("80.00")


async def _signed(product_id, retail, wholesale, at):
    return offline._sign(product_id, retail, wholesale, at, True)


# ── On a repair ──────────────────────────────────────────────────────────────────────────────────

async def test_a_repairs_price_from_a_service_is_sold_as_that_service():
    shop = await _open()
    made = await shop.service()
    boss, desk = Desk(shop.env, "boss"), Desk(shop.env)
    [offered] = (await boss.ok("GET", "/services"))["items"]
    assert offered == {"id": made["id"], "name": "تنضيف لابتوب", "name_en": None, "price": "80.00", "price_from": True}
    await desk.no(403, "", "GET", "/services")
    await desk.book()
    given = (await desk.by("boss").ok("POST", f"{desk.ticket}/price", amount="130", note="تنضيف لابتوب", offering_id=made["id"]))["item"]["price"]
    assert (given["offering_id"], given["state"]) == (made["id"], "asked")  # the customer still answers
    await desk.no(409, "ما وافقش", "POST", f"{desk.ticket}/invoice", **{**desk.bill(), "price_id": given["id"]})
    yes = (await desk.ok("POST", f"{desk.ticket}/price-answer", price_id=given["id"], answer="approved", via="counter"))["item"]["price"]
    await desk.ready()
    billed = await desk.ok("POST", f"{desk.ticket}/invoice", **{**desk.bill(), "price_id": yes["id"]})
    line = await shop.line(billed["bill"]["invoice"])
    assert (line.product_id, line.unit_price, line.list_price, line.note) == ((await shop.item(made)).id, D("130.00"), D("80.00"), "لابتوب")


async def test_parts_beside_a_service_leave_it_what_is_left_of_the_price():
    shop = await _open()
    made = await shop.service()
    desk = await Desk(shop.env).book()
    given = (await desk.by("boss").ok("POST", f"{desk.ticket}/price", amount="164", note="قطعة وتنضيف", offering_id=made["id"]))["item"]["price"]
    await desk.ok("POST", f"{desk.ticket}/price-answer", price_id=given["id"], answer="approved", via="counter")
    await desk.add()  # 114 of it
    await desk.ready()
    billed = await desk.ok("POST", f"{desk.ticket}/invoice", **{**desk.bill(), "price_id": given["id"]})
    rows = await _sql(shop.env, "SELECT product_id, unit_price, list_price, note FROM sale_items WHERE sale_id = :s AND product_id <> :p",
                      s=uuid.UUID(billed["bill"]["invoice"]["id"]), p=shop.env["product_id"])
    assert [tuple(r) for r in rows] == [((await shop.item(made)).id, D("50.00"), None, "قطعة وتنضيف")]


async def test_a_service_stopped_after_its_price_was_given_is_still_what_the_invoice_says():
    shop = await _open()
    made, other = await shop.service(), await shop.service("فتح باسورد", "50", "fixed")
    desk = await Desk(shop.env).book()
    price = lambda **b: desk.by("boss").ok("POST", f"{desk.ticket}/price", **b)  # noqa: E731
    await price(amount="130", offering_id=made["id"])
    await shop.stop(made)
    await shop.stop(other)
    given = (await price(amount="140", offering_id=made["id"]))["item"]["price"]
    await desk.by("boss").no(409, "اختار تاني", "POST", f"{desk.ticket}/price", amount="50", offering_id=other["id"])
    await desk.ok("POST", f"{desk.ticket}/price-answer", price_id=given["id"], answer="approved", via="counter")
    await desk.ready()
    billed = await desk.ok("POST", f"{desk.ticket}/invoice", **{**desk.bill(), "price_id": given["id"]})
    assert (await shop.line(billed["bill"]["invoice"])).product_id == (await shop.item(made)).id


async def test_a_repair_offers_no_services_where_there_are_none():
    shop = await _open(modules=("repairs",))
    assert (await Desk(shop.env, "boss").ok("GET", "/services"))["items"] == []
    assert READY  # the stages the other tests walk


# ── On the site, and from a file ─────────────────────────────────────────────────────────────────

async def test_the_site_shows_a_service_with_the_services_only(monkeypatch):
    from sqlalchemy import select

    from app.activities.general.modules.inventory.models.product import Product

    shop = await _open(modules=("repairs", "helpdesk", "website", "site"))
    loose, made = await shop.product("توصيل"), await shop.service()
    shown = await _in_shop(shop.env, lambda s: s.scalars(select(Product.id).where(Product.tenant_id == shop.env["tenant_id"], medicines.on_site())))
    ids = set(shown)
    assert uuid.UUID(loose) in ids and (await shop.item(made)).id not in ids
    monkeypatch.setattr("app.core.config.settings.SIMPLE_STUDIO_WORKSPACES", "*")
    listed = (await shop.ok("keeper", "GET", "/site/module-settings/inventory/simple/products", per_page=100))["items"]
    assert loose in {p["id"] for p in listed} and str((await shop.item(made)).id) not in {p["id"] for p in listed}


async def test_a_category_of_only_controlled_medicines_and_services_has_no_page():
    from sqlalchemy import select

    from app.activities.general.modules.inventory.models.product import Category, Product

    shop = await _open()
    kept_in = {}
    for name in ("جدول", "مختلط"):
        kept_in[name] = (await shop.ok("keeper", "POST", "/categories", {"name": name}))["id"]
        drug = await shop.product(f"دوا {name}", category_id=kept_in[name])
        await _sql(shop.env, "UPDATE products SET extra = extra || '{\"is_controlled\": true}' WHERE id = :p", p=uuid.UUID(drug))
        service = await shop.item(await shop.service(f"خدمة {name}"))
        await shop.ok("keeper", "PUT", f"/products/{service.id}", {"category_id": kept_in[name]})
    await shop.product("شامبو", category_id=kept_in["مختلط"])
    hidden = await _in_shop(shop.env, lambda s: s.scalars(select(Category.name).where(
        Category.tenant_id == shop.env["tenant_id"], medicines.only_controlled(shop.env["tenant_id"], Product.category_id, Category.id))))
    assert set(hidden) == {"جدول"}
