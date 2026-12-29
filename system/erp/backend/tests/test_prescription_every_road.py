"""A pharmacy sells a prescription medicine only with its prescription, on every road that ends in an invoice (QA,
29 December 2026: a website order sold Tramadol, and the register of controlled medicines stayed empty).

The roads: the till, a sale made without a connection and sent later, another module's sale (`record_sale`: a repair, a
visit), a quotation, a draft, and a website order. The first three can carry a prescription; the others have nowhere to
write one, so they are refused and the till sells it."""
import json
import uuid

import pytest
from fastapi import HTTPException

from app.activities.general.modules.sales.services.record import Line, Payment, Source, record_sale
from app.db.base import AsyncSessionLocal
from app.platform.auth.models.user import User
from app.platform.tenancy.context import bind_tenant
from tests.test_order_is_a_sale import _sql
from tests.test_reporting import _client
from tests.test_site_order_ledger import _move, _order, _shop, cleanup_db_connections, pytestmark  # noqa: F401

PRESCRIPTION = {"doctor_name": "د. سمير", "patient_name": "منى أحمد", "patient_national_id": "29001011234567", "doctor_license": "12345"}
CONTROLLED = {"requires_prescription": True, "is_controlled": True}


async def _pharmacy(**extra) -> dict:
    """A pharmacy whose 114-pound product is a medicine."""
    env = await _shop()
    await _sql(env, "UPDATE tenants SET sector = 'pharmacy', active_modules = active_modules || '[\"pharmacy\", \"storefront\"]' WHERE id = :t",
               t=env["tenant_id"])
    await _sql(env, "UPDATE products SET extra = CAST(:e AS jsonb) WHERE id = :p AND tenant_id = :t", e=json.dumps(extra or CONTROLLED),
               p=env["product_id"], t=env["tenant_id"])
    async with _client() as c:
        r = await c.post("/shifts/open", headers=env["h"], json={"warehouse_id": str(env["warehouse_id"]), "initial_amount": "0"})
    assert r.status_code == 200, r.text
    return env


def _sold(env) -> dict:
    return {"warehouse_id": str(env["warehouse_id"]), "items": [{"product_id": str(env["product_id"]), "qty": "1", "unit_price": "114"}]}


async def _till(env, extra):
    async with _client() as c:
        r = await c.post("/sales", headers=env["h"], json={**_sold(env), "extra": extra})
    return r.status_code, r.json()


async def _offline(env, extra):
    async with _client() as c:
        kept = (await c.get("/pos/offline", params={"warehouse_id": str(env["warehouse_id"])}, headers=env["h"])).json()
        p = next(x for x in kept["products"] if x["id"] == str(env["product_id"]))
        body = {**_sold(env), "extra": extra, "local_id": str(uuid.uuid4()), "sold_offline_at": kept["at"]}
        body["items"][0]["offer"] = {"at": kept["at"], "retail": p["retail_price"], "wholesale": p["wholesale_price"], "sig": p["offer_sig"]}
        r = await c.post("/sales", headers=env["h"], json=body)
    return r.status_code, r.json()


async def _module(env, extra):
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        owner = (await _sql(env, "SELECT id FROM users WHERE tenant_id = :t AND username LIKE 'own_%'", t=env["tenant_id"]))[0]["id"]
        try:
            await record_sale(s, user=await s.get(User, owner), branch=env["warehouse_id"], source=Source("repairs", uuid.uuid4()),
                              request=uuid.uuid4(), lines=[Line(env["product_id"], 1, 114)], payments=[Payment("cash")], extra=extra)
        except HTTPException as refused:
            return refused.status_code, {"detail": refused.detail}
        await s.commit()
    return 200, {}


async def _left(env) -> dict:
    """What a sale leaves behind: live invoices, stock taken by a sale, prescriptions, and the controlled register."""
    [row] = await _sql(env, """
        SELECT (SELECT count(*) FROM sales WHERE tenant_id = :t AND status = 'confirmed') AS invoices,
               (SELECT count(*) FROM stock_movements WHERE tenant_id = :t AND ref_type = 'sale') AS moves,
               (SELECT count(*) FROM pharmacy_prescriptions WHERE tenant_id = :t) AS prescriptions,
               (SELECT count(*) FROM pharmacy_controlled_logs WHERE tenant_id = :t) AS register""", t=env["tenant_id"])
    return dict(row)


NOTHING = {"invoices": 0, "moves": 0, "prescriptions": 0, "register": 0}


@pytest.mark.parametrize("road", [_till, _offline, _module])
async def test_it_asks_for_the_prescription_and_writes_the_register(road):
    env = await _pharmacy()
    status, body = await road(env, {})
    assert status == 422 and "أدوية مراقبة" in body["detail"] and "الرقم القومي للمريض" in body["detail"], body
    assert await _left(env) == NOTHING

    status, body = await road(env, PRESCRIPTION)
    assert status == 200, body
    assert await _left(env) == {"invoices": 1, "moves": 1, "prescriptions": 1, "register": 1}
    [entry] = await _sql(env, "SELECT patient_name, patient_national_id, prescriber_doctor, quantity FROM pharmacy_controlled_logs WHERE tenant_id = :t",
                         t=env["tenant_id"])
    assert tuple(entry.values()) == ("منى أحمد", "29001011234567", "د. سمير", 1)


@pytest.mark.parametrize("written, confirm", [
    ("/sales/quotations", ("POST", "confirm-quotation", {"destination": "drawer"})), ("/sales/draft", ("PUT", "confirm", None))])
async def test_a_quotation_or_a_draft_is_refused_and_sends_you_to_the_till(written, confirm):
    env = await _pharmacy(requires_prescription=True)
    method, path, body = confirm
    async with _client() as c:
        doc = await c.post(written, headers=env["h"], json=_sold(env))
        assert doc.status_code == 200, doc.text
        r = await c.request(method, f"/sales/{doc.json()['id']}/{path}", headers=env["h"], json=body)
    assert r.status_code == 422 and "أدوية تُصرف بروشتة" in r.json()["detail"] and "نقطة البيع" in r.json()["detail"], r.text
    assert await _left(env) == NOTHING


async def test_a_website_order_is_refused_until_the_medicine_is_sold_at_the_till():
    env = await _pharmacy()
    oid = await _order(env)
    await _move(env, oid, "confirmed")
    refused = await _move(env, oid, "completed", expect=422)
    assert "ORD-202612-" in refused["detail"] and "نقطة البيع بالروشتة" in refused["detail"]
    assert await _left(env) == NOTHING
    [order] = await _sql(env, "SELECT status FROM storefront_orders WHERE id = :o AND tenant_id = :t", o=oid, t=env["tenant_id"])
    assert order["status"] == "confirmed"

    assert (await _till(env, PRESCRIPTION))[0] == 200
    await _move(env, oid, "cancelled")
    assert (await _left(env))["register"] == 1


async def test_an_order_without_medicines_completes_as_before():
    env = await _pharmacy(strength="500")
    oid = await _order(env)
    await _move(env, oid, "confirmed")
    await _move(env, oid, "completed")
    assert await _left(env) == {**NOTHING, "invoices": 1}


async def test_the_old_shop_address_neither_lists_nor_orders_them():
    env = await _pharmacy(requires_prescription=True)
    [shop] = await _sql(env, "SELECT slug FROM tenants WHERE id = :t", t=env["tenant_id"])
    order = {"customer_name": "منى", "customer_phone": "01001234567", "delivery_type": "pickup",
             "items": [{"product_id": str(env["product_id"]), "quantity": 1}]}
    async with _client() as c:
        async def listed():
            r = await c.get(f"/storefront/{shop['slug']}/products")
            assert r.status_code == 200, r.text
            return str(env["product_id"]) in r.text

        assert await listed()
        r = await c.post(f"/storefront/{shop['slug']}/checkout", json=order)
        assert r.status_code == 400 and "بروشتة" in r.json()["detail"], r.text
        await _sql(env, "UPDATE products SET extra = CAST(:e AS jsonb) WHERE id = :p AND tenant_id = :t", e=json.dumps(CONTROLLED),
                   p=env["product_id"], t=env["tenant_id"])
        assert not await listed()
        assert (await c.post(f"/storefront/{shop['slug']}/checkout", json=order)).status_code == 400
    assert await _sql(env, "SELECT id FROM storefront_orders WHERE tenant_id = :t", t=env["tenant_id"]) == []
