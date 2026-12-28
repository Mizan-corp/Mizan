"""Barcode labels (inventory/services/labels.py), against the database: the page is printed to a PDF, drawn
as a 203 dpi label printer draws it, and read by a scanner's library (zxing-cpp)."""
import json
import os
import uuid
from decimal import Decimal

import pypdfium2
import pytest
import zxingcpp

from app.activities.general.modules.inventory.models.product import Product, ProductBarcode
from app.activities.general.modules.inventory.services.labels import SIZES
from app.db.base import AsyncSessionLocal
from app.models.registry import load_all_models
from app.platform.auth.models.user import User
from app.platform.auth.security import hash_password
from app.platform.tenancy.context import current_tenant_id, install_tenancy_events
from app.platform.tenancy.models import Tenant
from tests.conftest import give_roles
from tests.test_reporting import _auth, _client, _sql

load_all_models()
install_tenancy_events()

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
EAN = "6221001234563"


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


async def _shop() -> dict:
    t = uuid.uuid4()
    current_tenant_id.set(None)
    env = {"tenant_id": t}
    async with AsyncSessionLocal() as s:
        s.add(Tenant(id=t, name="وريا", slug=f"lbl-{t.hex[:8]}", status="active", active_modules=["inventory", "pos", "purchases"]))
        await s.flush()
        for name, perms in {"keeper": ["inventory"], "buyer": ["purchases"], "cashier": ["pos"]}.items():
            user = User(id=uuid.uuid4(), tenant_id=t, username=f"{name}_{t.hex[:8]}", full_name=name, role="cashier",
                        password_hash=hash_password("Pass12345!"), permissions=perms, is_active=True)
            s.add(user)
            env[name] = user.id
        for key, more in {"mouse": {"barcode": EAN, "name_en": "Logitech M90 mouse"}, "bare": {}, "extra": {}, "long": {"barcode": "SUPPLIER-CODE-000042"},
                          "stopped": {"is_active": False}}.items():
            p = Product(id=uuid.uuid4(), tenant_id=t, name={"mouse": "ماوس لوجيتك M90 سلك USB"}.get(key, f"صنف {key} <b>"),
                        retail_price=Decimal("265.50"), **{"is_active": True, **more})
            s.add(p)
            env[key] = p.id
        await s.flush()
        s.add(ProductBarcode(tenant_id=t, product_id=env["extra"], barcode="EXTRA-1"))
        await give_roles(s)
        await s.commit()
    current_tenant_id.set(t)
    return env


async def _print(c, env, who, items, accept="*/*", **params):
    headers = _auth(env[who], env["tenant_id"])
    token = (await c.post("/auth/print-token", json={}, headers=headers)).json()["token"]
    items = ",".join(f"{env[k]}:{n}" for k, n in items.items())
    return await c.get("/inventory/labels/print", params={"items": items, "token": token, "size": "38x25", **params}, headers={"accept": accept})


async def _printed(html: str) -> list[tuple[tuple[float, float], list[str]]]:
    """((width, height) in mm, what a scanner reads) of each printed page."""
    from app.platform.printing.routes import html_to_pdf

    out = []
    with pypdfium2.PdfDocument(await html_to_pdf(html)) as pdf:
        for page in pdf:
            image = page.render(scale=203 / 72, grayscale=True, draw_annots=False).to_pil()
            mm = tuple(round(x * 25.4 / 72, 1) for x in page.get_size())
            out.append((mm, [found.text for found in zxingcpp.read_barcodes(image)]))
    return out


async def test_the_printed_label_scans_on_every_size():
    env = await _shop()
    async with _client() as c:
        for key, size in SIZES.items():
            for lang in ("ar", "en"):
                r = await _print(c, env, "keeper", {"mouse": 2, "extra": 1}, size=key, lang=lang)
                assert r.status_code == 200, (key, r.text[:300])
                pages = await _printed(r.text)
                if size.sheet:
                    assert [p[0] for p in pages] == [(210.0, 297.0)], key
                    assert sorted(pages[0][1]) == [EAN, EAN, "EXTRA-1"], (key, lang)
                else:
                    assert pages == [((float(size.width), float(size.height)), [code]) for code in (EAN, EAN, "EXTRA-1")], (key, lang)


async def test_what_the_label_says():
    env = await _shop()
    async with _client() as c:
        ar = (await _print(c, env, "keeper", {"mouse": 1})).text
        assert "ماوس لوجيتك M90 سلك USB" in ar and "265.50 ج.م" in ar and ">وريا<" in ar and EAN in ar
        en = (await _print(c, env, "keeper", {"mouse": 1}, lang="en", price="false", shop="false")).text
        assert "Logitech M90 mouse" in en and "EGP" not in en and "265" not in en and "وريا" not in en
        assert "صنف extra &lt;b&gt;" in (await _print(c, env, "keeper", {"extra": 1}, lang="en")).text
        # What a customer pays: with prices kept before VAT, the label adds it.
        for key, value in {"vat_registered": "true", "prices_include_vat": "false", "store_name": "وريا ستور"}.items():
            await _sql(env, "INSERT INTO store_settings (tenant_id, key, value) VALUES (:t, :k, :v)", t=env["tenant_id"], k=key, v=value)
        taxed = (await _print(c, env, "keeper", {"mouse": 1})).text
        assert "302.67 ج.م" in taxed and ">وريا ستور<" in taxed


async def test_a_part_used_sheet_starts_where_asked_and_a_long_run_goes_on():
    env = await _shop()
    async with _client() as c:
        r = await _print(c, env, "keeper", {"mouse": 66}, size="a4-65", start=65)
        pages = await _printed(r.text)
        assert [len(found) for _, found in pages] == [1, 65]
        assert (await _print(c, env, "keeper", {"mouse": 1}, size="a4-24", start=25)).status_code == 422


async def test_a_product_without_a_barcode_gets_one_that_the_till_finds():
    env, other = await _shop(), await _shop()
    keeper = _auth(env["keeper"], env["tenant_id"])
    async with _client() as c:
        ids = [str(env[k]) for k in ("bare", "mouse", "extra")]
        info = (await c.post("/inventory/labels/products", json={"product_ids": ids}, headers=keeper)).json()["items"]
        assert [(i["barcode"], "38x25" in i["sizes"]) for i in info] == [(None, False), (EAN, True), ("EXTRA-1", True)]
        assert (await _print(c, env, "keeper", {"bare": 1})).status_code == 422, "nothing to print yet"

        r = (await c.post("/inventory/labels/barcodes", json={"product_ids": ids}, headers=keeper)).json()
        code = r["items"][0]["barcode"]
        assert r["given"] == 1 and len(code) == 10 and code.isdigit() and code[0] != "0"
        assert [i["barcode"] for i in r["items"][1:]] == [EAN, "EXTRA-1"], "those that had one keep it"
        assert set(r["items"][0]["sizes"]) == set(SIZES), "it fits every label"
        assert (await c.post("/inventory/labels/barcodes", json={"product_ids": ids}, headers=keeper)).json()["given"] == 0

        [(_, found)] = await _printed((await _print(c, env, "keeper", {"bare": 1})).text)
        scanned = await c.get(f"/pos/scan/{found[0]}", headers=_auth(env["cashier"], env["tenant_id"]))
        assert scanned.json()["product"]["id"] == str(env["bare"]) and scanned.json()["scale"] is None
        [(details,)] = await _sql(env, "SELECT details FROM audit_log WHERE tenant_id = :t AND action_type = 'barcode_add'", t=env["tenant_id"])
        assert json.loads(details) == {"barcode": code}
        # Another shop can neither see nor label them.
        theirs = _auth(other["keeper"], other["tenant_id"])
        assert (await c.post("/inventory/labels/products", json={"product_ids": ids}, headers=theirs)).json() == {"items": []}
        assert (await c.post("/inventory/labels/barcodes", json={"product_ids": ids}, headers=theirs)).status_code == 404
        assert (await _print(c, {**other, "mouse": env["mouse"]}, "keeper", {"mouse": 1})).status_code == 404


async def test_a_new_number_is_never_one_a_product_has(monkeypatch):
    from app.activities.general.modules.inventory.services import labels

    env = await _shop()
    await _sql(env, "UPDATE products SET barcode = '1000000005' WHERE id = :i AND tenant_id = :t", i=env["stopped"], t=env["tenant_id"])
    await _sql(env, "UPDATE product_barcodes SET barcode = '1000000006' WHERE tenant_id = :t", t=env["tenant_id"])
    drawn = iter([5, 6, 7])
    monkeypatch.setattr(labels.secrets, "randbelow", lambda _: next(drawn))
    async with _client() as c:
        r = await c.post("/inventory/labels/barcodes", json={"product_ids": [str(env["bare"])]}, headers=_auth(env["buyer"], env["tenant_id"]))
        assert r.json()["items"][0]["barcode"] == "1000000007"


async def test_what_is_refused():
    env = await _shop()
    async with _client() as c:
        cashier = _auth(env["cashier"], env["tenant_id"])
        for path in ("products", "barcodes"):
            assert (await c.post(f"/inventory/labels/{path}", json={"product_ids": [str(env["mouse"])]}, headers=cashier)).status_code == 403
        assert (await _print(c, env, "cashier", {"mouse": 1})).status_code == 403
        assert (await _print(c, env, "buyer", {"mouse": 1})).status_code == 200
        assert (await _print(c, env, "keeper", {"stopped": 1})).status_code == 404
        # The dialog of a receipt that holds a product stopped since still opens, without it.
        r = await c.post("/inventory/labels/products", json={"product_ids": [str(env["stopped"]), str(env["mouse"])]}, headers=_auth(env["buyer"], env["tenant_id"]))
        assert [i["id"] for i in r.json()["items"]] == [str(env["mouse"])]
        # Too long for the label: said, with which, never bars too fine to scan.
        r = await _print(c, env, "keeper", {"long": 1}, accept="text/html")
        assert r.status_code == 422 and "صنف long" in r.text and r.headers["content-type"].startswith("text/html")
        for bad in ({"mouse": 0}, {"mouse": 2001}):
            assert (await _print(c, env, "keeper", bad)).status_code == 422, bad
        assert (await _print(c, env, "keeper", {"mouse": 1}, size="10x10")).status_code == 422


def test_the_screen_offers_the_sizes_the_server_prints():
    import re
    from pathlib import Path

    screen = (Path(__file__).resolve().parents[2] / "frontend/src/activities/general/modules/inventory/components/LabelsDialog.tsx").read_text(encoding="utf-8")
    rolls = re.findall(r'"(\d+x\d+)"', re.search(r"const ROLLS = \[(.*?)\]", screen).group(1))
    sheets = {k: int(n) for k, n in re.findall(r'"(a4-\d+)": \{ size: "[^"]+", count: (\d+) \}', screen)}
    assert set(rolls) | set(sheets) == set(SIZES) and all(SIZES[k].per_sheet == n for k, n in sheets.items())
