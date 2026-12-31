"""«مين عمل إيه» (platform/audit/activity.py): what a row says, who may read it, what «محتاج مراجعة» lists,
and that its Excel file holds what the page shows. The rows come from the real actions, but for those no
present code writes: a row from before old values were kept, and what a clinic or a repair keeps."""
import io
import json
import uuid

import openpyxl
import pytest
from sqlalchemy import text

from app.db.base import engine
from app.platform.auth.routes import auth
from tests.test_activity_recording import _user, made, pytestmark, shop  # noqa: F401  (the fixtures)


@pytest.fixture(autouse=True)
def many_sign_in(monkeypatch):
    from main import app

    # The limiter counts the whole run's sign-ins as one address.
    monkeypatch.setitem(app.dependency_overrides, auth.login_limiter, lambda: None)


async def _page(shop, h=None, status=200, **asked):  # noqa: F811
    r = await shop.c.get("/audit/activity", params={k: v for k, v in asked.items() if v is not None}, headers=h or shop.h)
    assert r.status_code == status, r.text[:300]
    return r.json()


def _plain(row) -> str:
    return row["what"].replace("\u2068", "").replace("\u2069", "")


def _change(row) -> tuple:
    """((the text it was, is it money), the same of what it is)"""
    return tuple((row["change"][side]["text"], row["change"][side]["money"]) for side in ("was", "now"))


async def _said(shop, h=None, **asked):  # noqa: F811
    return [_plain(r) for r in (await _page(shop, h, **asked))["items"]]


async def _insert(shop, entity, action, details, reason=None, branch=None, entity_id=None, name="سيد"):  # noqa: F811
    async with engine.begin() as c:
        await c.execute(text("INSERT INTO audit_log (id, tenant_id, entity_type, action_type, entity_id, user_name, branch_id, reason, details) "
                             "VALUES (gen_random_uuid(), :t, :e, :a, :i, :n, :b, :r, :d)"),
                        {"t": shop.tid, "e": entity, "a": action, "i": entity_id or uuid.uuid4(), "n": name, "b": branch, "r": reason, "d": json.dumps(details)})


async def _signed_in(shop, grants, branches=()):  # noqa: F811
    """A person whose own role holds `grants`, in `branches`: (their account, their headers)."""
    role = (await shop.do("POST", "/authz/access/roles", {"name": f"دور {uuid.uuid4().hex[:4]}", "grants": grants}))[0]
    user, body, _ = await _user(shop)
    await shop.do("PUT", f"/authz/access/users/{user['id']}/roles", {"role_ids": [role["id"]], "active_role_id": role["id"]})
    await shop.do("PUT", f"/users/{user['id']}/warehouses", {"warehouse_ids": list(branches)})
    slug = await _slug(shop)
    r = await shop.c.post("/auth/login", json={"username": body["username"], "password": body["password"], "tenant_slug": slug})
    assert r.status_code == 200, r.text[:300]
    shop.c.cookies.clear()
    return user, {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _slug(shop):  # noqa: F811
    async with engine.connect() as c:
        return await c.scalar(text("SELECT slug FROM tenants WHERE id = :t"), {"t": shop.tid})


async def _sales(shop):  # noqa: F811
    """A product, an open shift, a plain sale, one with a discount, one below its price and one above it."""
    product = (await shop.do("POST", "/products", {"name": "كراسة", "retail_price": "12", "cost_price": "7"}))[0]
    move = {"product_id": product["id"], "warehouse_id": shop.wh}
    await shop.do("POST", "/stock/movements", {**move, "movement_type": "opening_stock", "qty": "50", "unit_cost": "7"})
    await shop.do("POST", "/modules/pos/settings", {"settings": {"allow_price_override": True}})
    shift = (await shop.do("POST", "/shifts/open", {"warehouse_id": shop.wh, "initial_amount": "0"}))[0]
    line = {"product_id": product["id"], "qty": "1", "unit_price": "12"}
    sales = [(await shop.do("POST", "/sales", {"warehouse_id": shop.wh, "items": [i], **more}))[0]
             for i, more in ((line, {}), (line, {"discount_amount": "2"}), ({**line, "unit_price": "9"}, {}), ({**line, "unit_price": "15"}, {}))]
    return product, shift, sales


async def test_a_row_says_who_what_and_what_it_was(shop):  # noqa: F811
    product = (await shop.do("POST", "/products", {"name": "كراسة", "retail_price": "15", "cost_price": "10"}))[0]
    await shop.do("PUT", f"/products/{product['id']}", {"retail_price": "12", "cost_price": "7"})
    row = (await _page(shop))["items"][0]
    assert (row["who"], row["role"] is not None, _plain(row)) == ("صاحب المحل", True, "تغيير سعر «كراسة»")
    assert _change(row) == (("15", True), ("12", True))
    assert [d["name"] for d in row["details"]] == ["سعر البيع", "سعر التكلفة"] and not row["old"]
    assert row["open"] == {"to": f"/products?open={product['id']}", "name": "افتح الصنف"}
    english = (await _page(shop, lang="en"))["items"][0]
    assert _plain(english) == "Price of “كراسة”" and english["details"][0]["name"] == "Selling price"

    shift = (await shop.do("POST", "/shifts/open", {"warehouse_id": shop.wh, "initial_amount": "100"}))[0]
    await shop.do("POST", f"/shifts/{shift['id']}/close", {"closing_balance": "95", "next_day_drawer": "50", "notes": "فكة ناقصة"})
    row = (await _page(shop))["items"][0]
    assert (_plain(row), row["reason"], row["branch"]) == ("قفل الوردية", "فكة ناقصة", "الفرع الرئيسي")
    assert row["change"]["was"] is None and row["change"]["now"] == {"text": "عجز 5.00", "money": False, "bad": True}
    assert [d["now"]["text"] for d in row["details"] if d["name"] == "الباقي، وما اتقالش راح فين"] == ["45.00"]  # the shortage comes first

    user, body, _ = await _user(shop)
    held = (await shop.do("GET", f"/permissions/{user['id']}"))[0]["permissions"]
    await shop.do("PUT", f"/permissions/{user['id']}", {"permissions": [*held, "inventory"], "is_manager": False})
    row = (await _page(shop))["items"][0]
    assert _plain(row) == "صلاحيات سيد" and row["change"]["now"]["text"].startswith("+ ") and "inventory" not in row["change"]["now"]["text"]
    for _ in range(3):
        await shop.do("POST", "/auth/login", {"username": body["username"], "password": "wrong-One-1", "tenant_slug": await _slug(shop)}, 401, {})
    row = (await _page(shop))["items"][0]
    assert (row["who"], row["role"], _plain(row), row["change"]["now"]["text"]) == (None, None, "كلمة السر غلط على حساب سيد", "3 مرات")


async def test_what_someone_does_changed_on_their_page(shop):  # noqa: F811
    user, _, _ = await _user(shop)
    work = (await shop.do("GET", f"/users/{user['id']}/work"))[0]
    roles = {r["code"]: r for r in (await shop.do("GET", "/authz/access/roles"))[0]}
    wanted = {k: v for k, v in work.items() if k not in ("locked", "role_code")}
    await shop.do("PUT", f"/users/{user['id']}/work", {**wanted, "role_id": roles["storekeeper"]["id"], "permissions": roles["storekeeper"]["grants"]})
    row = (await _page(shop, kind="main"))["items"][0]
    assert _plain(row) == "تغيير شغل وصلاحيات سيد" and row["open"] == {"to": f"/settings/staff/{user['id']}", "name": "افتح صفحته"}
    assert (row["change"]["was"]["text"], row["change"]["now"]["text"]) == ("كاشير", "أمين مخازن") and not row["old"]
    assert {"الدور", "اتضاف", "اتشال"} <= {d["name"] for d in row["details"]}
    english = (await _page(shop, kind="main", lang="en"))["items"][0]
    assert _plain(english) == "Changed what سيد does" and english["change"]["was"]["text"] == "Cashier"


async def test_a_role_s_highest_discount_says_whose_and_what_it_was(shop):  # noqa: F811
    mine = (await shop.do("POST", "/authz/access/roles", {"name": "بياع الجملة", "grants": ["pos", "sales:discount"]}))[0]
    for code, name in (("cashier", "كاشير"), (mine["code"], "بياع الجملة")):
        await shop.do("PUT", "/settings/values", {"values": {f"sales.discount_limits@{code}": 5}})
        row = (await _page(shop, kind="main"))["items"][0]
        assert (_plain(row), row["change"]["name"]) == ("تغيير في الإعدادات", f"أقصى خصم % ({name})")
        assert (row["change"]["was"]["text"], row["change"]["now"]["text"]) == ("0", "5")
    names = [r["change"]["name"] for r in (await _page(shop, kind="main", lang="en"))["items"][:2]]
    assert names == ["Highest discount % (بياع الجملة)", "Highest discount % (Cashier)"]


async def test_worth_a_look(shop):  # noqa: F811
    product, shift, sales = await _sales(shop)
    counts = {"warehouse_id": shop.wh, "items": [{"product_id": product["id"], "qty": "44"}]}  # 46 are recorded
    await shop.do("POST", "/inventory/stock/counts", counts)
    await shop.do("POST", "/inventory/stock/counts", {**counts, "items": [{"product_id": product["id"], "qty": "60"}]})
    await shop.do("PUT", f"/sales/{sales[0]['id']}/cancel")
    await shop.do("POST", f"/shifts/{shift['id']}/close", {"closing_balance": "500", "next_day_drawer": "0"})  # more than expected
    number = [s["invoice_number"] for s in sales]
    assert await _said(shop, kind="look") == ["قفل الوردية، وما اتقالش باقي الدرج راح فين", f"إلغاء فاتورة {number[0]}", "جرد «كراسة»", f"بيع «كراسة» بسعر تاني في فاتورة {number[2]}",
                                              f"خصم على فاتورة {number[1]}"]
    everything = await _said(shop, page_size=100)
    assert f"بيع «كراسة» بسعر تاني في فاتورة {number[3]}" in everything and f"فاتورة بيع {number[0]}" in everything
    below = next(r for r in (await _page(shop, kind="look"))["items"] if "بسعر تاني" in r["what"])
    assert _change(below) == (("12", True), ("9", True))


async def test_the_main_ones_leave_out_a_days_routine(shop):  # noqa: F811
    product, shift, sales = await _sales(shop)
    line = {"product_id": product["id"], "qty": "1", "unit_price": "12"}
    for more in ({}, {"discount": "3"}):
        draft = (await shop.do("POST", "/sales/draft", {"warehouse_id": shop.wh, "items": [{**line, **more}]}))[0]
        confirmed = (await shop.do("PUT", f"/sales/{draft['id']}/confirm"))[0]
    await shop.do("POST", f"/shifts/{shift['id']}/close", {"closing_balance": "500", "next_day_drawer": "0"})  # more than expected
    exact = (await shop.do("POST", "/shifts/open", {"warehouse_id": shop.wh, "initial_amount": "0"}))[0]
    await shop.do("POST", f"/shifts/{exact['id']}/close", {"closing_balance": "0", "next_day_drawer": "0"})
    for counted in ("44", "42"):  # as recorded, then two missing
        await shop.do("POST", "/inventory/stock/counts", {"warehouse_id": shop.wh, "items": [{"product_id": product["id"], "qty": counted}]})
    user, _ = await _signed_in(shop, [])
    await shop.do("POST", "/auth/login", {"username": user["username"], "password": "wrong-One-1", "tenant_slug": await _slug(shop)}, 401, {})

    main, everything = [await _page(shop, kind=kind, page_size=100) for kind in ("main", None)]
    shown = {r["id"] for r in main["items"]}
    left_out = [_plain(r) for r in everything["items"] if r["id"] not in shown]
    plain, off, below, above = (s["invoice_number"] for s in sales)
    assert {f"فاتورة بيع {plain}", "فتح وردية", "قفل الوردية", "جرد «كراسة»", "تسجيل دخول"} < set(left_out)
    assert left_out.count("قفل الوردية") == left_out.count("جرد «كراسة»") == 1  # the exact ones
    said = [_plain(r) for r in main["items"]]
    assert {f"خصم على فاتورة {off}", f"خصم على فاتورة {confirmed['invoice_number']}", f"بيع «كراسة» بسعر تاني في فاتورة {below}",
            f"بيع «كراسة» بسعر تاني في فاتورة {above}", "قفل الوردية، وما اتقالش باقي الدرج راح فين", "جرد «كراسة»", "إضافة صنف «كراسة»"} < set(said)
    assert any(s.startswith("كلمة السر غلط") for s in said) and main["total"] == len(said) and shown < {r["id"] for r in everything["items"]}
    assert {r["id"] for r in (await _page(shop, kind="look", page_size=100))["items"]} < shown  # what is worth a look is always there
    assert len(await _sheet(shop, kind="main")) == len(said) + 1


async def test_an_old_row_says_its_old_value_is_missing(shop):  # noqa: F811
    await _insert(shop, "product", "update", {"name": "مسطرة", "retail_price": "7.00", "is_active": True}, "تعديل المنتج")
    row = (await _page(shop))["items"][0]
    assert _plain(row) == "تعديل صنف «مسطرة»"  # the form sent a price: that it changed isn't known
    assert row["old"] and row["change"] is None and all(d["was"] is None for d in row["details"])


async def test_a_late_count_a_payment_never_taken_and_a_supplier_chosen_later(shop):  # noqa: F811
    async def reads(*row) -> tuple:
        await _insert(shop, *row)
        arabic, english = [(await _page(shop, lang=lang))["items"][0] for lang in (None, "en")]
        return _plain(arabic), _plain(english), arabic["change"]["now"]["text"]

    late = {"number": 7, "product": "مسطرة", "product_id": str(uuid.uuid4()), "counted": "3", "difference": "-2"}
    assert await reads("stocktake", "late_added", late) == (
        "إضافة عدّ وصل متأخر لصنف «مسطرة» في الجرد رقم 7", "Added a count that came late for “مسطرة” in stocktake no. 7", "-2")
    assert (await reads("stocktake", "late_left", late))[0::2] == ("ترك عدّ وصل متأخر لصنف «مسطرة» في الجرد رقم 7", "3")
    taken = {"customer_id": str(uuid.uuid4()), "amount": 250.0, "reason": "الكاشير سجّلها غلط"}
    assert await reads("customer_payment", "never_taken", taken) == (
        "إلغاء تحصيل ما اتاخدش من عميل", "Cancelled a payment never taken from a customer", "250")
    for kind in ("money", "look"):
        assert (await _page(shop, kind=kind))["items"][0]["reason"] == "الكاشير سجّلها غلط"
    assert await reads("purchase", "supplier", {"po_number": "PO-9", "supplier": "النور", "amount": "120.00"}) == (
        "اختيار المورد «النور» لأمر الشراء PO-9", "Chose the supplier “النور” of the purchase order PO-9", "120")


async def test_a_repair_sent_elsewhere_or_handed_over_with_no_invoice_is_no_corrected_name(shop):  # noqa: F811
    async def last(action, details, **asked) -> dict:
        await _insert(shop, "repair_ticket", action, details, "MNT-1")
        return (await _page(shop, **asked))["items"][0]

    moved = await last("change_branch", {"branch": {"from": "وسط البلد", "to": "المعادي"}})
    assert "تغيير فرع جهاز صيانة" in _plain(moved) and _change(moved) == (("وسط البلد", False), ("المعادي", False))
    gone = await last("hand_over_unbilled", {"unbilled_reason": "دفع لصاحب المحل"}, kind="look")
    assert "تسليم جهاز صيانة من غير فاتورة" in _plain(gone) and gone["reason"] == "دفع لصاحب المحل"
    # The price nobody billed is never a bare amount, which reads as money taken: not in the list, nor in its Excel file.
    priced = await last("hand_over_unbilled", {"unbilled_reason": "دفع لصاحب المحل", "agreed_price": "100.00"}, kind="look")
    assert (priced["change"]["name"], priced["change"]["now"]["text"]) == ("المتفق عليه", "100")
    assert "المتفق عليه: 100.00" in (await _sheet(shop, kind="look"))[1]
    # Rows from when all of it was one action.
    assert "with no invoice" in _plain(await last("update", {"invoice": {"old": None, "new": "من غير فاتورة: دفع"}}, kind="look", lang="en"))
    for action in ("correct_customer", "update"):
        assert "تصحيح اسم أو رقم العميل" in _plain(await last(action, {"customer_name": {"old": "منى", "new": "منى سالم"}}))
    assert _plain(await last("update", {"something_new": "x"})).startswith("تعديل تذكرة صيانة")


async def test_what_nobody_declared_is_never_shown(shop):  # noqa: F811
    await _insert(shop, "repair_ticket", "update", {"customer_phone": {"old": "01099988877", "new": "01055544433"}}, "R-1")
    await _insert(shop, "clinic_encounter", "create_encounter", {"encounter_ref": "ENC-1", "patient_name": "أم محمد", "icd10": "E11"},
                  "تسجيل كشف ENC-1 للمريض أم محمد — تشخيص E11")
    await _insert(shop, "clinic_access_grant", "break_glass", {"patient_id": 5, "reason": "نزيف حاد"}, "أم محمد — السبب: نزيف حاد")
    await _insert(shop, "supplier", "update", {"name": "المورد", "phone": "01012345678", "api_token": "tok-1"})
    await _insert(shop, "something", "old", {"password": "Hidden98765!"}, "Hidden98765!")
    said = json.dumps(await _page(shop), ensure_ascii=False)
    assert "ENC-1" in said and "حركة تانية" in said
    book = "".join(str(c) for row in await _sheet(shop) for c in row)
    for private in ("01099988877", "01055544433", "أم محمد", "E11", "نزيف", "01012345678", "tok-1", "Hidden98765!"):
        assert private not in said and private not in book, private


async def test_who_reads_what(shop):  # noqa: F811
    second = (await shop.do("POST", "/stock/warehouses", {"name": "فرع المعادي", "code": "WH9"}))[0]["id"]
    for branch in (shop.wh, second):
        shift = (await shop.do("POST", "/shifts/open", {"warehouse_id": branch, "initial_amount": "10"}))[0]
        await shop.do("POST", f"/shifts/{shift['id']}/close", {"closing_balance": "10", "next_day_drawer": "0"})
    await _insert(shop, "clinic_encounter", "create_encounter", {"encounter_ref": "ENC-1"}, branch=second)
    await _insert(shop, "clinic_access_grant", "break_glass", {}, branch=second)

    _, cashier = await _signed_in(shop, ["pos"], [second])
    await _page(shop, cashier, 403)
    _, one = await _signed_in(shop, ["audit"], [second])
    rows = [r for r in (await _page(shop, one, page_size=100))["items"] if r["what"] != "تسجيل دخول"]  # their own
    assert {r["branch"] for r in rows} == {"فرع المعادي"} and len(rows) == 3  # opened, closed, and the branch itself
    await _page(shop, one, 403, branch=shop.wh)
    offered = (await shop.c.get("/audit/activity/filters", headers=one)).json()
    assert [b["name"] for b in offered["branches"]] == ["فرع المعادي"] and "clinic" not in [k["id"] for k in offered["kinds"]]
    _, doctor = await _signed_in(shop, ["audit", "clinic:view"], [second])
    assert [r for r in await _said(shop, doctor) if "كشف" in r or "ملف" in r] == ["تسجيل كشف ENC-1"]
    _, officer = await _signed_in(shop, ["audit", "clinic:view", "clinic:privacy"], [second])
    assert "فتح ملف مريض للطوارئ" in await _said(shop, officer)

    # Every branch, and still nothing about an account with more rights: the owner's here.
    boss = (await shop.do("GET", "/auth/me"))[0]
    seller, _, _ = await _user(shop)
    for about in (boss["id"], seller["id"]):
        await _insert(shop, "user", "reset_password", {}, entity_id=about)
    held = (await shop.do("GET", f"/permissions/{seller['id']}"))[0]["permissions"]
    someone, manager = await _signed_in(shop, ["audit", "supervise", *held])
    await shop.do("PUT", f"/users/{someone['id']}/work", {**(await shop.do("GET", f"/users/{someone['id']}/work"))[0], "all_branches": True})
    seen = await _said(shop, manager, kind="people", page_size=100)
    assert "كلمة سر جديدة لـ سيد" in seen and not [r for r in seen if "صاحب المحل" in r]
    assert "كلمة سر جديدة لـ صاحب المحل" in await _said(shop, kind="people", page_size=100)


async def _prices_changed(shop):  # noqa: F811
    """What a manager of one of two branches reads of the price changes of five people."""
    second = (await shop.do("POST", "/stock/warehouses", {"name": "فرع المعادي", "code": "WH9"}))[0]["id"]
    _, manager = await _signed_in(shop, ["audit", "inventory"], [second])
    _, his = await _signed_in(shop, ["inventory"], [second])
    _, away = await _signed_in(shop, ["inventory"], [shop.wh])
    _, above = await _signed_in(shop, ["inventory", "finance"], [second])
    for name, h in (("بتاعه", manager), ("موظف عنده", his), ("فرع تاني", away), ("أعلى منه", above), ("المالك", shop.h)):
        product = (await shop.do("POST", "/products", {"name": name, "retail_price": "15", "cost_price": "10"}))[0]
        await shop.do("PUT", f"/products/{product['id']}", {"retail_price": "12"}, 200, h)
    return second, manager, [s for s in await _said(shop, manager, kind="main", page_size=100) if s.startswith("تغيير سعر")]


async def test_a_branch_manager_reads_what_his_people_did_for_the_whole_shop(shop):  # noqa: F811
    second, manager, seen = await _prices_changed(shop)
    assert {"تغيير سعر «بتاعه»", "تغيير سعر «موظف عنده»"} <= set(seen)
    # Asked for by its name, the branch lists what happened in it.
    assert not [s for s in await _said(shop, manager, branch=second, page_size=100) if s.startswith("تغيير سعر")]


async def test_a_branch_manager_reads_nothing_the_head_office_did_for_the_whole_shop(shop):  # noqa: F811
    _, _, seen = await _prices_changed(shop)
    assert not {"تغيير سعر «فرع تاني»", "تغيير سعر «أعلى منه»", "تغيير سعر «المالك»"} & set(seen)
    assert len([s for s in await _said(shop, page_size=100) if s.startswith("تغيير سعر")]) == 5  # the owner reads them all


async def _sheet(shop, **asked):  # noqa: F811
    r = await shop.c.get("/audit/activity/export", params=asked, headers=shop.h)
    assert r.status_code == 200, r.text[:300]
    return [list(row) for row in openpyxl.load_workbook(io.BytesIO(r.content)).active.iter_rows(values_only=True)]


async def test_a_list_has_signs_only_where_it_may_add_or_take_away(shop):  # noqa: F811
    async def lists() -> set[str]:
        row = (await _page(shop))["items"][0]
        return {row["change"]["now"]["text"], *(d["now"]["text"] for d in row["details"])}

    for action, key in (("install", "added"), ("uninstall", "removed")):
        await _insert(shop, "module", action, {key: ["repairs", "helpdesk"]})
        names = await lists()
        assert len(names) == 1 and "، " in "".join(names) and not {"+", "−"} & set("".join(names)), names
    role = (await shop.do("POST", "/authz/access/roles", {"name": "بياع", "grants": ["pos", "sales:discount"]}))[0]
    assert not any("+" in text for text in await lists())  # «إضافة دور» says it
    await shop.do("PUT", f"/authz/access/roles/{role['id']}", {"name": "بياع", "grants": ["pos", "customers"]})
    assert {text[:2] for text in await lists()} == {"+ ", "− "}


async def test_filters_pages_and_the_file(shop):  # noqa: F811
    await _sales(shop)
    all_of_it = await _page(shop, page_size=100)
    pages = [await _page(shop, page=n, page_size=4) for n in range(1, all_of_it["total"] // 4 + 2)]
    assert [r["id"] for p in pages for r in p["items"]] == [r["id"] for r in all_of_it["items"]] and {p["total"] for p in pages} == {all_of_it["total"]}
    kinds = [k["id"] for k in (await shop.c.get("/audit/activity/filters", headers=shop.h)).json()["kinds"]]
    assert kinds[:5] == ["sales", "money", "stock", "people", "settings"]
    of_kinds = [(await _page(shop, kind=k, page_size=100))["total"] for k in kinds]
    assert sum(of_kinds) == all_of_it["total"] and of_kinds[0] == 4
    await _page(shop, status=422, kind="nothing")
    me = (await shop.do("GET", "/auth/me"))[0]["id"]
    assert (await _page(shop, who=me))["total"] and not (await _page(shop, who=str(uuid.uuid4())))["total"]
    assert not (await _page(shop, to_date="2020-01-01"))["total"] and (await _page(shop, from_date="2020-01-01"))["total"] == all_of_it["total"]

    file = await _sheet(shop, kind="look")
    shown = (await _page(shop, kind="look", page_size=100))["items"]
    assert file[0] == ["التاريخ", "مين", "عمل إيه", "كان", "بقى", "التفاصيل", "الفرع", "السبب"]
    assert [row[2] for row in file[1:]] == [_plain(r) for r in shown] and (file[1][3], file[1][4]) == (12, 9)


async def test_a_file_that_leaves_lines_out_says_so(shop, monkeypatch):  # noqa: F811
    from app.framework import sheets

    await _sales(shop)
    all_of_it = await _page(shop, page_size=100)
    total = all_of_it["total"]
    monkeypatch.setattr(sheets, "EXPORT_LIMIT", total)  # it all fits
    assert (await _sheet(shop))[0][0] == "التاريخ"
    monkeypatch.setattr(sheets, "EXPORT_LIMIT", 3)
    asks = await shop.c.get("/audit/activity/export", headers=shop.h)
    assert asks.status_code == 409 and asks.json()["detail"] == f"أحدث 3 سطر من {total}. قلّل المدة عشان تاخد الباقي."
    file = await _sheet(shop, cut="true")
    oldest, newest = (f"{file[n][0]:%d/%m/%Y %H:%M}" for n in (-1, 2))
    assert file[0][0] == f"أحدث 3 سطر من {total}، من {oldest} لحد {newest}. قلّل المدة عشان تاخد الباقي."
    assert file[1][0] == "التاريخ" and [r[2] for r in file[2:]] == [_plain(r) for r in all_of_it["items"][:3]]


async def test_every_declared_record_is_really_there():
    from app.platform.audit import actions

    async with engine.connect() as c:
        for code in actions.owners().values():
            for name, record in getattr(code, "RECORDS", {}).items():
                await c.execute(text(f"SELECT id, tenant_id, {record.column} FROM {record.table} LIMIT 0"))  # noqa: S608
                assert not record.page or record.open_ar and record.open_en, name
