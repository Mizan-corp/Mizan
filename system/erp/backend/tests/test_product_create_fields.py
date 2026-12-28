"""What the new-product form sends is what is stored: «يتتبع المخزون» was accepted and dropped."""
import os

import pytest
from httpx import ASGITransport, AsyncClient

from app.activities.general.modules.inventory.schemas.product import ProductCreate, ProductUpdate
from main import app
from tests.test_empty_start import _new, made  # noqa: F401  (the fixture cleans up)


def test_a_field_that_can_be_edited_can_be_given_when_adding():
    """The API ignores a field its schema doesn't name, so one missing here is lost without a word."""
    only_on_edit = {f for f in ProductUpdate.model_fields if f.startswith("clear_")} | {"is_active"}  # a new product is active
    assert set(ProductUpdate.model_fields) - only_on_edit <= set(ProductCreate.model_fields)


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
async def test_a_new_product_keeps_its_stock_switch(made):  # noqa: F811
    _, h = await _new(made)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        async def add(name, **more):
            r = await c.post("/products", headers=h, json={"name": name, "retail_price": "15", **more})
            return r.status_code, (await c.get(f"/products/{r.json()['id']}", headers=h)).json() if r.status_code < 300 else None

        code, tracked = await add("كراسة", stock_status="tracked")
        assert code == 200 and tracked["stock_status"] == "tracked"
        # Not said, or a service: not counted, so a shop that never enters stock can still sell it.
        assert (await add("قلم"))[1]["stock_status"] == "untracked"
        assert (await add("تصوير", stock_status="untracked"))[1]["stock_status"] == "untracked"
        assert (await add("خطأ", stock_status="maybe"))[0] == 422
