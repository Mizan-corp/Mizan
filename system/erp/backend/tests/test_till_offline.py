"""Selling without a connection: what the till keeps (GET /pos/offline), and that a sale made at the
prices of its last sync is taken at them. Nothing else about prices is trusted (SAL-1)."""
import os
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import text

from app.activities.general.modules.inventory.models.product import Product
from app.activities.general.modules.pos import offline
from app.db.base import AsyncSessionLocal
from app.platform.tenancy import clock
from app.platform.tenancy.context import current_tenant_id
from tests.test_ready_sales_pos import _body, _client, _env, _setting, _sql

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def _sync(c, env, who="cashier", wh="wh") -> dict:
    r = await c.get("/pos/offline", params={"warehouse_id": str(env[wh])}, headers=env["h"][who])
    assert r.status_code == 200, r.text
    return r.json()


def _offer(cat: dict) -> dict:
    p = cat["products"][0]
    return {"at": cat["at"], "retail": p["retail_price"], "wholesale": p["wholesale_price"], "sig": p["offer_sig"]}


def _offline_sale(env, offer: dict | None, price="100", **kw) -> dict:
    body = _body(env, price=price, local_id=str(uuid.uuid4()), **kw)
    body["items"][0]["offer"] = offer
    return body


async def test_the_till_gets_its_branchs_products_with_stock_codes_and_no_costs():
    env = await _env(stock=Decimal("7.5"))
    await _sql(env, "INSERT INTO product_barcodes (id, tenant_id, product_id, barcode, is_primary) VALUES (:i, :t, :p, '622999', false)",
               i=uuid.uuid4(), t=env["tid"], p=env["product"])
    async with _client() as c:
        cat = await _sync(c, env)
        p = cat["products"][0]
        assert (p["id"], p["retail_price"], p["wholesale_price"], Decimal(p["current_qty"])) \
            == (str(env["product"]), "100.00", "85.00", Decimal("7.5"))
        assert p["barcodes"] == ["622999"] and p["tracked"] is True and not {"cost_price", "avg_cost"} & set(p)
        assert cat["stock_checked"] is True
        await _setting(env, "inventory", prevent_negative_stock=False)
        assert (await _sync(c, env))["stock_checked"] is False
        # Another branch's stock is not this cashier's to read.
        r = await c.get("/pos/offline", params={"warehouse_id": str(env["wh3"])}, headers=env["h"]["cashier"])
        assert r.status_code == 403


async def test_expired_and_held_packs_are_said_apart_from_what_can_be_sold():
    """A pharmacy's till counted expired packs as available, and only the sale's refusal said otherwise."""
    env = await _env(stock=Decimal("12"))
    async with AsyncSessionLocal() as s:
        await s.execute(text("UPDATE tenants SET sector = 'pharmacy' WHERE id = :t"), {"t": env["tid"]})
        await s.commit()
    await _sql(env, "INSERT INTO product_barcodes (id, tenant_id, product_id, barcode, is_primary) VALUES (:i, :t, :p, '622998', false)",
               i=uuid.uuid4(), t=env["tid"], p=env["product"])
    today = clock.today()
    for batch, expiry, qty, status in (("LAST-DAY", today, 8, "active"), ("EXPIRED", today - timedelta(days=1), 3, "active"),
                                       ("HELD", today + timedelta(days=90), 1, "quarantined")):
        await _sql(env, "INSERT INTO batches_lots (id, tenant_id, product_id, warehouse_id, batch_number, expiry_date, qty, status) "
                        "VALUES (:i, :t, :p, :w, :b, :e, :q, :s)", i=uuid.uuid4(), t=env["tid"], p=env["product"], w=env["wh"],
                   b=batch, e=expiry, q=qty, s=status)
    h, here = env["h"]["cashier"], {"warehouse_id": str(env["wh"])}

    def said(p: dict, stock) -> tuple:
        return Decimal(stock), Decimal(p["expired_qty"]), Decimal(p["held_qty"])

    async with _client() as c:
        kept = (await _sync(c, env))["products"][0]
        assert said(kept, kept["current_qty"]) == (8, 3, 1)
        listed = (await c.get("/products", params={**here, "for_sale": "true"}, headers=h)).json()["items"][0]
        assert said(listed, listed["current_qty"]) == (8, 3, 1)
        scanned = (await c.get("/pos/scan/622998", params=here, headers=h)).json()
        assert said(scanned["product"], scanned["available"]) == (8, 3, 1)
        # The products page goes on showing what is on the shelf.
        shelf = (await c.get("/products", params=here, headers=h)).json()["items"][0]
        assert Decimal(shelf["current_qty"]) == 12 and "expired_qty" not in shelf
        refused = await c.post("/sales", json=_body(env, qty="13"), headers=h)
        assert refused.status_code == 400 and "(المتاح 8، و3 صلاحيتها منتهية، و1 محجوزة)" in refused.json()["detail"], refused.text
        refused = await c.post("/sales", json=_body(env, qty="9"), headers=h)
        assert refused.status_code == 409 and "(المتاح 8، و3 صلاحيتها منتهية، و1 محجوزة). الناقص 1" in refused.json()["detail"], refused.text
        # Selling below the stock may be allowed: never from these packs, so the device refuses it for everyone too.
        await _setting(env, "inventory", prevent_negative_stock=False)
        for qty in ("9", "13"):
            assert (await c.post("/sales", json=_body(env, qty=qty), headers=h)).status_code == 409
        # Nor what is in no batch, counted or not; a service has none to be in.
        ids = {"stocked": uuid.uuid4(), "service": uuid.uuid4()}
        async with AsyncSessionLocal() as s:
            s.add_all(Product(id=pid, tenant_id=env["tid"], name=kind, kind=kind, retail_price=Decimal("100")) for kind, pid in ids.items())
            await s.commit()
        cat = await _sync(c, env)
        assert cat["stock_checked"] is True
        assert {p["name"]: (p["tracked"], Decimal(p["current_qty"])) for p in cat["products"] if p["name"] in ids} \
            == {"stocked": (True, 0), "service": (False, 0)}
        for kind, answer in (("stocked", 409), ("service", 200)):
            r = await c.post("/sales", json=_body({**env, "product": ids[kind]}), headers=h)
            assert r.status_code == answer, r.text
        assert (await c.post("/sales", json=_body(env, qty="8"), headers=h)).status_code == 200
        kept = next(p for p in (await _sync(c, env))["products"] if p["id"] == str(env["product"]))
        assert said(kept, kept["current_qty"]) == (0, 3, 1)


async def test_a_sale_made_at_the_last_syncs_price_is_taken_after_the_price_changed():
    env = await _env()
    async with _client() as c:
        offer = _offer(await _sync(c, env))
        await _sql(env, "UPDATE products SET retail_price = 120, wholesale_price = 95 WHERE id = :p", p=env["product"])
        h = env["h"]["cashier"]
        assert (await c.post("/sales", json=_offline_sale(env, None), headers=h)).status_code == 400
        ok = await c.post("/sales", json=_offline_sale(env, offer), headers=h)
        assert ok.status_code == 200 and Decimal(ok.json()["net_total"]) == Decimal("100"), ok.text
        whole = await c.post("/sales", json=_offline_sale(env, offer, price="85", sale_mode="wholesale"), headers=h)
        assert whole.status_code == 200, whole.text
        # Today's price is always right, offer or not.
        assert (await c.post("/sales", json=_offline_sale(env, offer, price="120"), headers=h)).status_code == 200


async def test_an_offer_proves_only_the_price_the_server_gave():
    """Fails if any part of the offer isn't covered by the signature."""
    env, other = await _env(), await _env()
    async with _client() as c:
        offer, foreign = _offer(await _sync(c, env)), _offer(await _sync(c, other))
        h = env["h"]["cashier"]
        for bad in ({**offer, "retail": "50"}, {**offer, "at": (datetime.now(UTC) + timedelta(days=1)).isoformat()},
                    {**offer, "sig": "x"}, {**foreign, "retail": "50"}):
            assert (await c.post("/sales", json=_offline_sale(env, bad, price="50"), headers=h)).status_code == 400, bad
        # A right offer at another price, and the wholesale price in a retail sale.
        assert (await c.post("/sales", json=_offline_sale(env, offer, price="50"), headers=h)).status_code == 400
        assert (await c.post("/sales", json=_offline_sale(env, offer, price="85"), headers=h)).status_code == 400
        assert (await c.post("/sales", json=_offline_sale(env, {**offer, "at": "yesterday"}), headers=h)).status_code == 422
        # Another workspace's offer, and one too old, once the price has changed.
        await _sql(env, "UPDATE products SET retail_price = 120 WHERE id = :p", p=env["product"])
        assert (await c.post("/sales", json=_offline_sale(env, foreign), headers=h)).status_code == 400
        old = (datetime.now(UTC) - timedelta(days=offline.OFFER_DAYS, minutes=1)).isoformat(timespec="seconds")
        current_tenant_id.set(env["tid"])
        stale = {**offer, "at": old, "sig": offline._sign(env["product"], Decimal("100"), Decimal("85"), old)}
        current_tenant_id.set(None)
        # The shop did give that price: the cashier is told that it changed since and what to do, in both languages.
        late = await c.post("/sales", json=_offline_sale(env, stale), headers=h)
        assert late.status_code == 400 and "بعد البيعة: كان 100.00 وبقى 120.00" in late.json()["detail"], late.text
        assert "it was 100.00 and is now 120.00" in late.json()["detail_en"]
        # A price someone typed isn't one that changed.
        for typed in (_offline_sale(env, stale, price="50"), _offline_sale(env, None, price="100")):
            r = await c.post("/sales", json=typed, headers=h)
            assert r.status_code == 400 and "البيع بسعر آخر" in r.json()["detail"] and "detail_en" not in r.json(), r.text
        # What it tells them to ask for does send the invoice, at its own price: the setting, and the permission.
        await _setting(env, "pos", allow_price_override=True)
        assert (await c.post("/sales", json=_offline_sale(env, stale), headers=h)).status_code == 400
        await _sql(env, """UPDATE sys_roles SET grants = grants || '["sales:override_price"]'::jsonb
                           WHERE id = (SELECT active_role_id FROM users WHERE id = :u)""", u=env["cashier"])
        sent = await c.post("/sales", json=_offline_sale(env, stale), headers=h)
        assert sent.status_code == 200 and Decimal(sent.json()["net_total"]) == Decimal("100"), sent.text


def test_the_refusals_name_the_setting_as_the_settings_do():
    """They sent people to «السماح بتعديل سعر البيع يدوياً», which no screen has."""
    import inspect
    import json
    from pathlib import Path

    from app.activities.general.modules import pos
    from app.activities.general.modules.sales.services import checks

    pages = json.loads((Path(pos.__path__[0]) / "settings.json").read_text())
    (it,) = [s for section in pages["sections"] for s in section.get("settings", []) if s["key"] == "allow_price_override"]
    told = checks.PriceChanged("شاي", Decimal("100"), Decimal("120"))
    assert f"«{it['label']}»" in told.detail and f"“{it['label_en']}”" in told.en
    assert f"«{it['label']}» في إعدادات {pages['pages'][0]['title']}" in inspect.getsource(checks.check_prices)


async def test_a_lost_answer_never_sells_twice_even_after_the_shift_closed():
    """The first request was recorded and its answer lost; the till sends the sale again later, when the
    shift it was sold in is closed and another is open. It is the same sale, in its own shift."""
    env = await _env()
    async with _client() as c:
        h = env["h"]["cashier"]
        body = _offline_sale(env, None, shift_id=str(env["shift"]))
        first = (await c.post("/sales", json=body, headers=h)).json()
        assert (await c.post(f"/shifts/{env['shift']}/close", json={"closing_balance": "1100"}, headers=h)).status_code == 200
        again = await c.post("/sales", json=body, headers=h)
        assert again.status_code == 200 and again.json()["id"] == first["id"], again.text
        now = (await c.post("/shifts/open", json={"warehouse_id": str(env["wh"]), "initial_amount": "0"}, headers=h)).json()
        third = await c.post("/sales", json={**body, "shift_id": now["id"]}, headers=h)
        assert third.json()["id"] == first["id"] and third.json()["shift_id"] == str(env["shift"])
        # A sale that never arrived goes into the shift open now; into the closed one it is refused.
        late = _offline_sale(env, None, shift_id=str(env["shift"]))
        assert (await c.post("/sales", json=late, headers=h)).status_code == 400
        sent = await c.post("/sales", json={**late, "shift_id": now["id"]}, headers=h)
        assert sent.status_code == 200 and sent.json()["shift_id"] == now["id"], sent.text
    assert len(await _sql(env, "SELECT 1 FROM sales WHERE tenant_id = :t", t=env["tid"])) == 2
