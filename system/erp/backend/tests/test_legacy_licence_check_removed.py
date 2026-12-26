"""The licence check from before Ed25519 licences is gone (SYSTEM-REVIEW R17, after keys per
purpose): the public POST /platform/verify-license verified keys signed with SECRET_KEY itself.
Every licence is an Ed25519 key now (app/platform/licensing/keys.py)."""
import importlib

import pytest
from httpx import ASGITransport, AsyncClient

from main import app


async def test_the_legacy_licence_route_is_gone():
    # A bearer header skips the CSRF check, which would answer 403 before routing either way.
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        r = await c.post("/platform/verify-license", headers={"Authorization": "Bearer not-a-session"},
                         json={"license_key": "x", "hardware_fingerprint": None})
        assert r.status_code == 404, r.text
        r = await c.get("/platform/verify-license")
        assert r.status_code == 404, r.text


def test_the_legacy_licence_module_is_gone():
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("app.platform.licensing.services.licensing")
    # The Ed25519 licences stay.
    importlib.import_module("app.platform.licensing.keys")
    importlib.import_module("app.platform.licensing.services.licences")
