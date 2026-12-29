"""Joining the tax authority's e-receipt system, the set-up (ETA slice R1): what a shop tells Mizan before
its first receipt, and a checklist of what is missing.

Nothing is sent yet, and only the workspaces in the server's ETA_WORKSPACES see any of it: to every other
one the routes don't exist. The client secret is encrypted under a key of its own (TENANT_SECRETS_KEY),
opens only for the workspace it was saved by, and no route gives it back.
"""
import json
import os
import uuid
from datetime import timedelta

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import text

from app.core.config import settings
from app.db.base import AsyncSessionLocal
from app.framework import tenant_secrets
from app.platform.tenancy.clock import today
from app.platform.tenancy.context import bind_tenant, current_tenant_id
from tests.test_c_stock_pur import _client, _env, _exec, _rows, cleanup_db_connections  # noqa: F401

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")

ADDRESS = {"code": "0", "governate": "السويس", "region_city": "الأربعين", "street": "شارع الجيش", "building_number": "17"}
TABLES = ("tenant_secrets", "eta_profile", "eta_branches", "eta_tills", "eta_item_codes", "eta_units")
CONNECTION = {"client_id": "8f0c-client-77aa", "client_secret": "s3cret-value", "expires_on": "2099-01-31"}


@pytest.fixture(autouse=True)
def switched_on(monkeypatch):
    monkeypatch.setattr(settings, "ETA_WORKSPACES", "*")


async def _setup(c, env, who="manager") -> dict:
    r = await c.get("/eta/setup", headers=env["h"][who])
    assert r.status_code == 200, r.text
    return r.json()


async def _ok(call) -> dict:
    r = await call
    assert r.status_code == 200, r.text
    return r.json()


def _steps(setup: dict) -> dict[str, bool]:
    return {s["id"]: s["done"] for s in setup["steps"]}


async def test_the_checklist_fills_as_the_shop_answers():
    env = await _env()
    h = env["h"]["manager"]
    a, b = str(env["a"]), str(env["b"])
    async with _client() as c:
        now = await _setup(c, env)
        assert _steps(now) == {"tax_number": False, "profile": False, "branches": False, "codes": False, "tills": False, "connection": False}
        assert (now["ready"], now["environment"], now["sending"]) == (False, "preprod", False)

        await _exec(env, "INSERT INTO store_settings (id, tenant_id, key, value) VALUES (:i, :t, 'tax_number', '987654321')", i=uuid.uuid4())
        now = await _ok(c.put("/eta/profile", json={"trade_name": "  كمبيوتر النور ", "activity_code": "٤٧٤١", "start_date": "2099-01-01"}, headers=h))
        assert _steps(now)["tax_number"] and _steps(now)["profile"]
        assert now["profile"] == {"trade_name": "كمبيوتر النور", "activity_code": "4741", "start_date": "2099-01-01"}
        assert now["tax_number"] == "987-654-321"

        # Every branch in use needs its code and address; one that is closed doesn't.
        now = await _ok(c.put(f"/eta/branches/{a}", json=ADDRESS, headers=h))
        assert not _steps(now)["branches"]
        assert next(s for s in now["steps"] if s["id"] == "branches")["missing"] == [b]
        await _exec(env, "UPDATE warehouses SET is_active = false WHERE id = :b", b=env["b"])
        now = await _setup(c, env)
        assert _steps(now)["branches"] and [x["id"] for x in now["branches"]] == [a]

        # A till counts once ETA has switched it on.
        now = await _ok(c.post("/eta/tills", json={"warehouse_id": a, "name": "الكاشير", "serial": "SN-1"}, headers=h))
        [till] = now["tills"]
        assert (till["name"], till["serial"], till["active"], _steps(now)["tills"]) == ("الكاشير", "SN-1", False, False)
        now = await _ok(c.put(f"/eta/tills/{till['id']}", json={"active": True}, headers=h))
        assert _steps(now)["tills"] and now["tills"][0]["active"] and not now["ready"]

        now = await _ok(c.put("/eta/connection", json=CONNECTION, headers=h))
        assert _steps(now) == {**dict.fromkeys(_steps(now), True), "codes": False} and not now["ready"]  # test_eta_codes.py
        await _exec(env, "INSERT INTO eta_item_codes (tenant_id, product_id, code_type, code, approved)"
                         " SELECT tenant_id, id, 'GS1', '10001101', true FROM products WHERE tenant_id = :t")
        now = await _setup(c, env)
    assert all(_steps(now).values()) and now["ready"] is True
    assert now["sending"] is False, "nothing is sent in this version, however complete the set-up is"


async def test_a_storeroom_that_never_sold_needs_no_registering():
    env = await _env()
    a, b = str(env["a"]), str(env["b"])
    async with _client() as c:
        await _exec(env, "UPDATE warehouses SET warehouse_type = 'showroom' WHERE id = :a", a=env["a"])
        now = await _setup(c, env)
        assert {x["id"]: x["sells"] for x in now["branches"]} == {a: True, b: False}
        now = await _ok(c.put(f"/eta/branches/{a}", json=ADDRESS, headers=env["h"]["manager"]))
        assert _steps(now)["branches"]
        await _exec(env, "INSERT INTO sales (id, tenant_id, invoice_number, warehouse_id, cashier_id, status, sale_mode, total, net_total,"
                         " discount_amount, paid_amount, is_credit, payment_method)"
                         " VALUES (:i, :t, 'S-1', :b, :u, 'confirmed', 'retail', 1, 1, 0, 1, false, 'cash')", i=uuid.uuid4(), b=env["b"], u=env["users"]["manager"])
        now = await _setup(c, env)
        assert next(s for s in now["steps"] if s["id"] == "branches")["missing"] == [b]


async def test_the_client_secret_is_encrypted_and_never_comes_back():
    env = await _env()
    async with _client() as c:
        now = await _ok(c.put("/eta/connection", json=CONNECTION, headers=env["h"]["manager"]))
    assert now["connection"] == {"state": "saved", "client_id_end": "77aa", "expires_on": "2099-01-31",
                                 "days_left": now["connection"]["days_left"], "saved_at": now["connection"]["saved_at"]}
    assert now["connection"]["days_left"] > 365
    assert "s3cret-value" not in json.dumps(now)
    [row] = await _rows(env, "SELECT * FROM tenant_secrets")
    assert "s3cret" not in str(row) and "8f0c" not in str(row)
    [entry] = await _rows(env, "SELECT * FROM audit_log WHERE entity_type = 'eta_connection'")
    assert "s3cret" not in str(entry) and "8f0c" not in str(entry)

    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        kept = json.loads(await tenant_secrets.read(s, env["tenant_id"], "eta:preprod"))
    current_tenant_id.set(None)
    assert kept == {"client_id": CONNECTION["client_id"], "client_secret": CONNECTION["client_secret"]}


async def test_a_secret_opens_only_for_its_own_workspace():
    one, two = await _env(), await _env()
    async with _client() as c:
        await _ok(c.put("/eta/connection", json=CONNECTION, headers=one["h"]["manager"]))
        [row] = await _rows(one, "SELECT sealed FROM tenant_secrets")
        await _exec(two, "INSERT INTO tenant_secrets (tenant_id, name, sealed) VALUES (:t, 'eta:preprod', :s)", s=row.sealed)
        assert (await _setup(c, two))["connection"]["state"] == "unreadable"


async def test_the_key_can_be_changed_and_a_lost_one_says_so(monkeypatch):
    env = await _env()
    old, new = Fernet.generate_key().decode(), Fernet.generate_key().decode()
    monkeypatch.setattr(settings, "TENANT_SECRETS_KEY", old)
    async with _client() as c:
        await _ok(c.put("/eta/connection", json=CONNECTION, headers=env["h"]["manager"]))
        monkeypatch.setattr(settings, "SECRET_KEY", "another-secret-key-for-sessions-0123456789")
        monkeypatch.setattr(settings, "TENANT_SECRETS_KEY", f"{new},{old}")
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            assert await tenant_secrets.read(s, env["tenant_id"], "eta:preprod")
            monkeypatch.setattr(settings, "TENANT_SECRETS_KEY", new)
            assert await tenant_secrets.read(s, env["tenant_id"], "eta:preprod") is None
        current_tenant_id.set(None)


def test_production_needs_its_own_key(monkeypatch):
    monkeypatch.setattr(settings, "TENANT_SECRETS_KEY", "")
    monkeypatch.setattr(settings, "APP_ENV", "production")
    monkeypatch.setattr(settings, "MIZAN_MODE", "cloud")
    assert tenant_secrets.available() is False
    monkeypatch.setattr(settings, "TENANT_SECRETS_KEY", "too-short")
    assert tenant_secrets.available() is False
    with pytest.raises(tenant_secrets.NoKey):
        tenant_secrets.seal(uuid.uuid4(), "x", "value")
    monkeypatch.setattr(settings, "MIZAN_MODE", "desktop")  # an on-site install has its own SECRET_KEY
    assert tenant_secrets.available() is True


async def test_without_a_key_the_connection_is_refused_and_the_rest_works(monkeypatch):
    env = await _env()
    monkeypatch.setattr(tenant_secrets, "available", lambda: False)
    async with _client() as c:
        r = await c.put("/eta/connection?lang=en", json=CONNECTION, headers=env["h"]["manager"])
        assert r.status_code == 409 and "Mizan's server" in r.json()["detail"]
        assert (await _setup(c, env))["connection"]["state"] == "none"
    assert await _rows(env, "SELECT 1 FROM tenant_secrets") == []


async def test_a_connection_that_ended_is_not_ready_and_can_be_removed():
    env = await _env()
    async with _client() as c:
        await _ok(c.put("/eta/connection", json=CONNECTION, headers=env["h"]["manager"]))
        await _exec(env, "UPDATE tenant_secrets SET expires_on = :d WHERE tenant_id = :t", d=today() - timedelta(days=2))
        now = await _setup(c, env)
        assert (now["connection"]["state"], now["connection"]["days_left"], _steps(now)["connection"]) == ("ended", -2, False)
        now = await _ok(c.delete("/eta/connection", headers=env["h"]["manager"]))
        assert now["connection"]["state"] == "none"
    assert [r.action_type for r in await _rows(env, "SELECT action_type FROM audit_log WHERE entity_type = 'eta_connection'"
                                                    " ORDER BY created_at")] == ["save", "remove"]


@pytest.mark.parametrize("method, path, body, says", [
    ("PUT", "/eta/profile", {"activity_code": "47"}, "4 digits"),
    ("PUT", "/eta/profile", {"trade_name": "x" * 201}, "200"),
    ("PUT", "/eta/branches/{a}", {**ADDRESS, "street": " "}, "street"),
    ("PUT", "/eta/branches/{a}", {**ADDRESS, "code": "9" * 51}, "50"),
    ("POST", "/eta/tills", {"warehouse_id": "{a}", "name": "", "serial": "SN"}, "name"),
    ("POST", "/eta/tills", {"warehouse_id": "{a}", "name": "Till", "serial": "s" * 101}, "100"),
    ("PUT", "/eta/connection", {**CONNECTION, "client_secret": ""}, "client secret"),
    ("PUT", "/eta/connection", {**CONNECTION, "expires_on": "2020-01-01"}, "already ended"),
    ("PUT", "/eta/connection", {**CONNECTION, "expires_on": None}, "end date"),
])
async def test_a_wrong_answer_is_refused_in_the_screens_language(method, path, body, says):
    env = await _env()
    a = str(env["a"])
    body = {k: v.replace("{a}", a) if isinstance(v, str) else v for k, v in body.items()}
    async with _client() as c:
        r = await c.request(method, path.replace("{a}", a) + "?lang=en", json=body, headers=env["h"]["manager"])
        assert r.status_code == 422 and says in r.json()["detail"], r.text
        arabic = await c.request(method, path.replace("{a}", a), json=body, headers=env["h"]["manager"])
        assert arabic.status_code == 422 and arabic.json()["detail"] != r.json()["detail"]
        assert not any(_steps(await _setup(c, env)).values())


async def test_two_branches_or_tills_cant_share_what_eta_knows_them_by():
    env = await _env()
    h, a, b = env["h"]["manager"], str(env["a"]), str(env["b"])
    async with _client() as c:
        await _ok(c.put(f"/eta/branches/{a}", json=ADDRESS, headers=h))
        r = await c.put(f"/eta/branches/{b}?lang=en", json=ADDRESS, headers=h)
        assert r.status_code == 409 and "code" in r.json()["detail"]
        till = {"warehouse_id": a, "name": "1", "serial": "SN-1"}
        [first] = (await _ok(c.post("/eta/tills", json=till, headers=h)))["tills"]
        r = await c.post("/eta/tills?lang=en", json={**till, "name": "2", "warehouse_id": b}, headers=h)
        assert r.status_code == 409 and "serial" in r.json()["detail"]
        assert (await _ok(c.delete(f"/eta/tills/{first['id']}", headers=h)))["tills"] == []


async def test_another_workspaces_branch_and_till_are_not_found():
    one, two = await _env(), await _env()
    async with _client() as c:
        [till] = (await _ok(c.post("/eta/tills", json={"warehouse_id": str(one["a"]), "name": "1", "serial": "SN-1"},
                                   headers=one["h"]["manager"])))["tills"]
        h = two["h"]["manager"]
        for call in (c.put(f"/eta/branches/{one['a']}", json=ADDRESS, headers=h),
                     c.post("/eta/tills", json={"warehouse_id": str(one["a"]), "name": "1", "serial": "SN-2"}, headers=h),
                     c.put(f"/eta/tills/{till['id']}", json={"active": True}, headers=h),
                     c.delete(f"/eta/tills/{till['id']}", headers=h)):
            assert (await call).status_code == 404
        assert (await _setup(c, two))["tills"] == []


async def test_it_does_not_exist_for_a_workspace_that_isnt_on_the_list(monkeypatch):
    on, off = await _env(), await _env()
    [slug] = [r.slug for r in await _rows(on, "SELECT slug FROM tenants WHERE id = :t", t=on["tenant_id"])]
    async with _client() as c:
        for listed, status in (("", 404), (f" other, {slug.upper()} ", 200)):
            monkeypatch.setattr(settings, "ETA_WORKSPACES", listed)
            assert (await c.get("/eta/setup", headers=on["h"]["manager"])).status_code == status
            for method, path, body in (("GET", "/eta/setup", None), ("PUT", "/eta/profile", {}), ("PUT", "/eta/connection", CONNECTION),
                                       ("DELETE", "/eta/connection", None)):
                r = await c.request(method, path, json=body, headers=off["h"]["manager"])
                assert r.status_code == 404, (path, r.text)
    assert await _rows(off, "SELECT 1 FROM tenant_secrets") == []


async def test_only_who_runs_the_workspace_sets_it_up():
    env = await _env()
    async with _client() as c:
        for who in ("cashier", "storekeeper", "accountant"):
            assert (await c.get("/eta/setup", headers=env["h"][who])).status_code == 403
            assert (await c.put("/eta/connection", json=CONNECTION, headers=env["h"][who])).status_code == 403


async def test_the_new_tables_keep_each_workspace_to_its_own_rows():
    async with AsyncSessionLocal() as s:
        rows = (await s.execute(text("SELECT c.relname, c.relrowsecurity AND c.relforcerowsecurity AS on, count(p.*) AS policies"
                                     " FROM pg_class c LEFT JOIN pg_policies p ON p.tablename = c.relname"
                                     " WHERE c.relname = ANY(:n) GROUP BY 1, 2"),
                                {"n": list(TABLES)})).all()
    assert {r.relname: (r.on, r.policies) for r in rows} == dict.fromkeys(TABLES, (True, 1))
