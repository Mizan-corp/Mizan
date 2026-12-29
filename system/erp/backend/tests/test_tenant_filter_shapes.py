"""The workspace's filter (platform/tenancy/context.py) and the database's own (row-level security), each by itself, on every
shape a query can have: two workspaces, one after the other, so what the first one's query leaves in SQLAlchemy's cache shows."""
import os
import uuid

import pytest
from sqlalchemy import except_, exists, intersect, select, text, true, union, union_all

import main  # noqa: F401  (loads every model)
from app.activities.general.modules.contacts.models.party import Customer, Supplier
from app.db.base import AsyncSessionLocal
from app.platform.tenancy import context
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from app.platform.tenancy.models import Tenant

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")


def _both(how):
    return how(select(Customer.tenant_id), select(Supplier.tenant_id))


SHAPES = {
    "select": lambda: select(Customer.tenant_id),
    "union_all": lambda: _both(union_all),
    "union": lambda: _both(union),
    "intersect": lambda: _both(intersect),
    "except": lambda: except_(select(Customer.tenant_id), select(Supplier.tenant_id).where(Supplier.name == "nobody")),
    "a union of unions": lambda: union(_both(union_all), select(Customer.tenant_id)),
    "CTE": lambda: select(select(Customer.tenant_id).cte().c.tenant_id),
    "CTE of a union": lambda: select(_both(union_all).cte().c.tenant_id),
    "subquery": lambda: select(select(Customer.tenant_id).subquery().c.tenant_id),
    "subquery of a union": lambda: select(_both(union_all).subquery().c.tenant_id),
    "exists": lambda: select(Customer.tenant_id).where(exists().where(Supplier.name == Customer.name)),
    "in a union": lambda: select(Customer.tenant_id).where(Customer.tenant_id.in_(_both(union_all))),
    "join of a subquery": lambda: select(Customer.tenant_id).join(select(Supplier.id).subquery(), true()),
}


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine

    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


@pytest.fixture
async def workspaces():
    ids = [uuid.uuid4(), uuid.uuid4()]
    async with AsyncSessionLocal() as s:
        for tid in ids:
            s.add(Tenant(id=tid, name=f"Shapes {tid.hex[:6]}", slug=f"shapes-{tid.hex[:8]}", status="active"))
            await s.flush()
            s.add_all([Customer(tenant_id=tid, name=ids[0].hex), Supplier(tenant_id=tid, name=ids[0].hex)])
        await s.commit()
    return ids


async def _seen(tid, statement, *, by_the_app: bool) -> set:
    """The workspaces whose rows come back. `by_the_app`: as the app asks, else past its filter, on the connection, and
    compiled anew: a query the app's filter was put on isn't used again."""
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, tid)
        if by_the_app:
            rows = await s.execute(statement)
        else:
            rows = await (await s.connection()).execute(statement, execution_options={"compiled_cache": None})
        return set(rows.scalars())


@pytest.mark.parametrize("rls", (True, False), ids=("with the database's rows policy", "without it"))
@pytest.mark.parametrize("shape", SHAPES)
async def test_each_workspace_gets_its_own_rows(workspaces, monkeypatch, shape, rls):
    if not rls:
        monkeypatch.setattr(context, "restrict_to_app_role", lambda connection: None)  # the login role reads every row
    first, second = workspaces
    for tid in (first, second, first):
        assert await _seen(tid, SHAPES[shape](), by_the_app=True) == {tid}


@pytest.mark.parametrize("shape", SHAPES)
async def test_the_database_alone_keeps_them_apart(workspaces, monkeypatch, shape):
    """No filter of the app's: past the session, whose event adds it."""
    first, second = workspaces
    for tid in (first, second, first):
        assert await _seen(tid, SHAPES[shape](), by_the_app=False) == {tid}
    monkeypatch.setattr(context, "restrict_to_app_role", lambda connection: None)
    assert await _seen(first, SHAPES[shape](), by_the_app=False) >= {first, second}, "it wasn't the database that kept them apart"


async def test_the_database_alone_refuses_a_row_for_another_workspace(workspaces):
    first, second = workspaces
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, first)
        with pytest.raises(Exception, match="row-level security"):
            await s.execute(text("INSERT INTO customers (id, tenant_id, name, is_cash) VALUES (gen_random_uuid(), :t, 'x', false)"), {"t": second})
