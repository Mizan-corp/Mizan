"""Whatever is written as a patient's allergy warns, unless it is exactly one of the known ways to say "none".

«لا توجد حساسية إلا البنسلين» was read as no allergy, because it has «لا توجد» in it, and penicillin was prescribed with no warning."""
import pytest

from app.activities.healthcare.modules.healthcare_clinic.allergies import NONE, allergy, clashes
from tests.test_clinic_patient_access import (  # noqa: F401
    _client, _env, _patient, _rx, _sql, cleanup_db_connections, pytestmark,
)


@pytest.mark.parametrize("written, medicine", [
    ("لا توجد حساسية إلا البنسلين", "بنسلين 500 مجم"),
    ("مفيش غير البنسلين", "بنسلين 500 مجم"),
    ("none except penicillin", "Penicillin V 500mg"),
    ("بنسلين", "البنسلين"),
    ("penicillin", "Amoxicillin/Penicillin"),
])
async def test_an_exception_after_none_still_warns(written, medicine):
    env = await _env()
    async with _client() as c:
        pid = await _patient(c, env, "منى")
        await _sql("UPDATE clinic_patients SET allergies = :a WHERE id = :p", a=written, p=pid)
        rx = {**_rx(pid), "medication_name": medicine}
        refused = await c.post("/clinic/prescriptions", json=rx, headers=env["h"]["manager"])
        said = refused.json()
        assert refused.status_code == 400 and said["code"] == "allergy"
        assert f"«{written}»" in said["detail"] and f"“{written}”" in said["detail_en"]
        assert "التجاوز" not in said["detail"]  # the window has no way past it: it never sends the doctor to one
        assert await _sql("SELECT 1 FROM clinic_prescriptions WHERE patient_id = :p", p=pid) == []
        kept = await c.post("/clinic/prescriptions", json={**rx, "allergy_override": True}, headers=env["h"]["manager"])
        assert kept.status_code == 200, kept.text


async def test_a_patient_nobody_asked_is_not_one_without_allergies():
    env = await _env()
    async with _client() as c:
        pid = await _patient(c, env, "منى")
        await _sql("UPDATE clinic_patients SET allergies = '' WHERE id = :p", p=pid)
        assert (await c.post("/clinic/prescriptions", json=_rx(pid), headers=env["h"]["manager"])).status_code == 200
        assert (await c.get(f"/clinic/patients/{pid}", headers=env["h"]["manager"])).json()["allergies"] == ""


def test_only_a_known_none_said_alone_is_none():
    assert [said for said in NONE if allergy(said) or allergy(f" {said.upper()}. ")] == []
    assert [allergy(said) for said in ("", None, "  ")] == ["", "", ""]
    for said in ("لا توجد حساسية من البنسلين", "لا أعرف", "N/A", "؟", "no aspirin", "none except penicillin"):
        assert allergy(said) == said  # in doubt, it is an allergy
    assert not clashes("لا توجد", "لا توجد") and not clashes("بنسلين", "باراسيتامول 500 مجم")
