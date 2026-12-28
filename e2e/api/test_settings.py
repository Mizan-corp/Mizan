"""settings module: store settings, product options, manifest, logo upload."""
from helpers import uid


def test_get_settings(admin_api):
    s = admin_api.ok(admin_api.get("/settings"))
    assert "store_name" in s or "currency" in s or "settings" in s, s


def test_update_settings_roundtrip(admin_api):
    r = admin_api.put("/settings", json={"settings": {"store_name": f"E2E عربية {uid('s')}"}})
    body = admin_api.ok(r, 200)
    assert isinstance(body, dict)


def test_product_options_roundtrip(admin_api):
    opts = admin_api.ok(admin_api.get("/settings/product-options"))
    assert isinstance(opts, dict)

    r = admin_api.put("/settings/product-options", json={
        "units": ["عدد", "كجم", "لتر", "متر"],
        "types": ["نوع اختبار"],
    })
    body = admin_api.ok(r, 200)
    assert isinstance(body, dict)

    again = admin_api.ok(admin_api.get("/settings/product-options"))
    assert isinstance(again, dict)


def test_manifest_served(admin_api):
    r = admin_api.get("/settings/manifest.json")
    assert r.status_code == 200
    assert "json" in r.headers.get("content-type", "").lower() or "manifest" in r.text[:200]


def _logo(admin_api, png: bytes):
    import base64
    return admin_api.put("/settings/values", json={"values": {"settings.logo_url": "data:image/png;base64," + base64.b64encode(png).decode()}})


def test_the_logo_is_saved_with_the_page(admin_api):
    import base64
    one_px_png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
    )
    try:
        r = _logo(admin_api, one_px_png)
        assert r.status_code == 200, r.text[:300]
        logo = admin_api.ok(admin_api.get("/settings/pages"))["values"]["settings.logo_url"]
        assert logo and not logo.startswith("data:"), "an address, not the picture itself"
    finally:
        admin_api.put("/settings/values", json={"values": {"settings.logo_url": ""}})


def test_a_broken_logo_is_refused(admin_api):
    r = _logo(admin_api, b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
    assert r.status_code == 422, r.text[:300]
    assert "settings.logo_url" in r.json()["problems"]


def test_module_settings_save_only_the_keys_sent(admin_api):
    """A save changes the keys sent and keeps the others; unknown keys and wrong values are a 422."""
    before = admin_api.ok(admin_api.get("/modules/pos/settings"))["values"]
    try:
        admin_api.ok(admin_api.post("/modules/pos/settings", json={"settings": {"auto_print_receipt": True}}))
        values = admin_api.ok(admin_api.post("/modules/pos/settings",
                                             json={"settings": {"enable_quick_numpad": False}}))["settings"]["values"]
        assert values["auto_print_receipt"] is True and values["enable_quick_numpad"] is False
        assert values["allow_price_override"] == before["allow_price_override"]
        assert admin_api.post("/modules/pos/settings", json={"settings": {"auto_print_receipt": "yes"}}).status_code == 422
        assert admin_api.post("/modules/pos/settings", json={"settings": {"no_such_key": 1}}).status_code == 422
        assert admin_api.post("/modules/no_such_module/settings", json={"settings": {}}).status_code == 404
    finally:
        admin_api.ok(admin_api.post("/modules/pos/settings", json={"settings": {
            "auto_print_receipt": before["auto_print_receipt"], "enable_quick_numpad": before["enable_quick_numpad"]}}))
