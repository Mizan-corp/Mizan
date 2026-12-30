"""The look's settings page: the system's colours and font, and the sign-in page beside them, all saved together. A
shop keeps the theme and the font it wears until it chooses another, and the sign-in page says and shows what was saved."""
import base64
import io
import os

import pytest

from app.platform.tenancy.context import current_tenant_id
from tests.test_hr_ready import _client, _headers, _workspace

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")


@pytest.fixture(autouse=True)
async def cleanup_db_connections():
    from app.db.base import engine
    await engine.dispose()
    yield
    await engine.dispose()
    current_tenant_id.set(None)


def _picture() -> str:
    from PIL import Image

    out = io.BytesIO()
    Image.new("RGB", (40, 30), "#336699").save(out, "PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode()


async def _shop(role="admin", palette=None):
    from app.db.base import AsyncSessionLocal
    from app.platform.tenancy.models import Tenant

    ws = await _workspace()
    async with AsyncSessionLocal() as s:
        tenant = await s.get(Tenant, ws["tid"])
        ws["slug"] = tenant.slug
        if palette:
            tenant.palette = palette
            await s.commit()
    h, c = _headers(ws, role), _client()

    async def page() -> dict:
        got = (await c.get("/settings/pages", headers=h)).json()
        return got["values"] | {"now": got["now"].get("look")}

    async def save(**values):
        named = {("themes." if k in ("theme", "font") else "settings.") + k: v for k, v in values.items()}
        return await c.put("/settings/values", headers=h, json={"values": named})

    async def sign_in() -> dict:
        return (await c.get(f"/tenants/resolve/{ws['slug']}")).json()

    return ws, h, c, page, save, sign_in


async def test_mizans_colours_change_the_colours_and_nothing_else():
    ws, h, c, page, save, sign_in = await _shop()
    async with c:
        fresh = await page()
        assert (fresh["themes.theme"], fresh["themes.font"]) == ("mizan", "mizan")
        before = (await c.get("/themes/current", headers=h)).json()
        assert (await save(theme="cobalt")).status_code == 200
        after = (await c.get("/themes/current", headers=h)).json()
        assert after["colors"]["light"]["primary"] != before["colors"]["light"]["primary"]
        assert (after["fonts"], after.get("radius")) == (before["fonts"], before.get("radius"))
        now = await page()
        assert (now["themes.theme"], now["themes.font"]) == ("cobalt", "mizan")
        assert now["now"]["en"] == "Cobalt"
        # The font alone, then back to Mizan's: the colours stay.
        assert (await save(font="Cairo")).status_code == 200
        worn = (await c.get("/themes/current", headers=h)).json()
        assert worn["fonts"]["body"] == "Cairo" and worn["colors"] == after["colors"]
        assert (await save(font="mizan")).status_code == 200
        assert (await c.get("/themes/current", headers=h)).json()["fonts"] == before["fonts"]
        # The sign-in page wears them too, before anyone signs in.
        there = await sign_in()
        assert there["theme"]["colors"] == after["colors"]
        assert there["login_config"]["primary_color"].startswith("#") and len(there["login_config"]["primary_color"]) == 7
        assert (await save(theme="nope")).status_code == 422
        assert (await page())["themes.theme"] == "cobalt"


async def test_a_shop_on_another_theme_keeps_it_and_its_font_until_it_changes():
    ws, h, c, page, save, sign_in = await _shop(palette={"name": "monokai"})
    async with c:
        before = (await c.get("/themes/current", headers=h)).json()
        assert (await save(login_title="أهلًا بيكم")).status_code == 200  # another setting of the same page
        assert (await c.get("/themes/current", headers=h)).json() == before
        assert (await page())["themes.theme"] == "monokai"
        assert (await save(theme="mizan", font="mizan")).status_code == 200
        assert (await c.get("/themes/current", headers=h)).json()["id"] == "mizan"


async def test_the_sign_in_page_shows_what_was_saved():
    ws, h, c, page, save, sign_in = await _shop()
    async with c:
        saved = await save(login_look="card", login_cover_url=_picture(), login_title="أهلًا بيكم", login_subtitle="فرع المعادي",
                           login_support_contact="كلّم منى", login_show_powered_by=False)
        assert saved.status_code == 200, saved.text
        told = (await sign_in())["login_config"]
        assert (told["look"], told["login_title"], told["login_subtitle"], told["support_contact"], told["show_powered_by"]) == (
            "card", "أهلًا بيكم", "فرع المعادي", "كلّم منى", False)
        assert told["cover_url"] and not told["cover_url"].startswith("data:")
        assert (await page())["settings.login_cover_url"] == told["cover_url"]
        # Taken away, it is gone; a file that isn't a picture is refused under its own field, and nothing else is saved.
        assert (await save(login_cover_url="")).status_code == 200
        assert not (await sign_in())["login_config"]["cover_url"]
        wrong = await save(login_title="تاني", login_cover_url="data:image/png;base64," + base64.b64encode(b"not a picture").decode())
        assert wrong.status_code == 422 and list(wrong.json()["problems"]) == ["settings.login_cover_url"]
        assert (await sign_in())["login_config"]["login_title"] == "أهلًا بيكم"


async def test_who_may_not_change_the_look_neither_sees_nor_saves_it():
    ws, h, c, page, save, sign_in = await _shop(role="cashier")
    async with c:
        assert not {"themes.theme", "settings.login_look"} & set(await page())
        assert (await save(theme="cobalt")).status_code == 403
        assert (await sign_in())["theme"]["id"] == "mizan"
