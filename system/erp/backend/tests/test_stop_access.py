"""Stopping someone's access with one tap, and letting them back in (PUT /users/{id}/access). Who may do it to
whom is tried with every other way of changing a user, in test_user_rights.py."""
import os

import pytest

from app.platform.auth.routes import auth
from tests.test_empty_start import _rows, made  # noqa: F401  (the fixture)
from tests.test_user_rights import CLERK, PASSWORD, app, shop  # noqa: F401  (the fixture)

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture(autouse=True)
def sign_in_freely(monkeypatch):
    """The whole suite signs in from one address, and may have used up its ten a minute."""
    monkeypatch.setitem(app.dependency_overrides, auth.login_limiter, lambda: None)


async def _sign_in(s, name, password=PASSWORD):
    slug = (await _rows(s.tid, "SELECT slug FROM tenants WHERE id = :t"))[0][0]
    everyone = await s.ok("boss", "GET", "/users?include_stopped=true")
    login = next((u["username"] for u in everyone if u["id"] == s.ids.get(name)), name)
    return await s.c.post("/auth/login", json={"username": login, "password": password, "tenant_slug": slug})


def _access(s, name):
    return f"/users/{s.ids[name]}/access"


async def test_a_stopped_cashier_is_out_everywhere_and_his_work_stays(shop):  # noqa: F811
    await shop.hire("cashier")
    await shop.ok("boss", "PUT", f"/users/{shop.ids['cashier']}/warehouses", {"warehouse_ids": [shop.wh]})
    shift = await shop.ok("cashier", "POST", "/shifts/open", {"warehouse_id": shop.wh, "initial_amount": "200"})
    second_screen = (await _sign_in(shop, "cashier")).json()["access_token"]

    out = await shop.ok("boss", "PUT", _access(shop, "cashier"), {"active": False})
    assert out["is_active"] is False
    for headers in (shop.tokens["cashier"], {"Authorization": f"Bearer {second_screen}"}):  # the till, and a phone
        assert (await shop.c.get("/auth/me", headers=headers)).status_code == 401
    r = await shop.c.post("/sales", headers=shop.tokens["cashier"], json={"warehouse_id": shop.wh, "shift_id": shift["id"], "items": []})
    assert r.status_code == 401
    shop.c.cookies.clear()
    said = await _sign_in(shop, "cashier")
    assert (said.status_code, said.json()["detail"]) == (403, "دخولك متوقّف. كلّم صاحب المحل.")
    # A wrong password says what it says to anyone: guessing doesn't find out who was stopped.
    wrong = [await _sign_in(shop, who, "not-it-123") for who in ("cashier", "boss", "nobody")]
    assert {(w.status_code, w.json()["detail"]) for w in wrong} == {(401, "اسم المستخدم أو كلمة المرور غير صحيحة")}

    # Out of every list to pick from, still on the users screen, and his shift waits for its count.
    assert shop.ids["cashier"] not in {u["id"] for u in await shop.ok("boss", "GET", "/users")}
    assert shop.ids["cashier"] not in {u["id"] for u in await shop.ok("boss", "GET", "/users/staff")}
    row = (await shop.ok("boss", "GET", "/users?include_stopped=true"))[-1]
    assert (row["id"], row["full_name"], row["is_active"], row["needs_branch"]) == (shop.ids["cashier"], "cashier", False, False)
    waiting = await shop.ok("boss", "GET", f"/shifts?cashier_id={shop.ids['cashier']}&open_only=true")
    assert [(w["id"], w["cashier_name"]) for w in waiting] == [(shift["id"], "cashier")]
    assert await shop.ok("boss", "GET", f"/shifts?cashier_id={shop.ids['boss']}&open_only=true") == []
    closed = await shop.ok("boss", "POST", f"/shifts/{shift['id']}/close-with-manager",
                           {"closing_balance": "195", "manager_id": shop.ids["boss"], "manager_password": "Pass12345!"})
    assert (closed["cashier_id"], closed["closed_by"], closed["variance"]) == (shop.ids["cashier"], shop.ids["boss"], -5)
    assert await shop.ok("boss", "GET", f"/shifts?cashier_id={shop.ids['cashier']}&open_only=true") == []


async def test_letting_him_back_in_starts_a_new_session(shop):  # noqa: F811
    await shop.hire("cashier")
    before = await shop.state()
    await shop.ok("boss", "PUT", _access(shop, "cashier"), {"active": False})
    out = await shop.ok("boss", "PUT", _access(shop, "cashier"), {"active": True})
    assert out["is_active"] is True
    assert (await shop.c.get("/auth/me", headers=shop.tokens["cashier"])).status_code == 401  # the old one stays ended
    assert (await _sign_in(shop, "cashier")).status_code == 200
    shop.c.cookies.clear()
    after = await shop.state()
    assert after[1:] == before[1:]  # his roles and branches, as they were
    assert [r[:-1] for r in after[0]] == [r[:-1] for r in before[0]]

    # Once more each way changes nothing, and is not written down again.
    await shop.ok("boss", "PUT", _access(shop, "cashier"), {"active": True})
    await shop.ok("boss", "DELETE", f"/users/{shop.ids['cashier']}")
    await shop.ok("boss", "PUT", _access(shop, "cashier"), {"active": False})
    log = await _rows(shop.tid, "SELECT action_type, user_name FROM audit_log WHERE tenant_id = :t AND entity_type = 'user' "
                                "AND action_type IN ('stop', 'let_back_in') ORDER BY created_at")
    assert [tuple(r) for r in log] == [("stop", "صاحب المحل"), ("let_back_in", "صاحب المحل"), ("stop", "صاحب المحل")]


async def test_who_is_never_stopped_or_let_back_in(shop):  # noqa: F811
    assert "حسابك" in await shop.refused("boss", "PUT", _access(shop, "boss"), {"active": False}, (400,))
    await shop.hire("clerk", grants=CLERK)
    await shop.hire("second", "admin")
    await shop.ok("boss", "PUT", _access(shop, "second"), {"active": False})
    await shop.refused("clerk", "PUT", _access(shop, "second"), {"active": True})


async def test_letting_back_in_keeps_to_the_plan(shop, monkeypatch):  # noqa: F811
    from app.platform.billing.services import plan_gating

    await shop.hire("cashier")
    await shop.ok("boss", "PUT", _access(shop, "cashier"), {"active": False})
    limits = plan_gating.get_plan_limits
    monkeypatch.setattr(plan_gating, "get_plan_limits", lambda plan: {**limits(plan), "max_users": 1})
    assert "باقتك فيها موظف واحد" in await shop.refused("boss", "PUT", _access(shop, "cashier"), {"active": True})
