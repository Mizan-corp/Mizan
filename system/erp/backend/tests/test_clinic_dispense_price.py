"""A medicine is dispensed at its product's price, and never at a made-up one.

It used to be charged 45 whenever it had no price or wasn't a product at all."""
import pytest

from tests.test_clinic_patient_access import (  # noqa: F401
    _client, _env, _medicine, _patient, _rx, _sql, cleanup_db_connections, pytestmark,
)


async def _prescribed(c, env) -> tuple[str, str]:
    pid = await _patient(c, env, "منى")
    rx = await c.post("/clinic/prescriptions", json=_rx(pid), headers=env["h"]["manager"])
    assert rx.status_code == 200, rx.text
    return pid, rx.json()["id"]


async def _charges(c, env, pid) -> list:
    r = await c.get("/clinic/invoices", params={"patient_id": pid}, headers=env["h"]["manager"])
    assert r.status_code == 200, r.text
    items = r.json()["items"] if isinstance(r.json(), dict) else r.json()
    return [i["total"] for i in items if any("صرف أدوية" in x["description"] for x in i["charges"])]


async def test_it_is_charged_the_products_price():
    env = await _env()
    await _medicine(env, price="30.50")
    async with _client() as c:
        pid, rx = await _prescribed(c, env)
        r = await c.post(f"/clinic/prescriptions/{rx}/dispense", json={"quantity": 2}, headers=env["h"]["pharmacist"])
        assert r.status_code == 200, r.text
        assert await _charges(c, env, pid) == [61.0]


@pytest.mark.parametrize("listed, said", [(True, "لسه من غير سعر"), (False, "مش متسجل في المنتجات")])
async def test_with_no_price_it_is_refused_and_still_waits(listed, said):
    env = await _env()
    if listed:
        await _medicine(env, price="0")
    async with _client() as c:
        pid, rx = await _prescribed(c, env)
        url = f"/clinic/prescriptions/{rx}/dispense"
        r = await c.post(url, json={}, headers=env["h"]["pharmacist"])
        assert r.status_code == 400 and said in r.json()["detail"] and "«Paracetamol»" in r.json()["detail"]
        assert "حط له سعر" in (await c.post(url, json={}, headers=env["h"]["manager"])).json()["detail"]
        assert await _charges(c, env, pid) == []
        assert (await _sql("SELECT status FROM clinic_prescriptions WHERE id = :i", i=rx))[0].status == "pending"
        # Priced since: the same prescription is dispensed.
        if listed:
            await _sql("UPDATE products SET retail_price = 20 WHERE tenant_id = :t", t=env["tenant_id"])
        else:
            await _medicine(env, price="20")
        assert (await c.post(url, json={}, headers=env["h"]["pharmacist"])).status_code == 200
        assert await _charges(c, env, pid) == [20.0]
