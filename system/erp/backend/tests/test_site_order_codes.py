"""Website orders, exact and tenant-safe (E1-01; ERP-GAPS G2, SYSTEM-REVIEW R8), against the database.

- Codes: each workspace numbers its own orders in sequence through platform/archive/numbering.py, in
  the activity's format (`site.order_code` in activity.json, default `ORD-{YYMM}-{seq4}`, the month
  in the workspace's clock); a new month starts again at 0001; a series continues after the highest
  code already given; `(tenant_id, order_number)` is unique.
- Money is numeric(14,2) and quantities numeric(12,3); `payment_status` is one of four values; every
  order has a 128-bit `access_token` (32 hex characters), also when inserted by raw SQL.
- Lines carry their order's workspace, and RLS keeps them there.
- v156 on the shape production has (float money, lines without a workspace, random codes that may
  repeat): values do not drift, repeated codes get a suffix, lines get their order's workspace, every
  order gets a token; run again, it changes nothing; on tables made from the models it runs clean.
"""
import os
import re
import uuid
from datetime import datetime
from decimal import Decimal as D

import pytest
from sqlalchemy import MetaData, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.activities.general.modules.storefront.models import StorefrontOrder, StorefrontOrderItem
from app.activities.general.modules.storefront import service as orders_service
from app.db.base import AsyncSessionLocal, engine
from app.db.migrations import MIGRATIONS, split_statements
from app.platform.archive import numbering
from app.platform.tenancy import clock
from app.platform.tenancy.context import bind_tenant, current_tenant_id, install_tenancy_events
from app.platform.tenancy.models import Tenant
from app.models.registry import load_all_models

load_all_models()

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

MIGRATION = "v156_site_orders_exact"
TOKEN = re.compile(r"^[0-9a-f]{32}$")


@pytest.fixture(autouse=True)
async def _dispose():
    install_tenancy_events()
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


@pytest.fixture
def december(monkeypatch):
    """The workspace's clock on 25 Dec 2026, 23:30 in Cairo."""
    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 12, 25, 23, 30, tzinfo=clock.TZ))


async def _workspace(sector: str = "retail") -> uuid.UUID:
    tid = uuid.uuid4()
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        s.add(Tenant(id=tid, name=f"E1 {tid.hex[:6]}", slug=f"e1o-{tid.hex[:8]}", status="active",
                     sector=sector, active_modules=["inventory", "website"]))
        await s.commit()
    return tid


async def _place(tid, *, code: str | None = None, total="0", items=(), **over) -> StorefrontOrder:
    """One order as the checkout writes it (code from next_order_code unless given)."""
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, tid)
        order = StorefrontOrder(
            tenant_id=tid, order_number=code or await orders_service.next_order_code(s, tid),
            customer_name="منى", customer_phone="01001234567", delivery_type="delivery",
            subtotal=D(total), delivery_fee=D("0"), discount_amount=D("0"), total_amount=D(total),
            status="pending", payment_method="cod", payment_status=over.pop("payment_status", "unpaid"),
            items=[StorefrontOrderItem(product_name=n, unit_price=D(p), quantity=q, total_price=D(p) * q)
                   for n, p, q in items], **over)
        s.add(order)
        await s.commit()
        return order


# --- codes -------------------------------------------------------------------------------------


async def test_codes_follow_each_other_per_workspace_in_the_default_format(december):
    a, b = await _workspace(), await _workspace()
    first, second = await _place(a), await _place(a)
    other = await _place(b)
    assert (first.order_number, second.order_number) == ("ORD-2612-0001", "ORD-2612-0002")
    assert other.order_number == "ORD-2612-0001"


async def test_a_new_month_starts_again_at_one(monkeypatch):
    tid = await _workspace()
    monkeypatch.setattr(clock, "now", lambda: datetime(2026, 12, 31, 23, 50, tzinfo=clock.TZ))
    assert (await _place(tid)).order_number == "ORD-2612-0001"
    # 22:10 UTC on 31 Dec is already January in Cairo: the workspace's clock decides.
    monkeypatch.setattr(clock, "now", lambda: datetime(2027, 1, 1, 0, 10, tzinfo=clock.TZ))
    assert (await _place(tid)).order_number == "ORD-2701-0001"
    assert (await _place(tid)).order_number == "ORD-2701-0002"


async def test_a_series_continues_after_the_highest_code_already_given(december):
    tid = await _workspace()
    await _place(tid, code="ORD-2612-0041")
    await _place(tid, code="ORD-202612-9921")  # an older random code: another series
    assert (await _place(tid)).order_number == "ORD-2612-0042"


async def test_the_activity_chooses_the_format(december, monkeypatch):
    from app.framework import variants

    real = variants.setting
    monkeypatch.setattr(variants, "setting", lambda module, key, activity, default=None: (
        "WO-{YYMM}-{seq4}" if (module, key, activity) == ("site", "order_code", "retail") else
        real(module, key, activity, default)))
    tid = await _workspace("retail")
    assert (await _place(tid)).order_number == "WO-2612-0001"
    assert orders_service.order_code_format("pharmacy") == orders_service.DEFAULT_ORDER_CODE


def test_formats_are_checked():
    when = datetime(2026, 12, 25).date()
    assert numbering.code_series("ORD-{YYMM}-{seq4}", when) == ("ORD-2612-", 4)
    assert numbering.code_series("WR-{YYYY}{MM}-{seq5}", when) == ("WR-202612-", 5)
    assert numbering.code_series("INV{YY}{seq3}", when) == ("INV26", 3)
    for bad in ("", "ORD-{YYMM}", "ORD-{seq4}-{YYMM}", "ord-{seq4}", "ORD {seq4}", "ORD-%-{seq4}",
                "{seq4}", "ORD-{DD}-{seq4}", "ORD-{seq0}", "A-{seq4}{seq4}", "INV-{seq6}",
                "VERY-LONG-PREFIX-{YYYY}{MM}-{seq4}"):
        with pytest.raises(ValueError):
            numbering.code_series(bad, when)


def test_a_bad_activity_format_falls_back_to_the_default(monkeypatch):
    from app.framework import variants

    monkeypatch.setattr(variants, "setting", lambda *a, **k: "ORD-{seq4}-{YYMM}")
    assert orders_service.order_code_format("retail") == "ORD-{YYMM}-{seq4}"


async def test_every_shipped_activity_format_is_valid():
    from app.catalog import activities

    when = datetime(2026, 12, 25).date()
    for activity_id in activities():
        numbering.code_series(orders_service.order_code_format(activity_id), when)


async def test_a_code_is_unique_in_its_workspace_only(december):
    a, b = await _workspace(), await _workspace()
    await _place(a, code="ORD-2612-0007")
    await _place(b, code="ORD-2612-0007")
    with pytest.raises(IntegrityError):
        await _place(a, code="ORD-2612-0007")


# --- money, payment state, token ---------------------------------------------------------------


async def test_money_is_stored_exactly(december):
    tid = await _workspace()
    order = await _place(tid, total="1855.10", items=[("ماوس", "618.37", 3)])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, tid)
        row = (await s.execute(text(
            "SELECT o.total_amount, i.unit_price, i.quantity, i.total_price FROM storefront_orders o "
            "JOIN storefront_order_items i ON i.order_id = o.id WHERE o.id = :id"), {"id": order.id})).one()
    assert row == (D("1855.10"), D("618.37"), D("3.000"), D("1855.11"))
    assert all(isinstance(v, D) for v in row)


async def test_payment_status_is_one_of_four(december):
    tid = await _workspace()
    for state in ("unpaid", "awaiting_payment", "paid", "refunded"):
        await _place(tid, payment_status=state)
    with pytest.raises(IntegrityError):
        await _place(tid, payment_status="pending")


async def test_every_order_has_its_own_128_bit_token(december):
    tid = await _workspace()
    a, b = await _place(tid), await _place(tid)
    assert TOKEN.fullmatch(a.access_token) and TOKEN.fullmatch(b.access_token)
    assert a.access_token != b.access_token
    async with AsyncSessionLocal() as s:  # a raw insert (no token given) gets one from the database
        await bind_tenant(s, tid)
        token = (await s.execute(text(
            "INSERT INTO storefront_orders (id, tenant_id, order_number, customer_name, customer_phone, "
            "delivery_type, subtotal, delivery_fee, discount_amount, total_amount, status, payment_method) "
            "VALUES (:id, :t, 'ORD-2612-0999', 'x', '0100', 'delivery', 0, 0, 0, 0, 'pending', 'cod') "
            "RETURNING access_token, payment_status"), {"id": uuid.uuid4(), "t": tid})).one()
        await s.commit()
    assert TOKEN.fullmatch(token.access_token) and token.payment_status == "unpaid"


# --- lines and RLS -----------------------------------------------------------------------------


async def test_lines_carry_their_orders_workspace_and_stay_in_it(december):
    a, b = await _workspace(), await _workspace()
    order = await _place(a, total="20", items=[("كابل", "10", 2)])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, a)
        assert (await s.execute(text("SELECT tenant_id FROM storefront_order_items WHERE order_id = :o"),
                                {"o": order.id})).scalar_one() == a
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, b)
        assert (await s.execute(text("SELECT count(*) FROM storefront_order_items WHERE order_id = :o"),
                                {"o": order.id})).scalar_one() == 0
        assert (await s.execute(text("SELECT count(*) FROM storefront_orders WHERE id = :o"),
                                {"o": order.id})).scalar_one() == 0
        with pytest.raises(DBAPIError):  # RLS WITH CHECK: a line for another workspace
            await s.execute(text(
                "INSERT INTO storefront_order_items (id, tenant_id, order_id, product_name, unit_price, quantity, "
                "total_price) VALUES (:id, :t, :o, 'x', 1, 1, 1)"), {"id": uuid.uuid4(), "t": a, "o": order.id})


# --- the migration -----------------------------------------------------------------------------

OLD_SHAPE = """
CREATE TABLE {s}.storefront_orders (
    id uuid PRIMARY KEY, tenant_id uuid NOT NULL, order_number varchar(32) NOT NULL,
    customer_name varchar(128) NOT NULL, customer_phone varchar(32) NOT NULL,
    subtotal double precision NOT NULL, delivery_fee double precision NOT NULL,
    discount_amount double precision NOT NULL, total_amount double precision NOT NULL,
    status varchar(32) NOT NULL, payment_method varchar(32) NOT NULL, payment_status varchar(32) NOT NULL,
    created_at timestamptz DEFAULT now());
CREATE TABLE {s}.storefront_order_items (
    id uuid PRIMARY KEY, order_id uuid NOT NULL REFERENCES {s}.storefront_orders(id) ON DELETE CASCADE,
    product_id uuid, product_name varchar(255) NOT NULL, unit_price double precision NOT NULL,
    unit_cost double precision, quantity double precision NOT NULL, total_price double precision NOT NULL);
CREATE TABLE {s}.storefront_configs (
    id uuid PRIMARY KEY, tenant_id uuid NOT NULL, delivery_fee double precision NOT NULL,
    free_delivery_above double precision, min_order_amount double precision NOT NULL);
CREATE TABLE {s}.storefront_coupons (
    id uuid PRIMARY KEY, tenant_id uuid NOT NULL, code varchar(32) NOT NULL,
    discount_percent double precision, discount_amount double precision, min_order_amount double precision NOT NULL);
CREATE TABLE {s}.site_carts (
    id uuid PRIMARY KEY, tenant_id uuid NOT NULL, token_hash varchar(64) NOT NULL, status varchar(16) NOT NULL,
    order_number varchar(32), updated_at timestamptz)
"""

STOREFRONT_TABLES = ("storefront_orders", "storefront_order_items", "storefront_configs", "storefront_coupons")


async def _migrate(conn, schema: str) -> None:
    await conn.execute(text(f"SET LOCAL search_path TO {schema}, public"))
    for stmt in split_statements(dict(MIGRATIONS)[MIGRATION]):
        if stmt.strip():
            await conn.exec_driver_sql(stmt)


async def test_the_migration_moves_production_data_without_drift():
    a, b = await _workspace(), await _workspace()
    schema = f"e1_orders_{uuid.uuid4().hex[:8]}"
    o1, o2, o3, o4 = (uuid.uuid4() for _ in range(4))
    try:
        async with engine.begin() as conn:
            await conn.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await conn.execute(text(f"CREATE SCHEMA {schema}"))
            for stmt in split_statements(OLD_SHAPE.format(s=schema)):
                await conn.exec_driver_sql(stmt)
            rows = [  # id, workspace, code, subtotal, fee, total, payment state, created
                (o1, a, "ORD-202612-4919", 0.1 + 0.2, 0.0, 0.1 + 0.2, "unpaid", datetime(2026, 12, 1, tzinfo=clock.TZ)),
                (o2, a, "ORD-202612-4919", 59.97, 30.0, 59.97 + 30.0, "paid", datetime(2026, 12, 2, tzinfo=clock.TZ)),
                (o3, a, "ORD-202612-4919", 12345678.91, 0.0, 12345678.91, "pending", datetime(2026, 12, 3, tzinfo=clock.TZ)),
                (o4, b, "ORD-202612-4919", 1855.0, 0.0, 1855.0, "unpaid", datetime(2026, 12, 1, tzinfo=clock.TZ)),
            ]
            for oid, tid, code, sub, fee, total, paid, at in rows:
                await conn.execute(text(
                    f"INSERT INTO {schema}.storefront_orders (id, tenant_id, order_number, customer_name, "
                    "customer_phone, subtotal, delivery_fee, discount_amount, total_amount, status, payment_method, "
                    "payment_status, created_at) VALUES (:id, :t, :n, 'x', '0100', :sub, :fee, 0, :tot, 'pending', "
                    "'cod', :paid, :at)"),
                    {"id": oid, "t": tid, "n": code, "sub": sub, "fee": fee, "tot": total, "paid": paid, "at": at})
            await conn.execute(text(
                f"INSERT INTO {schema}.storefront_order_items (id, order_id, product_name, unit_price, unit_cost, "
                "quantity, total_price) VALUES (:id, :o, 'x', :p, :c, 3, :t)"),
                {"id": uuid.uuid4(), "o": o2, "p": 19.99, "c": 33.333333333, "t": 19.99 * 3})
            await conn.execute(text(
                f"INSERT INTO {schema}.storefront_configs VALUES (:id, :t, 30.000000000000004, 500, 49.99)"),
                {"id": uuid.uuid4(), "t": a})
            # The checkout converts the cart and inserts the order in one transaction: the cart's
            # updated_at is its order's created_at. The third cart matches no order.
            carts = [(a, rows[0][7]), (a, rows[1][7]), (a, datetime(2026, 12, 9, tzinfo=clock.TZ)), (b, rows[3][7])]
            cart_ids = [uuid.uuid4() for _ in carts]
            for cid, (tid, at) in zip(cart_ids, carts, strict=True):
                await conn.execute(text(
                    f"INSERT INTO {schema}.site_carts VALUES (:id, :t, :h, 'converted', 'ORD-202612-4919', :at)"),
                    {"id": cid, "t": tid, "h": uuid.uuid4().hex, "at": at})

            await _migrate(conn, schema)
            got = {r.id: r for r in (await conn.execute(text(
                f"SELECT id, order_number, subtotal, delivery_fee, total_amount, payment_status, access_token "
                f"FROM {schema}.storefront_orders"))).all()}
            line = (await conn.execute(text(
                f"SELECT tenant_id, unit_price, unit_cost, quantity, total_price FROM {schema}.storefront_order_items"
            ))).one()
            config = (await conn.execute(text(
                f"SELECT delivery_fee, free_delivery_above, min_order_amount FROM {schema}.storefront_configs"))).one()

            assert [got[o].subtotal for o in (o1, o2, o3, o4)] == [D("0.30"), D("59.97"), D("12345678.91"), D("1855.00")]
            assert [got[o].total_amount for o in (o1, o2, o3, o4)] == [D("0.30"), D("89.97"), D("12345678.91"), D("1855.00")]
            assert got[o2].delivery_fee == D("30.00")
            assert line == (a, D("19.99"), D("33.33"), D("3.000"), D("59.97"))
            assert config == (D("30.00"), D("500.00"), D("49.99"))
            # The first order keeps its code; later repeats in the same workspace get a suffix.
            assert [got[o].order_number for o in (o1, o2, o3, o4)] == [
                "ORD-202612-4919", "ORD-202612-4919-2", "ORD-202612-4919-3", "ORD-202612-4919"]
            # A cart follows the order it became, so an old confirmation link never opens another
            # visitor's order; a cart no order matches forgets the code.
            held = dict((await conn.execute(text(
                f"SELECT id, order_number FROM {schema}.site_carts"))).all())
            assert [held[c] for c in cart_ids] == ["ORD-202612-4919", "ORD-202612-4919-2", None, "ORD-202612-4919"]
            assert [got[o].payment_status for o in (o1, o2, o3, o4)] == ["unpaid", "paid", "unpaid", "unpaid"]
            tokens = [got[o].access_token for o in (o1, o2, o3, o4)]
            assert all(TOKEN.fullmatch(t) for t in tokens) and len(set(tokens)) == 4

            policies = set((await conn.execute(text(
                "SELECT tablename FROM pg_policies WHERE schemaname = :s AND policyname = 'tenant_isolation'"),
                {"s": schema})).scalars().all())
            assert {"storefront_orders", "storefront_order_items"} <= policies

            await _migrate(conn, schema)  # again: nothing changes
            again = {r.id: (r.order_number, r.access_token) for r in (await conn.execute(text(
                f"SELECT id, order_number, access_token FROM {schema}.storefront_orders"))).all()}
            assert again == {o: (got[o].order_number, got[o].access_token) for o in got}
            assert dict((await conn.execute(text(f"SELECT id, order_number FROM {schema}.site_carts"))).all()) == held
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))


async def test_the_migration_runs_clean_on_tables_made_from_the_models():
    """CI and local stacks create the tables from the models first (create_all), then migrate."""
    from app.db.base import Base
    from app.models.registry import load_all_models

    load_all_models()
    schema = f"e1_models_{uuid.uuid4().hex[:8]}"
    scratch = MetaData()
    tables = []
    for name in STOREFRONT_TABLES:
        t = Base.metadata.tables[name].to_metadata(scratch)
        for fk in list(t.foreign_key_constraints):
            t.constraints.discard(fk)
        for col in t.columns:
            col.foreign_keys.clear()
        t.foreign_keys.clear()
        tables.append(t)
    try:
        async with engine.begin() as conn:
            await conn.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await conn.execute(text(f"CREATE SCHEMA {schema}"))
            await conn.execute(text(f"SET LOCAL search_path TO {schema}, public"))
            await conn.run_sync(lambda c: scratch.create_all(c, tables=tables, checkfirst=False))
            await _migrate(conn, schema)
            kinds = dict((await conn.execute(text(
                "SELECT column_name, data_type FROM information_schema.columns "
                "WHERE table_schema = :s AND table_name = 'storefront_orders'"), {"s": schema})).all())
            assert kinds["total_amount"] == "numeric" and kinds["access_token"] == "character varying"
    finally:
        async with engine.begin() as conn:
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
