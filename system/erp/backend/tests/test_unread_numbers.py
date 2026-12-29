"""An amount the server can't read is refused in words a shop understands.

Production, 29 December: «120,5» in an expense was saved as 1,205 by the screen (#743), and an amount that did
reach the server as it was typed answered pydantic's «Input should be a valid decimal».
"""
import os
import re

import pytest

from app.db.base import engine
from app.platform.tenancy.context import current_tenant_id
from main import app
from tests.route_sweep import Builder, classify, operations
from tests.test_route_security_sweep import _call, _client, _user, _workspace

ARABIC = re.compile("[\u0600-\u06ff]")


def _amounts(builder: Builder, schema: dict) -> list[str]:
    """The fields of a body that take an amount: a number, or digits as text (how a Decimal is declared)."""
    found = []
    for name, field in builder._resolve(schema).get("properties", {}).items():
        kinds = [builder._resolve(o) for o in field.get("anyOf", [field])]
        if any(k.get("type") == "number" for k in kinds):
            found.append(name)
    return found


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")
async def test_no_address_takes_or_mumbles_about_a_comma_amount():
    await engine.dispose()
    tid = await _workspace()
    admin = await _user(tid, "admin")
    builder, wrong, asked = Builder(app.openapi()), [], 0
    async with _client() as c:
        for method, route in operations(app):
            if classify(route) != "signed_in":
                continue
            op = builder.spec["paths"].get(route.path_format, {}).get(method.lower(), {})
            body = op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema", {})
            for name in _amounts(builder, body):
                req = builder.build(method, route)
                req["json"] = {**(req["json"] or {}), name: "10,5"}
                r = await _call(c, method, req, admin)
                if r is not None and r.status_code == 409 and "catalog is disabled" in r.text:
                    continue  # closed in a new workspace, before it reads anything
                asked += 1
                said = [e for e in r.json()["detail"] if e["loc"][-1] == name] if r is not None and r.status_code == 422 \
                    and isinstance(r.json()["detail"], list) else []
                if not said or not all(ARABIC.search(e["msg"]) and e.get("msg_en") for e in said):
                    wrong.append(f"{method} {route.path} {name}: {r.status_code if r is not None else 'timeout'} {r.text[:120] if r is not None else ''}")
    current_tenant_id.set(None)
    await engine.dispose()
    assert asked > 60, asked
    assert not wrong, "\n".join(wrong)
