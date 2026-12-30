"""A safe, a bank account or a wallet of one branch: who is offered it, in what order, who sees what is in it, and that money
goes into or comes out of it only by whoever works there. One that names no branch is the whole company's, as every one was."""
import json
import uuid
from datetime import timedelta
from decimal import Decimal as D

import pytest

from app.activities.general.modules.finance.services.accounts import Place
from app.core.exceptions import Refusal
from app.platform.tenancy import clock
from tests.test_money_before_bill import _back, _open_shift, _take
from tests.test_ready_finance import _client, _one, _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_returns_in_a_closed_month import _shop
from tests.test_route_security_sweep import _user

HERE, THERE = "خزنة الفرع الأول", "خزنة فرع ٢"
CLERK = ["pos", "sales", "quotations", "shifts", "customers", "inventory", "purchases", "accounting:view", "accounting:journal", "reports"]


async def call(env, method: str, path: str, who: str = "admin", status: int = 200, **kw):
    async with _client() as c:
        r = await c.request(method, path, headers=env["h"][who], **kw)
    assert r.status_code == status, f"{path}: {r.text}"
    return r.json() if r.content else None


async def shop(accounting: bool = False, given: bool = True) -> dict:
    """Two branches. The safe and the wallet of the ledger tests are the company's; with `given`, each branch has a safe and a
    wallet of its own. `clerk` works in the first branch only and holds every right but `finance`."""
    env = await _shop(accounting)
    here, there = str(env["warehouse_id"]), str(env["warehouse2_id"])
    env["h"]["clerk"] = await _user(env["tenant_id"], "clerk", CLERK)
    env["clerk"] = (await call(env, "GET", "/auth/me", "clerk"))["id"]
    await call(env, "PUT", f"/users/{env['clerk']}/warehouses", json={"warehouse_ids": [here]})
    if given:
        for key, name, branch in (("here", HERE, here), ("there", THERE, there)):
            env[key] = (await call(env, "POST", "/safes", status=201, json={"name": name, "warehouse_id": branch}))["id"]
            env[f"{key}_wallet"] = (await call(env, "POST", "/wallets", status=201, json={"name": f"محفظة {name}", "type": "vodafone", "warehouse_id": branch}))["id"]
    return env


async def _branch_accountant(env) -> uuid.UUID:
    """`payer`: the first branch's accountant, who returns too."""
    env["h"]["payer"] = await _user(env["tenant_id"], "payer", [*CLERK, "finance", "sales:return"])
    payer = (await call(env, "GET", "/auth/me", "payer"))["id"]
    await _sql(env, "UPDATE users SET all_branches = false WHERE id = :u", u=uuid.UUID(payer))
    await call(env, "PUT", f"/users/{payer}/warehouses", json={"warehouse_ids": [str(env["warehouse_id"])]})
    return uuid.UUID(payer)


async def test_the_branch_is_written_with_the_account_and_its_change_is_in_the_log():
    env = await shop()
    here, there = str(env["warehouse_id"]), str(env["warehouse2_id"])
    row = await call(env, "PUT", f"/safes/{env['here']}", json={"warehouse_id": there})
    assert row["warehouse_id"] == there
    assert (await call(env, "PUT", f"/safes/{env['here']}", json={"name": "اسم تاني"}))["warehouse_id"] == there, "a change of name keeps it"
    assert (await call(env, "PUT", f"/safes/{env['here']}", json={"warehouse_id": None}))["warehouse_id"] is None
    assert (await call(env, "PUT", f"/wallets/{env['here_wallet']}", json={"warehouse_id": there}))["warehouse_id"] == there
    names = dict(await _sql(env, "SELECT id::text, name FROM warehouses WHERE tenant_id = :t", t=env["tenant_id"]))
    rows = await _sql(env, "SELECT entity_type, details FROM audit_log WHERE tenant_id = :t AND action_type = 'update' AND entity_type IN ('safe', 'wallet') ORDER BY created_at",
                      t=env["tenant_id"])
    said = [(e, (d if isinstance(d, dict) else json.loads(d)).get("branch")) for e, d in rows]
    assert said == [("safe", {"from": names[here], "to": names[there]}), ("safe", None), ("safe", {"from": names[there], "to": None}),
                    ("wallet", {"from": names[here], "to": names[there]})]
    for path in ("/safes", "/wallets"):
        await call(env, "POST", path, status=404, json={"name": "غريبة", "type": "vodafone", "warehouse_id": str(uuid.uuid4())})


async def test_what_is_offered_and_in_what_order():
    env = await shop()
    here, there, main = str(env["warehouse_id"]), str(env["warehouse2_id"]), str(env["safe_id"])

    async def ids(who, path="/safes", **params):
        return [r["id"] for r in await call(env, "GET", path, who, params=params)]

    assert await ids("admin", branch=there) == [env["there"], main, env["here"]], "the branch's, the company's, the others'"
    assert await ids("admin", branch=here) == [env["here"], main, env["there"]]
    assert (await ids("admin"))[0] == main
    assert await ids("clerk", branch=here) == [env["here"], main]
    assert await ids("clerk", branch=there) == [main, env["here"]]
    assert await ids("clerk", "/wallets", branch=here) == [env["here_wallet"], str(env["wallet_id"])]
    assert env["there"] in await ids("accountant"), "`finance` opens every account"
    assert [bool(r["branch"]) for r in await call(env, "GET", "/safes", "clerk")] == [False, True]


async def test_who_sees_what_is_in_it():
    env = await shop()
    seen = {r["id"]: r["balance"] for r in await call(env, "GET", "/safes", "clerk")}
    assert seen[str(env["safe_id"])] is None and D(str(seen[env["here"]])) == 0, "the company's money isn't a branch's to see"
    for who in ("admin", "accountant"):
        assert all(r["balance"] is not None for r in await call(env, "GET", "/safes", who))
    assert "balance" not in (await call(env, "GET", "/safes", "cashier"))[0]


async def test_a_shop_that_gave_no_account_a_branch_sees_what_it_saw():
    env = await shop(given=False)
    main = str(env["safe_id"])
    assert [(r["id"], D(str(r["balance"]))) for r in await call(env, "GET", "/safes", "clerk")] == [(main, D("1000"))]
    await call(env, "POST", f"/customers/{env['customer_id']}/payments", "clerk", json={"amount": "10", "safe_id": main})


async def test_no_form_takes_another_branchs_account():
    """Those a person without `finance` reaches. That every other one asks too is test_branch_limits_source.py's."""
    env = await shop(accounting=True)
    here, product, customer = str(env["warehouse_id"]), str(env["product_id"]), str(env["customer_id"])
    shift = (await call(env, "POST", "/shifts/open", "clerk", json={"warehouse_id": here, "initial_amount": "100"}))["id"]
    lines = {"warehouse_id": here, "items": [{"product_id": product, "qty": "1", "unit_price": "100"}]}
    quote = (await call(env, "POST", "/sales/quotations", "clerk", json=lines))["id"]
    manager = str(env["users"]["admin"])

    def till() -> dict:
        return {"created_at": clock.now().isoformat(), "local_id": str(uuid.uuid4())}

    def doors(safe: str, wallet: str) -> list[tuple[str, dict]]:
        return [
            (f"/customers/{customer}/payments", {"amount": "10", "safe_id": safe}),
            (f"/customers/{customer}/payments", {"amount": "10", "wallet_id": wallet}),
            (f"/shifts/{shift}/transactions", {"type": "deposit", "amount": "10", "payment_method": "wallet", "wallet_id": wallet}),
            (f"/shifts/{shift}/revenue-delivery", {"manager_id": manager, "manager_password": "Pass12345!", "amount": "10", "safe_id": safe}),
            ("/sales", {**lines, "shift_id": shift, "payment_method": "wallet", "wallet_id": wallet}),
            # As the app's till sends each one, with a connection too: when it was sold, and an id of its own.
            ("/sales", {**lines, **till(), "shift_id": shift, "payment_method": "wallet", "wallet_id": wallet}),
            ("/sales", {**lines, **till(), "shift_id": shift, "payments": [{"method": "wallet", "amount": "100", "wallet_id": wallet}]}),
            (f"/sales/{quote}/confirm-quotation", {"destination": "safe", "safe_id": safe}),
        ]

    for path, body in doors(env["there"], env["there_wallet"]):
        said = await call(env, "POST", path, "clerk", status=403, json=body)
        assert said.get("code") == "account_elsewhere" and "فرع ٢" in said["detail"], f"{path}: {said}"
    moved = await _one(env, "SELECT (SELECT count(*) FROM safe_transactions WHERE tenant_id = :t) + (SELECT count(*) FROM wallet_transactions WHERE tenant_id = :t)",
                       t=env["tenant_id"])
    assert moved == 0
    await _sql(env, "UPDATE safes SET balance = 1000 WHERE id = :i", i=uuid.UUID(env["here"]))
    for path, body in doors(env["here"], env["here_wallet"]):
        async with _client() as c:
            r = await c.post(path, headers=env["h"]["clerk"], json=body)
        assert r.status_code < 300, f"{path}: {r.text}"
    await call(env, "POST", f"/customers/{customer}/payments", "accountant", json={"amount": "10", "safe_id": env["there"]})


async def test_a_return_comes_out_of_an_account_its_person_runs():
    """Sold into the company's safe, which can't give it back now. A branch's accountant picks one of the branch's; what the
    company's holds and putting it right are the general manager's."""
    env = await shop()
    here, main = str(env["warehouse_id"]), str(env["safe_id"])
    await _branch_accountant(env)
    lines = {"warehouse_id": here, "items": [{"product_id": str(env["product_id"]), "qty": "1", "unit_price": "100"}]}
    sale = (await call(env, "POST", "/sales/quotations", "payer", json=lines))["id"]
    await call(env, "POST", f"/sales/{sale}/confirm-quotation", "payer", json={"destination": "safe", "safe_id": main})
    for safe, holds in ((main, 47), (env["here"], 500), (env["there"], 500)):
        await _sql(env, "UPDATE safes SET balance = :b WHERE id = :i", b=holds, i=uuid.UUID(safe))

    told = await call(env, "POST", f"/sales/{sale}/return", "payer", status=400, json={})
    assert told["code"] == "account_short" and "47" not in told["detail"] + told["detail_en"] and "اطلب من المدير" in told["detail"]
    told = await call(env, "POST", f"/sales/{sale}/return", status=400, json={})
    assert "47.00" in told["detail"] and "حوّل الفرق الأول" in told["detail"]
    places = {p["id"]: p["balance"] for p in (await call(env, "GET", f"/sales/{sale}/return-from", "payer"))["accounts"]}
    assert places.keys() == {env["here"], env["here_wallet"]} and D(places[env["here"]]) == 500
    assert {main, env["here"], env["there"]} <= {p["id"] for p in (await call(env, "GET", f"/sales/{sale}/return-from"))["accounts"]}

    def out_of(method: str, **where) -> dict:
        return {"instead": [{"account": main, "method": method, **where}]}

    for body, code in ((out_of("wallet", wallet_id=str(env["wallet_id"])), "account_company"), (out_of("cash", safe_id=env["there"]), "account_elsewhere")):
        assert (await call(env, "POST", f"/sales/{sale}/return", "payer", status=403, json=body))["code"] == code
    await call(env, "POST", f"/sales/{sale}/return", "payer", json=out_of("cash", safe_id=env["here"]))
    assert [await _one(env, "SELECT balance FROM safes WHERE id = :i", i=uuid.UUID(s)) for s in (main, env["here"], env["there"])] == [47, 400, 500]


async def test_money_held_for_a_record_is_given_back_out_of_an_account_its_person_runs():
    env = await shop()
    payer = await _branch_accountant(env)
    await _open_shift(env, payer)
    await _take(env, 60, safe_id=env["safe_id"], user=payer)
    await _sql(env, "UPDATE safes SET balance = 500 WHERE id = :i", i=uuid.UUID(env["here"]))
    for to, code in ((Place("wallet", wallet_id=env["wallet_id"]), "account_company"), (Place("cash", uuid.UUID(env["there"])), "account_elsewhere")):
        with pytest.raises(Refusal) as refused:
            await _back(env, user=payer, to=to)
        assert refused.value.code == code
    await _back(env, user=payer, to=Place("cash", uuid.UUID(env["here"])))
    assert await _one(env, "SELECT balance FROM safes WHERE id = :i", i=uuid.UUID(env["here"])) == 440


async def test_an_entry_moves_only_the_money_its_writer_may():
    env = await shop(accounting=True)
    await call(env, "POST", f"/customers/{env['customer_id']}/payments", json={"amount": "10", "safe_id": env["there"]})
    await call(env, "POST", f"/customers/{env['customer_id']}/payments", json={"amount": "10", "safe_id": env["here"]})
    of = dict(await _sql(env, "SELECT ref_id::text, account_id::text FROM acc_money_accounts WHERE tenant_id = :t", t=env["tenant_id"]))
    other = await _one(env, "SELECT id::text FROM acc_accounts WHERE tenant_id = :t AND role = 'other_income'", t=env["tenant_id"])

    def entry(safe: str) -> dict:
        return {"date": clock.today().isoformat(), "memo": "قيد", "warehouse_id": str(env["warehouse_id"]), "lines": [
            {"account_id": of[safe], "debit": "5"}, {"account_id": other, "credit": "5"}]}

    assert (await call(env, "POST", "/accounting/drafts", "clerk", status=403, json=entry(env["there"])))["code"] == "account_elsewhere"
    written = await call(env, "POST", "/accounting/drafts", status=201, json=entry(env["there"]))
    assert (await call(env, "POST", f"/accounting/drafts/{written['id']}/post", "clerk", status=403))["code"] == "account_elsewhere"
    mine = await call(env, "POST", "/accounting/drafts", "clerk", status=201, json=entry(env["here"]))
    await call(env, "POST", f"/accounting/drafts/{mine['id']}/post", "clerk")


async def test_a_sale_made_without_a_connection_is_recorded_where_the_till_put_it():
    """The wallet took the money when it was sold. The branch it was given since then doesn't lose the sale."""
    env = await shop()
    shift = (await call(env, "POST", "/shifts/open", "clerk", json={"warehouse_id": str(env["warehouse_id"]), "initial_amount": "0"}))["id"]
    await call(env, "POST", "/sales", "clerk", json={
        "warehouse_id": str(env["warehouse_id"]), "shift_id": shift, "payment_method": "wallet", "wallet_id": env["there_wallet"], "local_id": str(uuid.uuid4()),
        "created_at": (clock.now() - timedelta(minutes=5)).isoformat(), "saved_seconds_ago": 300, "items": [{"product_id": str(env["product_id"]), "qty": "1", "unit_price": "100"}]})


@pytest.mark.parametrize("own", [1, 0, 2])
async def test_what_a_manager_takes_at_closing_goes_into_the_branchs_safe(own):
    """Its one cash safe; the company's when it has none; and with two of its own nobody guesses."""
    env = await shop(given=False)
    here = str(env["warehouse_id"])
    mine = [(await call(env, "POST", "/safes", status=201, json={"name": f"خزنة {n}", "warehouse_id": here}))["id"] for n in range(own)]
    await call(env, "POST", "/safes", status=201, json={"name": THERE, "warehouse_id": str(env["warehouse2_id"])})
    await call(env, "POST", "/safes", status=201, json={"name": "حساب بنك", "safe_type": "bank", "warehouse_id": here})
    await _sql(env, "INSERT INTO safes (id, tenant_id, name, safe_type, holder_id, balance, is_active) VALUES (gen_random_uuid(), :t, 'محمود', 'person', :u, 0, true)",
               t=env["tenant_id"], u=env["users"]["doctor"])
    shift = (await call(env, "POST", "/shifts/open", "clerk", json={"warehouse_id": here, "initial_amount": "300"}))["id"]
    await call(env, "POST", f"/shifts/{shift}/close-with-manager", "clerk", json={
        "closing_balance": "300", "next_day_drawer": "100", "manager_id": str(env["users"]["admin"]), "manager_password": "Pass12345!"})
    into = [str(i) for (i,) in await _sql(env, "SELECT safe_id FROM safe_deposits WHERE tenant_id = :t AND shift_id = :s", t=env["tenant_id"], s=uuid.UUID(shift))]
    assert into == {1: mine, 0: [str(env["safe_id"])], 2: []}[own]
