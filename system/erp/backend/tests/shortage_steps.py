"""What whoever prepares the payroll does about a shift's shortage, for the tests of what follows it."""
from decimal import Decimal as D

from app.platform.tenancy import clock
from tests.test_ready_finance import _client, _sql


async def call(env, method: str, path: str, who: str = "admin", status: int = 200, **kw):
    async with _client() as c:
        r = await c.request(method, path, headers=env["h"][who], **kw)
    assert r.status_code == status, r.text
    return r.json() if r.content else None


async def hired(env, who: str = "admin", name: str = "رانيا سمير", salary: int = 3000) -> str:
    """An employee whose account is this one, paid the whole salary, in a shop with the employees' module."""
    await _sql(env, "UPDATE tenants SET active_modules = active_modules - 'hr' || CAST(:hr AS jsonb) WHERE id = :t", hr='["hr"]', t=env["tenant_id"])
    await call(env, "PUT", "/hr/settings", json={"settings": {"records_attendance": False}})
    await call(env, "POST", "/hr/employees", json={"name": name, "monthly_salary": str(salary), "user_id": str(env["users"][who])})
    return str((await _sql(env, "SELECT id FROM hr_employees WHERE tenant_id = :t AND name = :n", t=env["tenant_id"], n=name))[0].id)


async def lines(env, month: str | None = None, who: str = "accountant") -> list[dict]:
    """The month's shortages, once its salaries are calculated."""
    month = month or clock.current_month()
    await call(env, "POST", "/hr/payroll/calculate", json={"month": month})
    return (await call(env, "GET", "/hr/payroll/period", who, params={"month": month}))["shortages"]


async def decide(env, shift, amount, shortage, *, month: str | None = None, who: str = "accountant", status: int = 200):
    return await call(env, "PUT", f"/hr/payroll/period/shortages/{shift}", who, status, params={"month": month or clock.current_month()},
                      json={"amount": str(amount), "shortage": str(shortage)})


async def approved(env, month: str | None = None) -> None:
    for step in ("submit", "approve"):
        await call(env, "POST", f"/hr/payroll/period/{step}", params={"month": month or clock.current_month()})


async def net(env, month: str | None = None) -> D:
    """The one salary of the month."""
    [row] = await call(env, "GET", "/hr/payroll", params={"month": month or clock.current_month()})
    return D(str(row["net_salary"]))
