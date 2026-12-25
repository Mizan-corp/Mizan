"""Role screens (ADR-006 phase 5). The designer was removed in step 8d; the owner's field editor
(removed in 8f) is back in Settings › Fields behind `settings` (ERP-GAPS G4)."""

def _screen_ids(api) -> set[str]:
    return {s["id"] for s in api.ok(api.get("/settings/screens"))["screens"]}


def test_screens_follow_the_acting_role(admin_api, cashier_api):
    admin = admin_api.ok(admin_api.get("/settings/screens"))
    cashier = cashier_api.ok(cashier_api.get("/settings/screens"))
    assert admin["menu"] and cashier["menu"]
    admin_ids, cashier_ids = _screen_ids(admin_api), _screen_ids(cashier_api)
    assert {"core.users", "core.settings"} <= admin_ids
    assert not {"core.users", "core.settings"} & cashier_ids
    assert cashier_ids < admin_ids
    # The menu only lists screens the role may open.
    in_menu = {i["id"] for g in cashier["menu"] for i in g["items"]}
    assert in_menu <= cashier_ids
    assert {w["id"] for w in admin["dashboard"]} >= {"reporting.sales_today", "pos.shift_status"}


def test_the_designer_is_gone_and_fields_need_settings(admin_api, cashier_api):
    # The designer was removed in step 8d: layouts are authored by developers and in Studio.
    for path in ("/settings/designer", "/settings/designer/shell"):
        assert admin_api.get(path).status_code in (404, 405), path
    records = {r["record"] for r in admin_api.ok(admin_api.get("/settings/fields"))["records"]}
    assert {"product", "customer"} <= records
    assert cashier_api.get("/settings/fields").status_code == 403
    assert admin_api.put("/settings/fields/product/no_such_field", json={"label": "x"}).status_code == 404
