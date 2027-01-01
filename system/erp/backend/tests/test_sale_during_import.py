"""A shop sells while an Excel file is being imported, or its import undone, with the books open (ADR-019).

Every ledger entry takes its number from one row of the workspace, held to the end of the transaction. The import took
it with its first row that has an opening balance, so a sale waited until the file was over, and after 15 seconds the
database refused it. Now the entries of an import and of its undo are made as they go and written last
(posting.holding, `import.saving`).

- A sale made after the last row, before anything is saved, goes through and is in the books.
- So does one on a new shop's first day, when it has no accounts yet: the first entry copies them, and would hold them too.
- What the shop has already is saved last: it can be sold while the new products are written, wherever the file has it.
- A row refused by itself («استورد السطور السليمة بس») leaves nothing in the books.
- The first sale after a long file doesn't wait either, for a low-stock check planned when the shop had nothing.
"""
import asyncio
import contextvars
from decimal import Decimal

import pytest
from fastapi import HTTPException
from sqlalchemy import text

from app.activities.general.modules.accounting.services.posting import Held
from app.activities.general.modules.inventory.services.importing import ProductImporter
from app.activities.general.modules.inventory.services import stock
from app.db.base import AsyncSessionLocal, engine as pool
from app.platform.audit import service as audit
from app.platform.imports import engine
from app.platform.tenancy.context import bind_tenant
from tests.test_import_once import KINDS, _run, _there
from tests.test_import_undo import account, cleanup_db_connections, run, xlsx  # noqa: F401
from tests.test_ready_finance import _client, _one, _sale, _sql, _ws, pytestmark  # noqa: F401

D = Decimal


async def _open_shop() -> dict:
    env = await _ws(accounting=True)
    async with _client() as c:
        r = await c.post("/accounting/opening", json={}, headers=env["h"]["accountant"])
        assert r.status_code in (200, 201), r.text
    return env


def _sells_at(monkeypatch, env, owner, name: str, when=lambda *a: True) -> list:
    """A cashier sells just before `owner.name` runs: a request of its own, which knows nothing of the import's."""
    real, sales = getattr(owner, name), []

    async def first_a_sale(*args, **kw):
        if when(*args):
            sales.append(await asyncio.create_task(_sale(env), context=contextvars.Context()))
        return await real(*args, **kw)

    monkeypatch.setattr(owner, name, first_a_sale)
    return sales


async def _books(env) -> tuple:
    """The entries' numbers in order, and what the lines don't balance by."""
    numbers = [r.number for r in await _sql(env, "SELECT number FROM acc_entries ORDER BY number")]
    return numbers, await _one(env, "SELECT COALESCE(SUM(debit - credit), 0) FROM acc_lines")


async def _numbers_of(env, source: str) -> list:
    return [r.number for r in await _sql(env, "SELECT number FROM acc_entries WHERE source_type = :s ORDER BY number", s=source)]


@pytest.mark.parametrize("kind", KINDS)
async def test_a_sale_goes_through_while_a_file_is_imported_and_while_it_is_undone(kind, monkeypatch):
    env, k = await _open_shop(), KINDS[kind]
    was = await account(env, k.role)
    async with _client() as c:
        with monkeypatch.context() as m:
            sold = _sells_at(m, env, engine, "_remember")  # every row is written, nothing is saved
            out = (await _run(c, env, kind)).json()
        assert out["committed"] and len(sold) == 1, out
        assert await _there(env, kind) == (2, k.worth, 1)
        numbers, off = await _books(env)
        assert numbers == [f"JE-{n:06}" for n in range(1, len(numbers) + 1)] and off == 0
        sale, = await _numbers_of(env, "sale")
        assert sale == numbers[-3]  # the import's two took theirs after it

        with monkeypatch.context() as m:
            sold = _sells_at(m, env, audit, "log", lambda db, area, did, *_: (area, did) == ("import", "undo"))
            r = await c.post(f"/{kind}/import/history/{out['batch_id']}/undo", headers=env["h"][k.who])
        assert r.status_code == 200 and len(sold) == 1, r.text
    assert await _there(env, kind) == (0, 0, 0)
    numbers, off = await _books(env)
    assert numbers == [f"JE-{n:06}" for n in range(1, len(numbers) + 1)] and off == 0
    assert (await _numbers_of(env, "sale"))[1] == numbers[-3]
    # What the two sales took from the shelf is all that is left of the day.
    cost = await _one(env, "SELECT COALESCE(SUM(i.qty * i.unit_cost), 0) FROM sale_items i")
    assert await account(env, k.role) == was - (D(cost) if k.role == "inventory" else 0)


async def test_a_sale_goes_through_on_the_day_the_books_are_turned_on(monkeypatch):
    env, k = await _ws(accounting=True), KINDS["customers"]
    assert await _one(env, "SELECT count(*) FROM acc_accounts") == 0
    sold = _sells_at(monkeypatch, env, engine, "_remember")
    async with _client() as c:
        out = (await _run(c, env, "customers")).json()
    assert out["committed"] and len(sold) == 1, out
    assert await _there(env, "customers") == (2, k.worth, 1)
    numbers, off = await _books(env)
    assert len(numbers) == len(set(numbers)) > 2 and off == 0 and await account(env, k.role) == k.worth


async def test_a_product_the_shop_has_is_sold_while_the_new_ones_are_written(monkeypatch):
    """One it never counted, whose first stock is in the file, before the others."""
    env = await _open_shop()
    pid, name = env["product_id"], await _one(env, "SELECT name FROM products WHERE id = :p", p=env["product_id"])
    for table in ("stock_movements", "stock_balances", "warehouse_product_status"):
        await _sql(env, f"DELETE FROM {table} WHERE tenant_id = :t AND product_id = :p", t=env["tenant_id"], p=pid)
    await _sql(env, "UPDATE products SET stock_status = 'untracked' WHERE tenant_id = :t AND id = :p", t=env["tenant_id"], p=pid)
    sold = _sells_at(monkeypatch, env, ProductImporter, "apply", lambda importer, db, ctx, row: row.values["name"] == "شاي")
    sheet = xlsx(["الاسم", "الباركود", "التكلفة", "الرصيد الافتتاحي"], [[name, None, "60", "50"], ["شاي", "N1", "30", "10"]])
    async with _client() as c:
        out = await run(c, "/products/import", sheet, env["h"]["admin"])
    assert (out["counts"]["created"], out["counts"]["updated"], len(sold)) == (1, 1, 1)
    assert (await _books(env))[1] == 0
    assert await _one(env, "SELECT qty FROM stock_balances WHERE product_id = :p", p=pid) == 50  # as the file has it


async def test_a_row_refused_by_itself_leaves_nothing_in_the_books(monkeypatch):
    env = await _open_shop()
    was, before = await account(env, "inventory"), len((await _books(env))[0])
    real = ProductImporter.apply

    async def apply(self, db, ctx, row):
        await real(self, db, ctx, row)
        if row.line == 3:
            raise HTTPException(409, "السطر ده مرفوض")

    monkeypatch.setattr(ProductImporter, "apply", apply)
    sheet = xlsx(["الاسم", "الباركود", "التكلفة", "الرصيد الافتتاحي"], [["شاي", "N1", "30", "10"], ["قهوة", "N2", "40", "5"], ["سكر", "N3", "20", "3"]])
    async with _client() as c:
        out = await run(c, "/products/import", sheet, env["h"]["admin"], {"mode": "valid"})
        assert (out["counts"]["created"], out["counts"]["errors"]) == (2, 1)
        numbers, off = await _books(env)
        assert len(numbers) == before + 2 and off == 0
        assert await account(env, "inventory") == was + 300 + 60
        assert await _one(env, "SELECT count(*) FROM acc_entries e WHERE source_type = 'stock_movement' "
                               "AND NOT EXISTS (SELECT 1 FROM stock_movements m WHERE m.id = e.source_id)") == 0
        # Whole or not at all: refused, it takes no numbers either.
        again = xlsx(["الاسم", "الباركود", "التكلفة", "الرصيد الافتتاحي"], [["رز", "N4", "30", "10"], ["زيت", "N5", "40", "5"]])
        r = await c.post("/products/import/run", files={"file": ("list.xlsx", again, "application/octet-stream")}, headers=env["h"]["admin"])
        assert r.json()["committed"] is False and "السطر 3" in r.json()["problems"][0]["message"]
    assert (await _books(env))[0] == numbers and await account(env, "inventory") == was + 360


async def test_the_low_stock_check_of_a_sale_adds_up_only_what_it_sold():
    """5,000 products that the database hasn't counted yet: all the shop's stock took 9 seconds with the plan it makes."""
    env = await _ws()
    async with AsyncSessionLocal() as db:
        await bind_tenant(db, env["tenant_id"])
        of = {"t": env["tenant_id"], "w": env["warehouse_id"]}
        await db.execute(text("INSERT INTO products (id, tenant_id, name, is_active, cost_price, wholesale_price, retail_price, unit, stock_status, reorder_point) "
                              "SELECT gen_random_uuid(), :t, 'صنف ' || i, true, 1, 1, 1, 'قطعة', 'tracked', 9 FROM generate_series(1, 5000) i"), of)
        for into, more, value in (("warehouse_product_status", "status", "'tracked'"), ("stock_balances", "qty", "5")):
            await db.execute(text(f"INSERT INTO {into} (tenant_id, product_id, warehouse_id, {more}) SELECT :t, id, :w, {value} FROM products WHERE tenant_id = :t AND name LIKE 'صنف %' "
                                  "ON CONFLICT DO NOTHING"), of)
        sold = (await db.execute(text("SELECT id FROM products WHERE tenant_id = :t AND name = 'صنف 7'"), of)).scalar_one()
        await db.execute(text("SET LOCAL statement_timeout = '2s'"))
        for found in (await stock.low_stock_products(db, among=[sold]), await stock.branch_low_stock(db, env["warehouse_id"], [sold])):
            assert [(p.id, p.qty, p.reorder_point) for p in found] == [(sold, 5, 9)]
        assert await stock.low_stock_products(db, among=[env["product_id"]]) == []


async def test_the_database_counts_again_after_a_long_file(monkeypatch):
    env = await _open_shop()
    monkeypatch.setattr(engine, "MANY", 2)
    async with _client() as c:
        assert (await _run(c, env, "products")).json()["committed"]
    async with pool.connect() as db:
        for table in ProductImporter.fills:
            known, there = (await db.execute(text(f"SELECT (SELECT reltuples FROM pg_class WHERE oid = '{table}'::regclass), (SELECT count(*) FROM {table})"))).one()
            assert known == there, table


def test_what_is_refused_apart_is_forgotten():
    held = Held({"sale": 1}, {"cash": 2}, {"2026-12"})
    with pytest.raises(ValueError), held.apart():
        held.entries["import"], held.known["wallet"] = 3, 4
        held.fit |= {"2027-01"}
        raise ValueError
    assert held == Held({"sale": 1}, {"cash": 2}, {"2026-12"})
    with held.apart():
        held.entries["import"] = 3
    assert list(held.entries) == ["sale", "import"]
