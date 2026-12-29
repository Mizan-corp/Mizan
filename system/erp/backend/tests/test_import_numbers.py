"""Numbers typed as text in an imported sheet: "0,500" is half a kilo, and a column with "1,500", which is 1500 or 1.5,
is asked about once, with examples from the sheet. Until it is answered nothing is imported."""
from decimal import Decimal

from tests.test_import_usability import cleanup_db_connections, post, xlsx  # noqa: F401
from tests.test_ready_finance import _client, _sql, _ws, pytestmark  # noqa: F401

HEADERS = ["الاسم", "السعر", "التكلفة", "الرصيد الافتتاحي"]
ROWS = [["بن سادة", "1,250.50", "0,500", "0,500"], ["بن محوج", "1,300", "33٬5", "1,500"], ["ورق", 90, "12", "٢٬٢٥٠"],
        ["سكر", "", "", "1,500"], ["ملح", "20", "", 1500]]


async def _written(env) -> dict:
    rows = await _sql(env, """SELECT p.name, p.retail_price, p.cost_price, COALESCE((SELECT sum(qty) FROM stock_movements m WHERE m.product_id = p.id), 0) AS stock
        FROM products p WHERE p.tenant_id = :t""", t=env["tenant_id"])
    return {name: tuple(figures) for name, *figures in rows}


async def test_a_column_that_can_be_read_two_ways_is_asked_about_once_and_never_guessed():
    env = await _ws()
    h = env["h"]["admin"]
    content = xlsx(HEADERS, ROWS)
    async with _client() as c:
        async def send(step, **settings):
            r = await post(c, f"/products/import/{step}", content, h, settings)
            assert r.status_code == 200, r.text
            return r.json()

        seen = await send("preview")
        # The price says for itself that its comma groups thousands, and the cost that its comma opens the decimals.
        (asked,) = seen["numbers"]
        assert asked["label"].startswith("الرصيد الافتتاحي") and (asked["count"], asked["answer"]) == (3, None)
        assert asked["examples"] == [{"line": 3, "text": "1,500", "dot": "1500", "comma": "1.5"},
                                     {"line": 4, "text": "٢٬٢٥٠", "dot": "2250", "comma": "2.25"}]
        assert not seen["problems"]
        for mode in ("all", "valid"):
            refused = await send("run", mode=mode)
            assert refused["committed"] is False and "«1,500»" in refused["problems"][0]["message"], mode
        assert (await send("run", mode="valid", numbers={asked["key"]: "maybe"}))["committed"] is False
        assert not {row[0] for row in ROWS} & set(await _written(env))

        answered = await send("preview", numbers={asked["key"]: "comma"})
        assert answered["numbers"] == [{**asked, "answer": "comma"}] and answered["counts"]["errors"] == 0
        assert [r["values"]["stock"] for r in answered["sample"]] == ["0.5", "1.5", "2.25", "1.5", "1500"]
        done = await send("run", mode="all", numbers={asked["key"]: "comma"})
        assert done["committed"], done["problems"] + done["issues"]
    D = Decimal
    written = await _written(env)
    assert {row[0]: written[row[0]] for row in ROWS} == {"بن سادة": (D("1250.50"), D("0.50"), D("0.5")), "بن محوج": (D("1300"), D("33.50"), D("1.5")),
                                   "ورق": (D("90"), D("12"), D("2.25")), "سكر": (D("0"), D("0"), D("1.5")), "ملح": (D("20"), D("0"), D("1500"))}


async def test_a_balance_is_asked_about_too_and_read_as_thousands_when_told():
    env = await _ws(accounting=True)
    h = env["h"]["admin"]
    content = xlsx(["الاسم", "الهاتف", "الرصيد الافتتاحي"], [["منى سالم", "01012345678", "1,500"], ["ياسر فؤاد", "01012345679", "750"]])
    async with _client() as c:
        (asked,) = (await post(c, "/customers/import/preview", content, h)).json()["numbers"]
        done = (await post(c, "/customers/import/run", content, h, {"numbers": {asked["key"]: "dot"}})).json()
        assert done["committed"], done
    rows = await _sql(env, "SELECT name, balance FROM customers WHERE tenant_id = :t AND phone IS NOT NULL", t=env["tenant_id"])
    assert dict(tuple(r) for r in rows) == {"منى سالم": Decimal("1500"), "ياسر فؤاد": Decimal("750")}
