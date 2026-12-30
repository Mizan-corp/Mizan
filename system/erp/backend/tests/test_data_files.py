"""The workspace's data as Excel files (platform/exports): every row of it, for whoever runs the workspace alone."""
import io
import uuid
import zipfile

import openpyxl
import pytest
from sqlalchemy import text

from app.db.base import AsyncSessionLocal
from app.framework import sheets
from app.platform.exports import files
from tests.test_excel_downloads import _parties, _sheet
from tests.test_reporting import _auth, _client, _scenario, _sql, cleanup_db_connections, pytestmark  # noqa: F401


async def test_every_file_is_there_with_all_of_its_rows(monkeypatch):
    monkeypatch.setattr(files, "AT_A_TIME", 2)
    env = await _scenario()
    await _parties(env)
    other = await _scenario()
    await _sql(env, "UPDATE tenants SET active_modules = '[\"core\", \"inventory\", \"pos\", \"sales\", \"contacts\", \"finance\", \"purchases\"]' WHERE id = :t", t=env["tenant_id"])
    admin = _auth(env["cashier_id"], env["tenant_id"])
    async with _client() as c:
        listed = {f["id"]: f for f in (await c.get("/exports/files", headers=admin)).json()}
        assert {"customers", "products", "stock", "invoices", "invoice-items", "suppliers", "purchases", "expenses"} <= set(listed)
        assert listed["customers"]["name"] == "العملاء" and listed["customers"]["name_en"] == "Customers"
        for file_id, file in listed.items():
            assert len(_sheet(await c.get(f"/exports/files/{file_id}", headers=admin))) == file["rows"], file_id
        customers = _sheet(await c.get("/exports/files/customers", headers=admin))
        assert {"=1+1", "موقوف خالص"} <= {r["الاسم"].value for r in customers}  # stopped ones too, and no formula
        assert all(r["الاسم"].data_type == "s" for r in customers)
        stock = _sheet(await c.get("/exports/files/stock", headers=admin))
        assert {r["الفرع"].value for r in stock} >= {"فرع المعادي"} and all(r["سعر التكلفة"].value == 60 for r in stock)

        whole = zipfile.ZipFile(io.BytesIO((await c.get("/exports/everything", headers=admin)).content))
        assert sorted(whole.namelist()) == sorted(f"{f['name']}.xlsx" for f in listed.values())
        assert openpyxl.load_workbook(io.BytesIO(whole.read("العملاء.xlsx"))).active.max_row == listed["customers"]["rows"] + 1
        english = zipfile.ZipFile(io.BytesIO((await c.get("/exports/everything", params={"lang": "en"}, headers=admin)).content))
        assert "Customers.xlsx" in english.namelist()

        theirs = {f["id"]: f["rows"] for f in (await c.get("/exports/files", headers=_auth(other["cashier_id"], other["tenant_id"]))).json()}
        assert theirs["customers"] == listed["customers"]["rows"] - 5
    kept = await _sql(env, "SELECT entity_type || '.' || action_type FROM audit_log WHERE tenant_id = :t AND entity_type = 'data'", t=env["tenant_id"])
    assert len(kept) == len(listed) + 4 and {k[0] for k in kept} == {"data.download"}


async def test_only_who_runs_the_workspace_takes_its_data():
    env = await _scenario()
    async with _client() as c:
        for who in ("cashier", "clerk"):
            h = _auth(env["users"][who], env["tenant_id"])
            for path in ("/exports/files", "/exports/files/customers", "/exports/everything"):
                assert (await c.get(path, headers=h)).status_code == 403, (who, path)
        assert (await c.get("/exports/files/nothing", headers=_auth(env["cashier_id"], env["tenant_id"]))).status_code == 404


async def test_a_module_that_is_off_keeps_its_file_while_it_has_rows():
    env = await _scenario()
    admin = _auth(env["cashier_id"], env["tenant_id"])

    async def ids(active: list[str]) -> set[str]:
        async with AsyncSessionLocal() as s:
            return {f.id for f, _ in await files.listed(s, active)}

    assert {"invoices", "expenses"} <= await ids([]) and "employees" not in await ids([])
    assert "employees" in await ids(["hr"])
    async with _client() as c:
        assert (await c.get("/exports/files", headers=admin)).status_code == 200


async def test_every_file_can_be_read():
    """Each module's query runs, and each column has an Arabic title."""
    env = await _scenario()
    async with AsyncSessionLocal() as s:
        for module, file in files.by_module():
            result = await s.execute(text(f"{file.sql} ORDER BY {file.by}"), {"tid": env["tenant_id"]})
            untitled = [k for k in result.keys() if k != "extra" and k not in sheets.TITLES]
            assert not untitled, (module, file.id, untitled)
            assert (await s.execute(text(f"SELECT count(*) FROM ({file.sql}) f"), {"tid": uuid.uuid4()})).scalar() == 0
    assert len({f.id for _, f in files.by_module()}) == len(files.by_module())


async def test_a_list_longer_than_a_sheet_goes_on_in_another(monkeypatch):
    monkeypatch.setattr(sheets, "SHEET_ROWS", 2)
    book = openpyxl.load_workbook(io.BytesIO(await sheets.to_excel([{"name": f"صنف {i}"} for i in range(5)], "الأصناف")))
    assert [(ws.title, ws.max_row) for ws in book] == [("الأصناف", 3), ("الأصناف 2", 3), ("الأصناف 3", 2)]


@pytest.mark.parametrize("rows, keys", [([], ["name", "phone"]), ([{"name": "=1+1", "phone": None}], None)])
async def test_a_file_has_its_titles_also_when_it_is_empty(rows, keys):
    ws = openpyxl.load_workbook(io.BytesIO(await sheets.to_excel(rows, "العملاء", keys))).active
    assert [c.value for c in ws[1]] == ["الاسم", "الهاتف"] and ws.sheet_view.rightToLeft and ws.freeze_panes == "A2"
    assert ws.column_dimensions["A"].width == 20 and ws.max_row == len(rows) + 1
