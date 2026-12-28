"""A sale that the valid batches can't cover (pharmacy batches): the refusal says how much is missing."""
import os
import uuid
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.activities.pharmacy.modules.batches.service import take
from app.db.base import AsyncSessionLocal
from app.platform.tenancy.context import bind_tenant
from tests.test_print_receipt import cleanup_db_connections  # noqa: F401
from tests.test_reporting import _scenario

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.mark.parametrize("qty, said", [("10.000", "10"), ("200", "200"), ("2.500", "2.5")])
async def test_what_is_missing_is_a_plain_number(qty, said):
    env = await _scenario()
    leaving = SimpleNamespace(id=uuid.uuid4(), movement_type="sale", qty=Decimal(qty), product_id=env["product_id"], warehouse_id=env["warehouse2_id"])
    async with AsyncSessionLocal() as s:
        await bind_tenant(s, env["tenant_id"])
        with pytest.raises(HTTPException) as refused:
            await take(s, leaving)
    assert refused.value.status_code == 409 and refused.value.detail.endswith(f"الناقص {said}")
