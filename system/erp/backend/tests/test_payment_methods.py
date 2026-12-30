"""A way of paying has one name on every screen, paper and file, and every place that lists the ways knows them all.

A place that forgets one shows its code to the shop («card»), or drops the money from what it adds up. The screens' own lists
are held by the frontend's test (src/lib/__tests__/paymentMethods.test.ts).
"""
import ast
import io
import uuid
from decimal import Decimal as D
from pathlib import Path

import openpyxl
import pytest

import app as backend
from app.activities.general.modules.accounting.services import chart
from app.activities.general.modules.sales.services import papers
from app.activities.general.modules.sales.services.record import METHODS as SOLD_BY
from app.activities.general.modules.sales.services.record import Payment
from app.db.base import AsyncSessionLocal
from app.framework.sheets import METHODS
from app.integrations.eta_einvoice.receipt import PAYMENTS
from app.platform.tenancy.clock import today
from app.platform.tenancy.context import bind_tenant
from tests.test_named_accounts import _bill, _into, _shop, _take
from tests.test_ready_finance import _client, _sql, cleanup_db_connections, pytestmark  # noqa: F401

APP = Path(backend.__file__).parent
NAMES = {"cash": ("كاش", "Cash"), "bank": ("تحويل بنكي", "Bank transfer"), "card": ("كارت", "Card"), "cheque": ("شيك", "Cheque"), "wallet": ("محفظة", "Wallet")}
# Lists that leave the card out, each with its reason. A new one is a decision, not a slip.
WITHOUT_CARD = {
    "activities/general/modules/sales/schemas.py": "the till's own ways: its buttons get the card with the new till",
    "activities/restaurant/modules/restaurant/schemas.py": "paid in the till's own panel: the card comes with its button there",
}


def _lists(path: Path):
    """The literals of a file that list ways of paying: each has cash or a bank transfer, and a cheque."""
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        parts = node.keys if isinstance(node, ast.Dict) else node.elts if isinstance(node, ast.Tuple | ast.List | ast.Set) else ()
        said = {p.value for p in parts if isinstance(p, ast.Constant)}
        if "cheque" in said and said & {"cash", "bank"}:
            yield node.lineno, said


def test_every_list_of_the_ways_to_pay_has_the_card():
    found = {(path.relative_to(APP).as_posix(), line): said for path in APP.rglob("*.py") for line, said in _lists(path)}
    assert len(found) >= 10, "the search finds the lists"
    missing = [where for where, said in found.items() if "card" not in said and where[0] not in WITHOUT_CARD]
    assert not missing
    assert {where[0] for where, said in found.items() if "card" not in said} == set(WITHOUT_CARD), "one that has it now leaves the list"


def test_each_way_has_one_name():
    for method, (ar, en) in NAMES.items():
        assert METHODS[method] == ar
        assert papers.WORDS["ar"]["how"][method] == ar and papers.WORDS["en"]["how"][method] == en
    for lang in ("ar", "en"):
        for kind in ("paid", "how", "refunded"):
            assert SOLD_BY <= papers.WORDS[lang][kind].keys(), (lang, kind)
    assert PAYMENTS == {"cash": "C", "card": "V"}, "the tax receipt's codes; any other way is O"


async def test_a_sale_paid_each_way_is_named_the_same_everywhere():
    """The shift's report, on screen and on paper, the day's statement, the sales file, the books, the invoice and the till's
    receipt."""
    env = await _shop()
    sold, ways = {}, {"cash": Payment("cash"), "wallet": Payment("wallet", wallet_id=env["wallet_id"]), "cheque": Payment("cheque"),
                      "bank": Payment("bank", **_into(env, "bank")), "card": Payment("card", **_into(env, "card"))}
    for n, (method, payment) in enumerate(ways.items()):
        sold[method] = (await _bill(env, payment, price=str(100 + n), record=uuid.uuid4())).sale
    await _take(env, 30, method="card", safe_id=env["bank_id"], press="held")
    day = {"from_date": today().isoformat(), "to_date": today().isoformat()}
    async with _client() as c:
        async def get(path, **params):
            r = await c.get(path, params=params, headers=env["h"]["admin"])
            assert r.status_code == 200, (path, r.text[:300])
            return r
        token = (await c.post("/auth/print-token", json={}, headers=env["h"]["admin"])).json()["token"]
        summary = (await get(f"/shifts/{env['shift_id']}/summary")).json()
        shift = (await c.get(f"/print/shift/{env['shift_id']}", params={"token": token})).text
        ledger = (await get("/reports/ledger", **day)).json()
        rows = list(openpyxl.load_workbook(io.BytesIO((await get("/sales/export", **day)).content)).active.values)

    assert {p["method"]: D(str(p["total"])) for p in summary["payment_breakdown"]} == {m: D(100 + n) for n, m in enumerate(ways)}
    assert "كارت — بنك مصر" in shift and "شيك" in shift and ">card<" not in shift
    stated = {line["invoice_number"]: line["payment_method"] for line in ledger["sale_items"]}
    number, way_paid = rows[0].index("رقم الفاتورة"), rows[0].index("طريقة الدفع")
    filed = {r[number]: r[way_paid] for r in rows[1:]}
    for method, sale in sold.items():
        ar, en = NAMES[method]
        assert stated[sale.invoice_number] == filed[sale.invoice_number] == ar
        async with AsyncSessionLocal() as s:
            await bind_tenant(s, env["tenant_id"])
            for lang, name in (("ar", ar), ("en", en)):
                paper = await papers.read(s, sale.id, lang)
                (way, _, account), = paper.ways
                said = papers.way(paper.w["how"], way, account)
                assert said == ("فودافون كاش" if method == "wallet" else name)

    # In the books: the card and the transfer in the account named, the cheque in the default bank account.
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        named = await chart.money_account(s, env["tenant_id"], "safe", env["bank_id"])
    debits = {r.number: r.account_id for r in await _sql(env, """
        SELECT s.invoice_number AS number, l.account_id FROM acc_lines l JOIN acc_entries e ON e.id = l.entry_id
          JOIN sales s ON s.id = e.source_id JOIN acc_money_accounts m ON m.account_id = l.account_id AND m.tenant_id = l.tenant_id
         WHERE l.tenant_id = :t AND l.debit > 0""", t=env["tenant_id"])}
    assert debits[sold["card"].invoice_number] == debits[sold["bank"].invoice_number] == named
    assert debits[sold["cash"].invoice_number] != named


async def test_the_cash_flow_counts_each_way_without_the_books():
    env = await _shop(accounting=False)
    await _bill(env, Payment("card", **_into(env, "card")), price="70")
    await _bill(env, Payment("cash"), price="50", record=uuid.uuid4())
    async with _client() as c:
        r = await c.get("/reports/cash-flow", params={"from_date": today().isoformat(), "to_date": today().isoformat()}, headers=env["h"]["admin"])
    assert {k: D(str(v)) for k, v in r.json()["sales_by_method"].items()} == {"card": 70, "cash": 50}


@pytest.mark.parametrize("method", ["transfer", "visa", "كارت"])
def test_a_way_nobody_knows_is_not_a_payment(method):
    with pytest.raises(ValueError):
        Payment(method)
