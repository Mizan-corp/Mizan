"""What goods cost reaches only who may see costs (inventory/costs.py). A cashier has no screen that shows it, yet every line of an
invoice was sent to him with its cost. One test reads what each route says it answers with, the other
calls every route he can open, in a shop whose goods cost a number nothing else is, and looks for that number."""
import io
import json
import re
import typing
import uuid
import zipfile
from decimal import Decimal as D

from pydantic import BaseModel

from app.activities.general.modules.inventory.costs import COST_PERMISSIONS, Cost
from tests.route_sweep import Builder, classify, operations, permissions_of
from tests.test_ready_sales_pos import _body, _client, _env, _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_route_security_sweep import NOT_RECORDS, SKIP, _all_modules_on, _call, _key, _user, _with_every_feature, app

COSTLY = re.compile(r"cost|profit|margin|cogs", re.I)
# What he may open only with one of these is for who sees costs: approving a count prices what it found.
WITH_COSTS = {*COST_PERMISSIONS, "inventory:approve_count", "reports:finance"}


def _models(kind, seen):
    if isinstance(kind, type) and issubclass(kind, BaseModel) and kind not in seen:
        seen.add(kind)
        for f in kind.model_fields.values():
            _models(f.annotation, seen)
    for a in typing.get_args(kind):
        _models(a, seen)
    return seen


def test_a_cost_in_an_answer_is_a_cost_field():
    open_ones = []
    for method, route in operations(app):
        if classify(route) == "none" or route.response_model is None or any(set(asked) <= WITH_COSTS for asked in permissions_of(route)):
            continue
        open_ones += [f"{method} {route.path}: {m.__name__}.{name}" for m in _models(route.response_model, set()) for name, f in m.model_fields.items()
                      if COSTLY.search(name) and Cost.__metadata__[0] not in f.metadata]
    assert not open_ones, "give these the type Cost (inventory/costs.py):\n" + "\n".join(sorted(open_ones))


# 61.37 a piece, sold at 100: what one to four of them cost, and the profit on them.
TELLS = re.compile(r"(?<![\d.])(61\.37|122\.74|184\.11|245\.48|38\.63|77\.26|115\.89|154\.52)0*(?!\d)")


def _told(answer, at="") -> dict[str, str]:
    """Where an answer holds a cost: {its place: the value}."""
    if isinstance(answer, dict):
        named = {f"{at}.{k}": str(v) for k, v in answer.items() if COSTLY.search(k) and not isinstance(v, dict | list | bool | None)}
        return named | {p: x for k, v in answer.items() for p, x in _told(v, f"{at}.{k}").items()}
    if isinstance(answer, list):
        return {p: x for v in answer for p, x in _told(v, at + "[]").items()}
    return {at: str(answer)} if TELLS.search(str(answer)) else {}


def _read(r) -> dict[str, str]:
    kind = r.headers.get("content-type", "")
    if "json" in kind:
        return _told(r.json())
    if r.content[:2] == b"PK":  # a workbook
        with zipfile.ZipFile(io.BytesIO(r.content)) as z:
            return {name: found[0] for name in z.namelist() if (found := TELLS.search(z.read(name).decode("utf-8", "ignore")))}
    return _told(r.text)


async def _person(env, role: str, permissions: list[str] | None = None) -> dict:
    """Someone who works in the first two branches: a standard role, or one of `permissions`."""
    h = await _user(env["tid"], role, permissions)
    async with _client() as c:
        me = (await c.get("/auth/me", headers=h)).json()["id"]
    for wh in ("wh", "wh2"):
        await _sql(env, "INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :w)", u=me, w=env[wh])
    return h


async def _shop() -> tuple[dict, dict]:
    """A pharmacy, as it has the most, with every module on, whose one product cost 61.37: in its record, its stock and its batches."""
    env = await _env()
    await _all_modules_on(env["tid"])
    await _with_every_feature(env["tid"])
    await _sql(env, "UPDATE tenants SET sector = 'pharmacy' WHERE id = :t", t=env["tid"])
    await _sql(env, "UPDATE products SET cost_price = 61.37, avg_cost = 61.37, barcode = '6220000000017' WHERE id = :p", p=env["product"])
    await _sql(env, "UPDATE stock_movements SET unit_cost = 61.37 WHERE tenant_id = :t", t=env["tid"])
    for wh in ("wh", "wh2"):
        await _sql(env, "INSERT INTO batches_lots (id, tenant_id, product_id, warehouse_id, batch_number, expiry_date, qty, unit_cost, status) "
                        "VALUES (gen_random_uuid(), :t, :p, :w, 'B-1', current_date + 300, 50, 61.37, 'active')", t=env["tid"], p=env["product"], w=env[wh])
    return env, await _user(env["tid"], "admin")


async def _a_day_at_the_till(c, env, boss, till) -> dict[str, dict]:
    """What the cashier is answered as he works, by what he did; and the rest of the shop's papers, made by the owner."""
    said: dict[str, dict] = {}

    async def do(who, method, url, body=None) -> dict:
        r = await c.request(method, url, json=body, headers=who)
        assert r.status_code < 300, (method, url, r.text)
        if who is till:
            said[f"{method} {url}"] = r.json()
        return r.json()

    product, lines = str(env["product"]), [{"product_id": str(env["product"]), "qty": "1"}]
    shift = await do(till, "POST", "/shifts/open", {"warehouse_id": str(env["wh"]), "initial_amount": "100"})
    await do(boss, "POST", "/shifts/open", {"warehouse_id": str(env["wh"]), "initial_amount": "1000"})  # what comes back is paid out of it
    bill = _body(env, qty=2, shift_id=shift["id"], customer_id=str(env["customer"]))
    sale = await do(till, "POST", "/sales", {**bill, "local_id": str(uuid.uuid4())})
    await do(till, "POST", "/sales/draft", bill)
    await do(till, "PUT", f"/sales/{(await do(till, 'POST', '/sales/draft', bill))['id']}/confirm")
    for _ in range(2):
        quote = await do(till, "POST", "/sales/quotations", bill)
    await do(till, "POST", f"/sales/{quote['id']}/confirm-quotation", {"shift_id": shift["id"]})
    await do(boss, "POST", f"/sales/{sale['id']}/partial-return", {"items": lines})
    supplier = await do(boss, "POST", "/suppliers", {"name": "مورد", "phone": "01012345678"})
    order = await do(boss, "POST", "/purchases", {"supplier_id": supplier["id"], "warehouse_id": str(env["wh"]), "items": [{"product_id": product, "qty": 2, "unit_cost": "61.37"}]})
    await do(boss, "POST", f"/purchases/{order['id']}/receive", {"items": [{"product_id": product, "qty_received": "2", "batch_number": "B-2", "expiry_date": "2029-01-01"}]})
    move = {"from_warehouse_id": str(env["wh"]), "to_warehouse_id": str(env["wh2"]), "items": lines}
    for url, body in (("/inventory/transfers", move), ("/operations/dispatch", move), ("/operations/stock-request", move), ("/inventory/stocktakes", {"warehouse_id": str(env["wh2"]), "scope": "all"})):
        await do(boss, "POST", url, body)
    return said


async def _ids(env) -> list[str]:
    """One record of each table the shop has any in."""
    tables = await _sql(env, "SELECT c.table_name FROM information_schema.columns c JOIN information_schema.columns i ON i.table_schema = 'public' AND i.table_name = c.table_name "
                             "AND i.column_name = 'id' AND i.data_type = 'uuid' JOIN pg_class k ON k.relname = c.table_name AND k.relkind = 'r' "
                             "WHERE c.table_schema = 'public' AND c.column_name = 'tenant_id'")
    found = await _sql(env, " UNION ".join(f'(SELECT id::text FROM "{t}" WHERE tenant_id = :t LIMIT 1)' for (t,) in tables), t=env["tid"])
    return [i for (i,) in found]


async def _everything_read(c, env, who, ids) -> tuple[int, dict[str, str]]:
    """Every address `who` can open, each with every record: how many answered, and where one told a cost."""
    builder, answered, told = Builder(app.openapi()), 0, {}
    printing = (await c.post("/auth/print-token", headers=who)).json()["token"]  # papers open in a window of their own, by this
    for method, route in operations(app):
        if method != "GET" or classify(route) not in ("signed_in", "print") or _key(method, route) in SKIP:
            continue
        named = [p for p in re.findall(r"{(\w+)(?::\w+)?}", route.path) if p not in NOT_RECORDS]
        for one in [*ids, "6220000000017"] if named else [None]:
            req = builder.build(method, route, {p: one for p in named} if one else None)
            req["params"] |= {k: str(env[v]) for k, v in (("warehouse_id", "wh"), ("product_id", "product")) if k in req["params"]}
            if classify(route) == "print":
                req["params"]["token"] = printing
            r = await _call(c, method, req, who)
            assert r is not None, req["url"]
            if r.status_code == 403:
                break
            if r.status_code < 300:
                answered += 1
                told |= {f"{route.path} {place}": value for place, value in _read(r).items()}
    return answered, told


async def test_a_cashier_is_sent_no_cost_by_any_route():
    env, boss = await _shop()
    till = await _person(env, "cashier")
    async with _client() as c:
        said = await _a_day_at_the_till(c, env, boss, till)
        told = {f"{did} {place}": value for did, answer in said.items() for place, value in _told(answer).items()}
        answered, read = await _everything_read(c, env, till, await _ids(env))
        assert answered > 100, answered  # the walk went somewhere
        assert not told | read, "sent to a cashier who may not see costs:\n" + "\n".join(f"{k} = {v}" for k, v in (told | read).items())


async def test_who_may_see_costs_still_gets_them():
    env, boss = await _shop()
    async with _client() as c:
        buyer = await _person(env, "buyer", ["pos", "sales", "quotations", "shifts", "inventory"])
        sold = (await _a_day_at_the_till(c, env, boss, buyer))["POST /sales"]
        assert D(sold["items"][0]["unit_cost"]) == D("61.37")
        for url in ("/sales", f"/sales/{sold['id']}", "/products", f"/products/{env['product']}", "/pos/scan/6220000000017", "/modules/batches", "/pharmacy/batches"):
            r = await c.get(url, headers=buyer)
            assert r.status_code == 200 and TELLS.search(json.dumps(r.json())), (url, r.text[:300])
