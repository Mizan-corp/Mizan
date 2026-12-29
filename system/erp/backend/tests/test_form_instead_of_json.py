"""A body sent as a form, to an address that takes JSON, is refused clearly.

It arrives as bytes, and the refusal used to send back what it was given: bytes can't be written as JSON, so every such address, the
sign-in included, answered 500. The answer says nothing of what was sent: it may be a password."""
import os

import pytest

from app.db.base import engine
from app.platform.tenancy.context import current_tenant_id
from main import app
from tests.route_sweep import Builder, operations
from tests.test_route_security_sweep import _client, _user, _workspace

FORM = {"content-type": "application/x-www-form-urlencoded"}
pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")


async def test_a_form_is_refused_everywhere_and_not_repeated():
    await engine.dispose()
    admin = await _user(await _workspace(), "admin")
    builder, wrong, refused = Builder(app.openapi()), [], 0
    async with _client() as c:
        r = await c.post("/auth/login", content=b"username=mona&password=Secret-9%FF", headers=FORM)
        assert r.status_code == 422 and "Secret" not in r.text, r.text
        for method, route in operations(app):
            body = builder.spec["paths"].get(route.path_format, {}).get(method.lower(), {}).get("requestBody", {})
            if "application/json" not in body.get("content", {}):
                continue
            req = builder.build(method, route)
            r = await c.request(method, req["url"], params=req["params"], content=b"a=1&password=Secret-9", headers={**admin, **FORM})
            current_tenant_id.set(None)
            refused += r.status_code == 422
            if r.status_code >= 500 or "Secret" in r.text:
                wrong.append(f"{method} {route.path}: {r.status_code} {r.text[:120]}")
    await engine.dispose()
    assert not wrong, "\n".join(wrong)
    assert refused > 200, refused
