"""Deleting a clinic's data deletes its scans and signatures too, and never one without the other."""
import shutil

from app.activities.healthcare.modules.clinic.switching import NOT_IN_THE_COPY
from app.db.base import AsyncSessionLocal
from app.framework import composition, files
from app.platform.tenancy.activity_change import ActivityChange, apply
from app.platform.tenancy.context import bind_tenant
from app.platform.tenancy.models import Tenant
from tests.test_clinic_consents import SIGNATURE, private_dir  # noqa: F401
from tests.test_clinic_imaging import JPEG
from tests.test_clinic_patient_access import _book, _client, _env, _patient, _sql, cleanup_db_connections, pytestmark  # noqa: F401

DELETE = {"confirm": "مسح"}


async def _clinic(c) -> dict:
    """A clinic with a patient who has two scans and a signed consent."""
    env = await _env()
    await _sql("UPDATE tenants SET sector = 'healthcare' WHERE id = :t", t=env["tenant_id"])
    pid = await _patient(c, env, "منى حسن")
    await _book(c, env, pid, "doc_a")
    for _ in range(2):
        r = await c.post(f"/clinic/patients/{pid}/images", files={"file": ("scan.jpg", JPEG, "image/jpeg")}, data={"modality": "XR"}, headers=env["h"]["doc_a"])
        assert r.status_code == 200, r.text
    r = await c.post(f"/clinic/patients/{pid}/consents", headers=env["h"]["doc_a"], json={
        "kind": "surgery", "title": "عملية", "body": "أوافق على العملية بعد شرح مخاطرها.", "signer_name": "منى حسن", "signer_relation": "self", "signature_png": SIGNATURE})
    assert r.status_code == 200, r.text
    return env


async def _off(env) -> None:
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        await composition.turn_off(s, await s.get(Tenant, env["tenant_id"]), "clinic", None)
        await s.commit()


async def _rows(env) -> dict[str, int]:
    tables = ("clinic_patients", "clinic_images", "clinic_consent_forms", "workspace_files")
    return {t: (await _sql(f"SELECT count(*) FROM {t} WHERE tenant_id = :t", t=env["tenant_id"]))[0][0] for t in tables}


ALL = {"clinic_patients": 1, "clinic_images": 2, "clinic_consent_forms": 1, "workspace_files": 3}


def _of(private_dir, env) -> list:  # noqa: F811
    return sorted(p for p in (private_dir / "t" / env["tenant_id"]).rglob("*") if p.is_file())


async def test_its_files_go_with_its_records_and_nobody_elses(private_dir):  # noqa: F811
    async with _client() as c:
        env, other = await _clinic(c), await _clinic(c)
        h = env["h"]["manager"]
        await _off(env)
        async with AsyncSessionLocal() as s:  # another module's private file, and one whose upload was never recorded
            await bind_tenant(s, env["tenant_id"])
            await files.store_private(s, b"paper", kind="another_kind", filename="a.pdf", content_type="application/pdf", owner_id="x")
            await s.commit()
        scan, lost, *_ = (private_dir / "t" / env["tenant_id"] / "clinic_image").iterdir()
        shutil.copy(scan, scan.with_name("never-recorded.jpg"))
        lost.unlink()  # gone from the disk before anybody asked

        [left] = (await c.get("/modules/left", headers=h)).json()
        assert left["not_in_the_copy"] == dict(zip(("ar", "en"), NOT_IN_THE_COPY))
        r = await c.post("/modules/left/clinic/delete", json=DELETE, headers=h)
        assert r.status_code == 200, r.text
        assert [(x["deleted"], x["not_in_the_copy"]) for x in r.json()] == [(True, None)]
    assert [p.parent.name for p in _of(private_dir, env)] == ["another_kind"]
    assert await _rows(env) == {**dict.fromkeys(ALL, 0), "workspace_files": 1}
    assert await _rows(other) == ALL and len(_of(private_dir, other)) == 3


async def test_a_file_that_cant_be_deleted_keeps_all_of_it_and_it_is_done_again(private_dir, monkeypatch):  # noqa: F811
    def refuse(path, *_, **__):
        raise PermissionError(13, "in use", path)

    async with _client() as c:
        env = await _clinic(c)
        h, there = env["h"]["manager"], _of(private_dir, env)
        await _off(env)
        with monkeypatch.context() as m:
            m.setattr(files.shutil, "rmtree", refuse)
            r = await c.post("/modules/left/clinic/delete", json=DELETE, headers=h)
        assert r.status_code == 409 and "ما اتمسحتش" in r.json()["detail"] and "Try again" in r.json()["detail_en"]
        assert await _rows(env) == ALL and _of(private_dir, env) == there
        assert not await _sql("SELECT 1 FROM audit_log WHERE tenant_id = :t AND action_type = 'data_deleted'", t=env["tenant_id"]), "it didn't happen"
        [left] = (await c.get("/modules/left", headers=h)).json()
        assert (left["deleted"], left["records"][0]["many"]) == (False, 1)
        assert (await c.post("/modules/left/clinic/delete", json=DELETE, headers=h)).status_code == 200
    assert await _rows(env) == dict.fromkeys(ALL, 0) and _of(private_dir, env) == []


async def test_a_change_of_activity_that_deletes_its_data_deletes_them_too(private_dir):  # noqa: F811
    async with _client() as c:
        env = await _clinic(c)
    async with AsyncSessionLocal() as s:
        change = ActivityChange(tenant_id=env["tenant_id"], from_activity="healthcare", to_activity="retail", data_mode="delete", status="requested")
        await apply(s, change, await s.get(Tenant, env["tenant_id"]), None)
    assert await _rows(env) == dict.fromkeys(ALL, 0) and _of(private_dir, env) == []
