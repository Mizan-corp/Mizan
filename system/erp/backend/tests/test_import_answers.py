"""The import's routes name the fields they answer (platform/imports/schemas.py). A field forgotten there
would vanish from the answer without an error, so each answer is compared with what the importer returned."""
import json

import pytest
from fastapi.encoders import jsonable_encoder

from app.platform.imports import engine
from tests.test_import_undo import XLSX, cleanup_db_connections, xlsx  # noqa: F401
from tests.test_ready_finance import _client, _ws, pytestmark  # noqa: F401

FILES = {
    "/products/import": (["الاسم", "السعر", "التصنيف", "التكلفة", "الرصيد الافتتاحي"], ["شاي", "45", "مشروبات", "30", "5"], ["", "x", "", "", ""]),
    "/customers/import": (["الاسم", "الهاتف", "الرصيد الافتتاحي"], ["عميل جديد", "01012345678", "150"], ["", "01012345679", "abc"]),
    "/suppliers/import": (["الاسم", "الهاتف", "الرصيد الافتتاحي"], ["مورد جديد", "01012345670", "900"], ["", "01012345671", "abc"]),
}


@pytest.mark.parametrize("path", FILES)
async def test_no_field_of_an_import_is_lost_on_the_way(path, monkeypatch):
    env = await _ws(accounting=True)
    h = env["h"]["admin"]
    said = {}
    for name in ("preview", "run", "history", "batch_state", "undo"):
        def keep(name=name, real=getattr(engine, name)):
            async def call(*args, **kw):
                said["answer"] = await real(*args, **kw)
                return said["answer"]
            return call
        monkeypatch.setattr(engine, name, keep())

    def same(r) -> dict:
        assert r.status_code == 200, r.text
        assert r.json() == jsonable_encoder(said["answer"])
        return r.json()

    headers, good, bad = FILES[path]
    async with _client() as c:
        async def send(step, rows, **settings):
            return same(await c.post(f"{path}/{step}", files={"file": ("list.xlsx", xlsx(headers, rows), XLSX)},
                                     data={"settings": json.dumps({**settings, "options": {"create_categories": True}})}, headers=h))

        # A limit the customers' importer fills in by itself, and answers among its options.
        assert (await c.post("/modules/contacts/settings", json={"settings": {"default_credit_limit": 500}}, headers=h)).status_code == 200
        seen = await send("preview", [good, bad])
        assert seen["sample"] and seen["issues"] and seen["error_file"], seen["issues"]
        assert (await send("run", [good, bad], mode="all"))["committed"] is False
        done = await send("run", [good, bad], mode="valid")
        assert done["committed"] and done["batch_id"]
        assert same(await c.get(f"{path}/history", headers=h))[0]["can_undo"]
        same(await c.get(f"{path}/history/{done['batch_id']}", headers=h))
        assert same(await c.post(f"{path}/history/{done['batch_id']}/undo", headers=h))["removed"]
        r = await c.get(f"{path}/template", headers=h)
        assert r.status_code == 200 and r.headers["content-type"] == XLSX
