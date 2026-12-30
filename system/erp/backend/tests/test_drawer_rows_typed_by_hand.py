"""What may be cancelled in a drawer: the rows somebody typed into it, and a customer's payment, whose debt comes back with it.
Every other row has its money recorded somewhere else too, so it is refused with where to undo it (pos/by_hand.py)."""
import ast
import uuid
from decimal import Decimal as D
from pathlib import Path

import pytest

from app.activities.general.modules.pos import by_hand
from app.activities.general.modules.pos.models import DrawerTxType
from tests.test_accounting_ledger import _balances
from tests.test_cancel_a_drawer_payment import BOTH, _paid
from tests.test_give_back_after_closing import _back as _give_customer_back
from tests.test_give_back_after_closing import _closed, _open
from tests.test_money_before_bill import _back as _give_held_back
from tests.test_money_before_bill import _take
from tests.test_ready_finance import _client, _sql, cleanup_db_connections, pytestmark  # noqa: F401
from tests.test_returns_in_a_closed_month import _call

BACKEND = Path(by_hand.__file__).resolve().parents[5]
LINKS = {"ref_id", "held_payment_id", "customer_payment_id"}
CANCELLED = {"typed deposit", "typed expense", "typed withdrawal", "typed by wallet", "customer's payment"}
REFUSED = {
    "sale": by_hand.OF_A_SALE,
    "return": by_hand.OF_A_SALE,
    "delivery to a safe": by_hand.TO_A_SAFE,
    "before a bill": by_hand.BEFORE_A_BILL,
    "given back before a bill": by_hand.BEFORE_A_BILL,
    "given back to a customer": by_hand.BACK_TO_A_CUSTOMER,
}


async def _rows(env) -> dict:
    return {r.id: r for r in await _sql(env, "SELECT * FROM drawer_transactions WHERE tenant_id = :t", t=env["tenant_id"])}


async def _every_kind(accounting: bool) -> tuple[dict, str, dict]:
    """An open drawer holding one row of each kind, each made by what makes it: (shop, shift, {kind: row})."""
    env, customer, paid_before, _ = await _closed(accounting)
    shift, rows = await _open(env, "1000"), {}
    admin = env["users"]["admin"]

    async def made(kind: str, how) -> dict:
        before = await _rows(env)
        done = await how
        if hasattr(done, "status_code"):
            assert done.status_code in (200, 201), (kind, done.text)
        new = [r for i, r in (await _rows(env)).items() if i not in before]
        assert len(new) == 1 and str(new[0].shift_id) == str(shift), (kind, new)
        rows[kind] = new[0]
        return done

    def sell(qty):
        return _call(env, "POST", "/sales", json={"warehouse_id": str(env["warehouse_id"]), "items": [{"product_id": str(env["product_id"]), "qty": str(qty), "unit_price": "100"}]})

    def typed(kind, **more):
        return _call(env, "POST", f"/shifts/{shift}/transactions", json={"type": kind, "amount": "20", **more})

    await made("sale", sell(5))
    back = (await made("the one returned", sell(1))).json()["id"]
    await made("return", _call(env, "POST", f"/sales/{back}/return"))
    del rows["the one returned"]
    for kind in ("deposit", "expense", "withdrawal"):
        await made(f"typed {kind}", typed(kind))
    await made("typed by wallet", typed("deposit", payment_method="wallet", wallet_id=str(env["wallet_id"])))
    await made("customer's payment", _paid(env, customer))
    await made("given back to a customer", _give_customer_back(env, paid_before, shift_id=shift))
    await made("before a bill", _take(env, 300, user=admin))
    await made("given back before a bill", _give_held_back(env, 100, user=admin))
    await made("delivery to a safe", _call(env, "POST", f"/shifts/{shift}/revenue-delivery", json={
        "amount": "300", "safe_id": str(env["safe_id"]), "manager_id": str(admin), "manager_password": "Pass12345!"}))
    return env, shift, rows


async def _money(env, shift: str) -> dict:
    """The drawer on screen, every other place money is in, and the books."""
    t = env["tenant_id"]
    out = {"drawer": D(str((await _call(env, "GET", f"/shifts/{shift}/summary")).json()["expected_balance"]))}
    for name, sql in (("safes", "SELECT SUM(balance) FROM safes"), ("wallets", "SELECT SUM(balance) FROM payment_wallets"), ("owed", "SELECT SUM(balance) FROM customers"),
                      ("rows", "SELECT COUNT(*) FILTER (WHERE cancelled_at IS NULL) FROM drawer_transactions")):
        out[name] = (await _sql(env, f"{sql} WHERE tenant_id = :t", t=t))[0][0]
    out["books"] = await _balances()
    return out


@BOTH
async def test_only_what_was_typed_and_a_customers_payment_is_cancelled(accounting):
    env, shift, rows = await _every_kind(accounting)
    assert rows.keys() == CANCELLED | REFUSED.keys()
    # A type, or a link to something else, that is added later needs a row of its own above.
    assert {str(r.type) for r in rows.values()} == {t.name for t in DrawerTxType}
    columns = await _sql(env, "SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'drawer_transactions'")
    linked = {c.column_name for c in columns} - by_hand.FILLED
    assert linked == LINKS == {name for name in linked if any(getattr(r, name) for r in rows.values())}

    before = await _money(env, shift)
    for kind, where in REFUSED.items():
        r = await _call(env, "DELETE", f"/shifts/transactions/{rows[kind].id}")
        assert (r.status_code, r.json()["detail"]) == (400, where), kind
        assert await _money(env, shift) == before, kind

    drawer = {"typed deposit": -20, "typed expense": 20, "typed withdrawal": 20, "typed by wallet": 0, "customer's payment": -100}
    for kind in sorted(CANCELLED):
        was = await _money(env, shift)
        r = await _call(env, "DELETE", f"/shifts/transactions/{rows[kind].id}")
        assert r.status_code == 204, (kind, r.text)
        now = await _money(env, shift)
        assert now["drawer"] - was["drawer"] == drawer[kind], kind
        assert (now["safes"], now["rows"]) == (was["safes"], was["rows"] - 1), kind
        assert now["wallets"] - was["wallets"] == (-20 if kind == "typed by wallet" else 0), kind
        assert now["owed"] - was["owed"] == (100 if kind == "customer's payment" else 0), kind
        assert (now["books"] != was["books"]) is accounting, kind


@pytest.mark.parametrize("ended", ["counted short", "handed to a manager", "handed to the next cashier"])
async def test_a_drawer_that_ended_wrote_no_row_of_it_and_none_is_cancelled(ended):
    """A shortage is the shift's, and what was handed over is the safe's or the next shift's: no row in the drawer says either."""
    env, shift, rows = await _every_kind(accounting=True)
    holds, there, cashier = (await _money(env, shift))["drawer"], await _rows(env), env["users"]["cashier"]
    await _sql(env, "INSERT INTO user_warehouses (user_id, warehouse_id) VALUES (:u, :w)", u=cashier, w=env["warehouse_id"])
    path, body = {
        "counted short": ("close", {"closing_balance": str(holds - 50)}),
        "handed to a manager": ("close-with-manager", {"closing_balance": str(holds), "next_day_drawer": "100", "manager_id": str(env["users"]["admin"]), "manager_password": "Pass12345!"}),
        "handed to the next cashier": ("transfer", {"to_user_id": str(cashier), "amount": str(holds)}),
    }[ended]
    r = await _call(env, "POST", f"/shifts/{shift}/{path}", json=body)
    assert r.status_code == 200, r.text
    now = (await _sql(env, "SELECT status::text AS status, difference FROM shifts WHERE tenant_id = :t AND id = :s", t=env["tenant_id"], s=uuid.UUID(str(shift))))[0]
    assert (now.status, now.difference) == ("closed", -50 if ended == "counted short" else 0)
    assert (await _rows(env)).keys() == there.keys()
    for kind, row in rows.items():
        r = await _call(env, "DELETE", f"/shifts/transactions/{row.id}")
        assert (r.status_code, "وردية مغلقة" in r.json()["detail"]) == (400, True), kind


def _typed(**more) -> dict:
    return {**dict.fromkeys(by_hand.FILLED), "type": "deposit", "amount": D("20"), "payment_method": "cash", "note": "فكة", **more}


@pytest.mark.parametrize("row", [
    _typed(type="shortage_paid"), _typed(type="handover"), _typed(safe_transaction_id=uuid.uuid4()), _typed(type="expense", supplier_payment_id=uuid.uuid4()),
    _typed(type="expense", customer_payment_id=uuid.uuid4()), _typed(customer_payment_id=uuid.uuid4(), safe_transaction_id=uuid.uuid4()),
], ids=["a new type", "another", "a new link", "a new link on an expense", "a link on the wrong type", "a new link beside one that is allowed"])
def test_what_is_added_later_is_refused_until_it_is_allowed(row):
    assert by_hand.undone_elsewhere(row) == by_hand.ELSEWHERE


def test_a_sales_rows_are_refused_by_their_type_alone():
    for t in (DrawerTxType.sale, DrawerTxType.return_):
        assert by_hand.undone_elsewhere(_typed(type=t.name)) == by_hand.OF_A_SALE


def test_a_row_that_a_module_writes_names_what_it_belongs_to():
    """With neither a link nor a type of its own, it would pass for one somebody typed."""
    typed_in, unnamed, seen = 0, [], 0
    for path in (BACKEND / "app").rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        if "DrawerTransaction(" not in source:
            continue
        for fn in (n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.AsyncFunctionDef | ast.FunctionDef)):
            for call in (n for n in ast.walk(fn) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "DrawerTransaction"):
                seen += 1
                given = {k.arg: ast.unparse(k.value) for k in call.keywords}
                if path.name == "service.py" and path.parent.name == "pos" and fn.name == "add_transaction":
                    typed_in += 1
                elif not LINKS & given.keys() and given.get("type") != "DrawerTxType.revenue_delivery":
                    unnamed.append(f"{path.relative_to(BACKEND)}: {fn.name}")
    assert (typed_in, unnamed) == (1, []) and seen >= 9, seen
