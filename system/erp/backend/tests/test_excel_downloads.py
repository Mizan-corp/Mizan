"""Each page's Excel download holds the rows the page lists with the same search and filters, follows the
user's permissions and branches, and never turns text into a formula."""
import io
import threading
import uuid

import openpyxl
from app.framework import sheets
from app.platform.tenancy import clock
from tests.test_b_platform import _user
from tests.test_reporting import _auth, _client, _scenario, _sql, cleanup_db_connections, pytestmark  # noqa: F401


def _sheet(r) -> list[dict]:
    assert r.status_code == 200, r.text
    ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
    assert ws.sheet_view.rightToLeft
    heads = [c.value for c in ws[1]]
    return [dict(zip(heads, row, strict=True)) for row in ws.iter_rows(min_row=2)]


def _values(r, column: str) -> list:
    return sorted(row[column].value for row in _sheet(r))


async def _parties(env) -> None:
    for table, more, value in (("customers", ", is_cash", ", false"), ("suppliers", "", "")):
        for name, phone, balance, active in (("=1+1", "01000000031", 5, True), ("+شركة النصر", "+201000000032", 0, True),
                                             ("@هناء", "01000000033", 0, True), ("-موقوف عليه", "01000000034", 70, False),
                                             ("موقوف خالص", "01000000035", 0, False)):
            await _sql(env, f"INSERT INTO {table} (id, tenant_id, name, phone, balance, is_active{more}) VALUES (:id, :t, :n, :p, :b, :a{value})",
                       id=uuid.uuid4(), t=env["tenant_id"], n=name, p=phone, b=balance, a=active)


async def test_text_is_never_a_formula_and_phones_keep_their_zero():
    env = await _scenario()
    await _parties(env)
    await _sql(env, "UPDATE products SET name = '=HYPERLINK(\"http://x\")' WHERE id = :p", p=env["product_id"])
    h = _auth(env["users"]["manager"], env["tenant_id"])
    async with _client() as c:
        for path in ("/contacts/customers/export", "/purchases/suppliers/export"):
            rows = {row["الاسم"].value: row for row in _sheet(await c.get(path, headers=h))}
            for name in ("=1+1", "+شركة النصر", "@هناء", "-موقوف عليه"):
                assert rows[name]["الاسم"].data_type == "s" and rows[name]["الاسم"].quotePrefix, (path, name)
            assert rows["=1+1"]["الهاتف"].value == "01000000031" and rows["=1+1"]["الهاتف"].data_type == "s"
            assert rows["+شركة النصر"]["الهاتف"].value == "+201000000032"
        for path, params in (("/inventory/products/export", {}), ("/export/stock", {}),
                             ("/inventory/stock/export", {"warehouse_id": str(env["warehouse_id"])})):
            assert [row["الاسم"].data_type for row in _sheet(await c.get(path, params=params, headers=h))][0] == "s", path
        # The sales export, by a customer's name.
        customer = (await _sql(env, "SELECT id FROM customers WHERE name = '=1+1' AND tenant_id = :t", t=env["tenant_id"]))[0][0]
        await _sql(env, "UPDATE sales SET customer_id = :c WHERE tenant_id = :t", c=customer, t=env["tenant_id"])
        for path in ("/export/sales", "/sales/export"):
            names = [row["العميل"] for row in _sheet(await c.get(path, headers=h))]
            assert names and all(n.value == "=1+1" and n.data_type == "s" for n in names)


async def test_a_sale_to_no_one_by_name_says_what_the_page_says():
    """«عميل نقدي», as the sales page and the printed invoice write it, not an empty cell (#539)."""
    env = await _scenario()
    t = env["tenant_id"]
    await _sql(env, "UPDATE sales SET customer_id = NULL, buyer_name = NULL WHERE tenant_id = :t", t=t)
    named = (await _sql(env, "SELECT id FROM sales WHERE tenant_id = :t AND status = 'confirmed' ORDER BY created_at LIMIT 1", t=t))[0][0]
    await _sql(env, "UPDATE sales SET buyer_name = 'هناء' WHERE id = :id AND tenant_id = :t", id=named, t=t)
    async with _client() as c:
        for path in ("/sales/export", "/export/sales"):
            names = _values(await c.get(path, headers=_auth(env["users"]["manager"], t)), "العميل")
            assert len(names) > 1 and names.count("هناء") == 1 and set(names) == {"هناء", "عميل نقدي"}, (path, names)


async def test_customers_and_suppliers_are_the_ones_listed():
    env = await _scenario()
    await _parties(env)
    h = _auth(env["users"]["manager"], env["tenant_id"])
    async with _client() as c:
        for what, export in (("customers", "/contacts/customers/export"), ("suppliers", "/purchases/suppliers/export")):
            for params in ({}, {"search": "شركة"}, {"search": "0100000003"}, {"include_inactive": "true"},
                           {"inactive_with_balance": "true"}):
                listed = (await c.get(f"/{what}", params=params, headers=h)).json()
                listed = sorted(p["name"] for p in (listed if isinstance(listed, list) else listed["items"]))
                file = await c.get(export, params={"include_inactive": "false", **params}, headers=h)
                assert listed and _values(file, "الاسم") == listed, (what, params)
        clerk = _auth(env["users"]["clerk"], env["tenant_id"])
        assert (await c.get("/purchases/suppliers/export", headers=clerk)).status_code == 403
        # The old address still answers, with every record.
        assert len(_sheet(await c.get("/export/customers", headers=h))) >= 5


async def test_the_customers_file_says_where_each_account_stands():
    env = await _scenario()
    accounts = {"عليه": (70, None, "عليه مستحق"), "فوق السقف": (70, 50, "تجاوز السقف"), "دافع مقدم": (-150, 50, "ليه عندك"), "مخلّص": (0, None, "خالص")}
    for name, (balance, limit, _) in accounts.items():
        await _sql(env, "INSERT INTO customers (id, tenant_id, name, balance, credit_limit, is_active, is_cash) VALUES (:id, :t, :n, :b, :l, true, false)",
                   id=uuid.uuid4(), t=env["tenant_id"], n=name, b=balance, l=limit)
    async with _client() as c:
        rows = {row["الاسم"].value: row for row in _sheet(await c.get("/contacts/customers/export", headers=_auth(env["users"]["manager"], env["tenant_id"])))}
    for name, (balance, _, state) in accounts.items():
        assert (rows[name]["الرصيد"].value, rows[name]["حالة الائتمان"].value) == (balance, state), name


async def test_products_and_stock_are_the_ones_listed():
    env = await _scenario()
    t = env["tenant_id"]
    for name, code, active in (("كابل", "C-1", True), ("كابل قديم", "C-2", False), ("لمبة", "L-1", True)):
        await _sql(env, "INSERT INTO products (id, tenant_id, name, code, unit, retail_price, wholesale_price, cost_price, is_active) "
                        "VALUES (:id, :t, :n, :c, 'قطعة', 10, 9, 5, :a)", id=uuid.uuid4(), t=t, n=name, c=code, a=active)
    h = _auth(env["users"]["manager"], t)
    async with _client() as c:
        for params in ({"status": "active"}, {"status": "inactive"}, {"status": "active", "search": "كابل"}, {"status": "active", "search": "l-1"}):
            listed = sorted(p["name"] for p in (await c.get("/products", params=params, headers=h)).json()["items"])
            assert listed and _values(await c.get("/inventory/products/export", params=params, headers=h), "الاسم") == listed, params
        # The products a notice names (`ids`), and no cost written where none is known.
        named = (await c.get("/products", params={"search": "كابل"}, headers=h)).json()["items"][0]["id"]
        assert _values(await c.get("/inventory/products/export", params={"ids": [named]}, headers=h), "الاسم") == ["كابل"]
        # Stock: a branch lists what it counted, and the rest with no quantity.
        stock = {"warehouse_id": str(env["warehouse2_id"])}
        rows = {row["الاسم"].value: row for row in _sheet(await c.get("/inventory/stock/export", params=stock, headers=h))}
        assert set(rows) == {"صنف", "كابل", "لمبة"}
        assert rows["صنف"]["الكمية"].value == 47 and rows["صنف"]["الحالة"].value == "متوفر"
        assert rows["كابل"]["الكمية"].value is None and rows["كابل"]["الحالة"].value == "لسه ما اتجردش"
        assert _values(await c.get("/inventory/stock/export", params={**stock, "state": "uncounted"}, headers=h), "الاسم") == ["كابل", "لمبة"]
        assert _values(await c.get("/inventory/stock/export", params={**stock, "search": "لمبة"}, headers=h), "الاسم") == ["لمبة"]


async def test_a_branch_s_stock_is_filtered_by_state_on_all_its_products():
    """Each state holds what the screen marks with it, whatever page it would be on, and the download holds the same."""
    env = await _scenario()
    t, here, other = env["tenant_id"], env["warehouse_id"], env["warehouse2_id"]
    await _sql(env, "DELETE FROM warehouse_product_status WHERE tenant_id = :t AND product_id = :p", t=t, p=env["product_id"])
    # (name, reorder point, counted here at, counted in the other branch at, more)
    for name, point, mine, theirs, more in (
        ("a متوفر", 0, 50, None, {}), ("b وصل للحد", 10, 4, 5, {}), ("c خلص", 0, 0, None, {}), ("d خلص هنا", 0, 0, 40, {}),
        ("e ما اتجردش", 0, None, 9, {}), ("f خلص هناك", 3, None, 0, {}), ("g خدمة", 0, None, None, {"kind": "service"}),
        ("h ما بيتعدش", 0, None, None, {"never": True}), ("i قرّب هنا", 5, 3, 40, {})):
        pid = uuid.uuid4()
        await _sql(env, "INSERT INTO products (id, tenant_id, name, unit, retail_price, wholesale_price, cost_price, is_active, reorder_point, "
                        "stock_status, kind, never_count) VALUES (:id, :t, :n, 'قطعة', 10, 9, 5, true, :r, :s, :k, :nv)", id=pid, t=t, n=name, r=point,
                   s="untracked" if mine is None and theirs is None else "tracked", k=more.get("kind", "stocked"), nv=more.get("never", False))
        for branch, qty in ((here, mine), (other, theirs)):
            if qty is not None:
                await _sql(env, "INSERT INTO warehouse_product_status (tenant_id, warehouse_id, product_id, status) VALUES (:t, :w, :p, 'tracked')", t=t, w=branch, p=pid)
                await _sql(env, "INSERT INTO stock_balances (tenant_id, warehouse_id, product_id, qty) VALUES (:t, :w, :p, :q)", t=t, w=branch, p=pid, q=qty)
    h = _auth(env["users"]["manager"], t)
    async with _client() as c:
        for state, names in (("in_stock", ["a متوفر"]), ("low_stock", ["b وصل للحد"]), ("out_of_stock", ["c خلص"]), ("out_here", ["d خلص هنا"]), ("low_here", ["i قرّب هنا"]),
                             ("uncounted", ["e ما اتجردش", "f خلص هناك", "صنف"])):
            r = (await c.get("/products", params={"warehouse_id": str(here), "stock_state": state, "page_size": 1}, headers=h)).json()
            assert r["total"] == r["pages"] == len(names), (state, r)
            listed = (await c.get("/products", params={"warehouse_id": str(here), "stock_state": state}, headers=h)).json()
            assert sorted(p["name"] for p in listed["items"]) == names, state
            assert _values(await c.get("/inventory/stock/export", params={"warehouse_id": str(here), "state": state}, headers=h), "الاسم") == names, state
        assert (await c.get("/products", params={"stock_state": "in_stock"}, headers=h)).status_code == 422


async def test_sales_expenses_and_purchases_are_the_ones_listed():
    env = await _scenario()
    t, wh1, wh2 = env["tenant_id"], env["warehouse_id"], env["warehouse2_id"]
    supplier = uuid.uuid4()
    await _sql(env, "INSERT INTO suppliers (id, tenant_id, name) VALUES (:id, :t, 'السويدي')", id=supplier, t=t)
    for number, status, branch in (("PO-1", "draft", wh1), ("PO-2", "cancelled", wh2)):
        await _sql(env, "INSERT INTO purchase_orders (id, tenant_id, po_number, supplier_id, warehouse_id, status, created_by) "
                        "VALUES (:id, :t, :n, :s, :w, CAST(:st AS po_status_enum), :u)",
                   id=uuid.uuid4(), t=t, n=number, s=supplier, w=branch, st=status, u=env["users"]["manager"])
    await _sql(env, "INSERT INTO expenses (id, tenant_id, amount, description, date, status, payment_method) "
                    "VALUES (:id, :t, 9, '=كهرباء', :on, 'draft', 'cash')", id=uuid.uuid4(), t=t, on=clock.today())
    await _sql(env, "UPDATE sales SET status = 'cancelled' WHERE id = (SELECT id FROM sales WHERE warehouse_id = :w AND status = 'confirmed' LIMIT 1)", w=wh2)
    manager, clerk = _auth(env["users"]["manager"], t), _auth(env["users"]["clerk"], t)
    async with _client() as c:
        number = (await c.get("/sales/page", params={"kind": "invoices"}, headers=manager)).json()["items"][0]["invoice_number"]
        for h in (manager, clerk):
            for params in ({"kind": "invoices"}, {"kind": "quotations"}, {"kind": "invoices", "search": number},
                           {"kind": "invoices", "source": "website"}, {"kind": "invoices", "to_date": "2001-01-01"}):
                page = await c.get("/sales/page", params=params, headers=h)
                if page.status_code == 403:
                    continue
                listed = sorted(s["invoice_number"] for s in page.json()["items"])
                assert _values(await c.get("/sales/export", params=params, headers=h), "رقم الفاتورة") == listed, params
        states = _values(await c.get("/sales/export", params={"kind": "invoices"}, headers=manager), "الحالة")
        assert "ملغاة" in states
        # The reports' export still counts sales and returns only.
        assert "ملغى" not in _values(await c.get("/export/sales", headers=manager), "الحالة")

        for params in ({}, {"status": "draft"}, {"search": "كهرباء"}, {"status": "rejected"}):
            listed = sorted(e["description"] for e in (await c.get("/expenses", params=params, headers=manager)).json()["data"])
            assert _values(await c.get("/finance/expenses/export", params=params, headers=manager), "البيان") == listed, params
        for params in ({}, {"status": "draft"}, {"search": "po-2"}, {"search": "السويدي"}):
            listed = (await c.get("/purchases", params=params, headers=manager)).json()["items"]
            rows = _sheet(await c.get("/purchases/export", params=params, headers=manager))
            assert listed and sorted(row["رقم أمر الشراء"].value for row in rows) == sorted(p["po_number"] for p in listed), params


async def test_downloads_follow_the_users_branches_and_hide_costs():
    env = await _scenario()
    t, wh1, wh2 = env["tenant_id"], env["warehouse_id"], env["warehouse2_id"]
    supplier = uuid.uuid4()
    await _sql(env, "INSERT INTO suppliers (id, tenant_id, name) VALUES (:id, :t, 'السويدي')", id=supplier, t=t)
    for number, branch in (("PO-1", wh1), ("PO-2", wh2)):
        await _sql(env, "INSERT INTO purchase_orders (id, tenant_id, po_number, supplier_id, warehouse_id, status, created_by) "
                        "VALUES (:id, :t, :n, :s, :w, 'draft', :u)", id=uuid.uuid4(), t=t, n=number, s=supplier, w=branch, u=env["users"]["manager"])
    store = _auth(await _user(env, ["inventory", "purchases"], [wh1]), t)
    manager = _auth(env["users"]["manager"], t)
    async with _client() as c:
        assert (await c.get("/inventory/stock/export", params={"warehouse_id": str(wh2)}, headers=store)).status_code == 403
        assert (await c.get("/purchases/export", params={"warehouse_id": str(wh2)}, headers=store)).status_code == 403
        assert _values(await c.get("/purchases/export", headers=store), "رقم أمر الشراء") == ["PO-1"]
        assert _values(await c.get("/purchases/export", headers=manager), "رقم أمر الشراء") == ["PO-1", "PO-2"]
        for path, params in (("/inventory/products/export", {}), ("/inventory/stock/export", {"warehouse_id": str(wh1)})):
            assert "سعر التكلفة" not in _sheet(await c.get(path, params=params, headers=store))[0], path
            assert "سعر التكلفة" in _sheet(await c.get(path, params=params, headers=manager))[0], path
        for path in ("/contacts/customers/export", "/finance/expenses/export", "/sales/export"):
            assert (await c.get(path, headers=store)).status_code == 403, path


async def test_the_sales_file_says_a_document_s_state_as_the_page_does():
    """statusLabel in the sales module's lib.ts, on the money the document holds."""
    env = await _scenario()
    t = env["tenant_id"]
    ids = [r[0] for r in await _sql(env, "SELECT id FROM sales WHERE tenant_id = :t AND status = 'confirmed' ORDER BY created_at", t=t)]
    h = _auth(env["users"]["manager"], t)
    async with _client() as c:
        for word, status, net, returned, paid, credit, method in (
            ("مرتجعة بالكامل", "confirmed", 100, 100, 0, True, "credit"), ("مرتجعة جزئياً", "confirmed", 100, 40, 0, True, "credit"),
            ("متبقي", "confirmed", 100, 0, 30, True, "credit"), ("مدفوع", "confirmed", 100, 0, 100, True, "credit"),
            ("مدفوع", "confirmed", 100, 0, 100, False, "cash"), ("مكتملة", "confirmed", 100, 0, 0, False, "cod"), ("ملغاة", "cancelled", 100, 0, 100, False, "cash"),
        ):
            await _sql(env, "UPDATE sales SET status = CAST(:s AS sale_status_enum), net_total = :n, returns_total = :r, paid_amount = :p, is_credit = :c, "
                            "payment_method = :m, invoice_number = 'INV-X' WHERE id = :id AND tenant_id = :t", s=status, n=net, r=returned, p=paid, c=credit, m=method, id=ids[0], t=t)
            assert _values(await c.get("/sales/export", params={"search": "INV-X"}, headers=h), "الحالة") == [word], (word, status, method)


async def test_no_file_leaves_rows_out_in_silence(monkeypatch):
    env = await _scenario()
    t, wh = env["tenant_id"], env["warehouse_id"]
    await _parties(env)
    await _sql(env, "INSERT INTO products (id, tenant_id, name, unit, retail_price, wholesale_price, cost_price, is_active) "
                    "VALUES (:id, :t, 'كابل', 'قطعة', 10, 9, 5, true)", id=uuid.uuid4(), t=t)
    supplier = (await _sql(env, "SELECT id FROM suppliers WHERE tenant_id = :t LIMIT 1", t=t))[0][0]
    for n in range(3):
        await _sql(env, "INSERT INTO purchase_orders (id, tenant_id, po_number, supplier_id, warehouse_id, status, created_by) "
                        "VALUES (:id, :t, :n, :s, :w, 'draft', :u)", id=uuid.uuid4(), t=t, n=f"PO-{n}", s=supplier, w=wh, u=env["users"]["manager"])
        await _sql(env, "INSERT INTO expenses (id, tenant_id, amount, description, date, status, payment_method) "
                        "VALUES (:id, :t, 9, 'كهرباء', CURRENT_DATE - CAST(:n AS int), 'draft', 'cash')", id=uuid.uuid4(), t=t, n=n)
    h = _auth(env["users"]["manager"], t)
    period, state, party = "قلّل المدة", "ابحث أو صفّي بالحالة", "ابحث بالاسم أو رقم الهاتف"
    async with _client() as c:
        for path, params, first, narrow in (
            ("/sales/export", {}, "أحدث", period), ("/export/sales", {}, "أحدث", period), ("/finance/expenses/export", {}, "أحدث", period),
            ("/purchases/export", {}, "أحدث", state), ("/purchases/suppliers/export", {}, "أول", party), ("/contacts/customers/export", {}, "أول", party),
            ("/inventory/products/export", {}, "أول", "ابحث أو صفّي بالتصنيف"), ("/inventory/stock/export", {"warehouse_id": str(wh)}, "أول", state),
            ("/export/stock", {}, "أول", "اختار فرع واحد"),
        ):
            monkeypatch.setattr(sheets, "EXPORT_LIMIT", 50_000)
            rows = len(_sheet(await c.get(path, params=params, headers=h)))
            assert rows > 1, path
            monkeypatch.setattr(sheets, "EXPORT_LIMIT", rows)  # they all fit, to the last
            assert len(_sheet(await c.get(path, params=params, headers=h))) == rows, path
            monkeypatch.setattr(sheets, "EXPORT_LIMIT", rows - 1)
            asks = await c.get(path, params=params, headers=h)
            said = asks.json()
            assert (asks.status_code, said["code"], said["rows"]) == (409, "file_too_long", rows - 1), path
            assert said["detail"] == f"{first} {rows - 1} سطر من {rows}. {narrow} عشان تاخد الباقي.", path
            assert said["detail_en"].startswith(f"The {'newest' if first == 'أحدث' else 'first'} {rows - 1} of {rows} lines. "), path
            ws = openpyxl.load_workbook(io.BytesIO((await c.get(path, params={**params, "cut": "true"}, headers=h)).content)).active
            above = ws["A1"].value
            assert above.startswith(f"{first} {rows - 1} سطر من {rows}") and above.endswith(f". {narrow} عشان تاخد الباقي."), path
            assert ("، من " in above and " لحد " in above) == (first == "أحدث"), path  # the days it covers, where its rows have one
            assert ws.max_row == rows + 1 and ws["A2"].font.bold and ws.freeze_panes == "A3", path


async def test_a_file_is_written_beside_the_other_requests(monkeypatch):
    """A big one takes seconds, and the server's other users don't wait for them."""
    save, threads = sheets.Book.save, []
    monkeypatch.setattr(sheets.Book, "save", lambda *a: (threads.append(threading.current_thread()), save(*a))[1])
    book = await sheets.to_excel([{"name": "كراسة"}])
    assert len(threads) == 1 and threads[0] is not threading.main_thread()
    assert openpyxl.load_workbook(io.BytesIO(book)).active["A2"].value == "كراسة"
