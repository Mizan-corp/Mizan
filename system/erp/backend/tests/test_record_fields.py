"""One typed field system (ERP-GAPS G4, PLAN E1-04): the type list, the `sensitive` and `public`
flags, the records the site and service modules keep, expression indexes for searchable fields,
the owner's field editor in Settings, and sensitive values masked in lists for a role without the
`privacy` permission (SYSTEM-REVIEW R19), and in every file."""
import io
import os
import re
import uuid

import openpyxl
import pytest
from fastapi import HTTPException

import main  # noqa: F401  (loads every model)
from app.db.migrations import MIGRATIONS
from app.framework import fields as F
from app.framework import manifest, variants

NEEDS_DB = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="needs the database")


def _field(kind: str, **kw) -> dict:
    return {"key": "f", "label": "حقل", "type": kind, **kw}


# ── Types ──────────────────────────────────────────────────────────────────────────────────────

def test_numbers_and_money_are_exact_strings():
    assert F._coerce(_field("number"), "16") == "16"
    assert F._coerce(_field("number"), 0.1) == "0.1"
    assert F._coerce(_field("number"), "2.50") == "2.5"
    assert F._coerce(_field("money"), "1250") == "1250.00"
    assert F._coerce(_field("money"), "19.9") == "19.90"
    for bad in ("1.234", "abc", True, "1e20", float("nan")):
        with pytest.raises(HTTPException):
            F._coerce(_field("money"), bad)


def test_text_choices_dates_and_flags():
    assert F._coerce(_field("long_text"), "س" * 5000) == "س" * 4000
    assert F._coerce(_field("text"), " IMEI ") == "IMEI"
    with pytest.raises(HTTPException):
        F._coerce(_field("text"), {"a": 1})
    assert F._coerce(_field("bool"), "true") is True
    assert F._coerce(_field("boolean"), False) is False  # the name used before
    assert F._coerce(_field("date"), "2026-12-25T10:00") == "2026-12-25"
    opts = [{"value": "charger", "label": "شاحن", "label_en": "Charger"}, "bag", "box"]
    assert F._coerce(_field("choice", options=opts), "charger") == "charger"
    assert F._coerce(_field("select", options=["a", "b"]), "b") == "b"  # the name used before
    assert F._coerce(_field("multi_choice", options=opts), ["box", "charger", "box"]) == ["charger", "box"]
    for kind, bad in (("choice", "cable"), ("multi_choice", "box"), ("multi_choice", ["cable"])):
        with pytest.raises(HTTPException):
            F._coerce(_field(kind, options=opts), bad)


def test_references_and_structured_values():
    rid = uuid.uuid4()
    assert F._coerce(_field("reference", ref="customer"), str(rid)) == str(rid)
    with pytest.raises(HTTPException):
        F._coerce(_field("reference", ref="customer"), "12")
    teeth = {"type": "object", "additionalProperties": {
        "type": "object", "required": ["state"], "additionalProperties": False,
        "properties": {"state": {"enum": ["healthy", "needs_work", "in_progress", "completed"]},
                       "remaining_visits": {"type": "integer", "minimum": 0}}}}
    chart = {"11": {"state": "healthy"}, "36": {"state": "needs_work", "remaining_visits": 2}}
    assert F._coerce(_field("structured", schema=teeth), chart) == chart
    for bad in ({"11": {"state": "gone"}}, {"11": {}}, {"11": {"state": "healthy", "x": 1}},
                {"36": {"state": "needs_work", "remaining_visits": -1}}, ["not", "an", "object"]):
        with pytest.raises(HTTPException):
            F._coerce(_field("structured", schema=teeth), bad)


def test_fields_read_with_their_type_and_flags():
    f = F._normalized({"key": "pw", "type": "select", "options": ["a"], "sensitive": True, "public": True})
    assert (f["type"], f["sensitive"], f["public"], f["required"], f["hidden"]) == ("choice", True, False, False, False)


def test_the_package_checker_takes_the_same_types():
    assert set(manifest.VARIANT_FIELD_TYPES) == set(F.TYPES) | set(F.ALIASES)


# ── Records and indexes ────────────────────────────────────────────────────────────────────────

def test_the_new_records_are_declared():
    for record in ("repair_ticket", "appointment", "service_request", "website_order", "site_customer"):
        assert record in F.RECORDS and record in F.RECORD_LABELS


def test_variant_fields_are_typed_and_searchable_ones_indexed():
    """Every field a variant declares has a known type and record, a sensitive one is never
    public, and a searchable one has its expression index in a migration."""
    sql = "\n".join(s for _, s in MIGRATIONS)
    for module_id, vs in variants.all_variants().items():
        for variant_id, v in vs.items():
            for record, items in (v.get("fields") or {}).items():
                for field in items:
                    if isinstance(field, str):
                        continue  # a planned variant's sketch
                    where = (module_id, variant_id, record, field.get("key"))
                    assert record in F.RECORDS and F.type_of(field) in F.TYPES, where
                    assert not (field.get("sensitive") and field.get("public")), where
                    if F.type_of(field) in F.WITH_OPTIONS:
                        assert F.option_values(field), where
                    if field.get("searchable"):
                        index = f"ix_{F.RECORDS[record]}_extra_{field['key']}"
                        assert re.search(rf"CREATE INDEX IF NOT EXISTS {index}\b", sql), (where, index)


def test_the_pharmacy_patients_national_id_is_sensitive():
    pos = variants.all_variants()["pos"]["pharmacy"]
    assert next(f for f in pos["fields"]["sale"] if f["key"] == "patient_national_id")["sensitive"] is True


def test_the_migration_is_additive_and_after_the_last_one():
    names = [n for n, _ in MIGRATIONS]
    assert names.index("v153_record_fields") > names.index("v152_product_warranty")
    sql = dict(MIGRATIONS)["v153_record_fields"]
    for table in (t for t in F.RECORDS.values() if t and t not in ("products", "sales", "sale_items", "customers",
                                                                   "suppliers", "purchase_order_items")):
        table = {"repair_tickets": "site_maintenance_requests"}.get(table, table)  # its name until v169
        assert f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS extra jsonb NOT NULL DEFAULT" in sql
    assert "DROP " not in sql


# ── The owner's definitions ────────────────────────────────────────────────────────────────────

def test_owner_definitions():
    d = F.check_definition({"label": " رقم IMEI ", "type": "text", "searchable": True})
    assert d == {"type": "text", "label": "رقم IMEI", "required": False, "searchable": True, "sensitive": False, "public": False}
    with pytest.raises(HTTPException):
        F.check_definition({"label": "x", "type": "text", "sensitive": True, "public": True})
    with pytest.raises(HTTPException):
        F.check_definition({"label": "x", "type": "structured"})  # a variant's type only
    with pytest.raises(HTTPException):
        F.check_definition({"label": "x", "type": "choice", "options": [" ", ""]})
    assert F.check_definition({"label": "x", "type": "choice", "options": ["أ", "أ", "ب"]})["options"] == ["أ", "ب"]
    base = {"key": "device_password", "type": "text", "sensitive": True}
    changed = F.check_definition({"label": "باسورد", "type": "number", "sensitive": False}, base)
    assert "type" not in changed and changed["sensitive"] is True and changed["label"] == "باسورد"


# ── Against the database ───────────────────────────────────────────────────────────────────────

async def _workspace() -> dict:
    from app.db.base import AsyncSessionLocal
    from app.platform.auth.models.user import User
    from app.platform.auth.security import hash_password
    from app.platform.permissions.roles import standard_permissions
    from app.platform.tenancy.context import current_tenant_id
    from app.platform.tenancy.models import Tenant
    from tests.conftest import give_roles

    t = uuid.uuid4()
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        s.add(Tenant(id=t, name=f"Fields {t.hex[:6]}", slug=f"fields-{t.hex[:8]}", status="active", sector="retail"))
        await s.flush()
        users = {}
        for role in ("admin", "manager", "cashier"):
            users[role] = User(id=uuid.uuid4(), tenant_id=t, username=f"{role[:3]}_{t.hex[:8]}", full_name=role, role=role,
                               password_hash=hash_password("Pass12345!"), permissions=standard_permissions(role), is_active=True)
            s.add(users[role])
        await give_roles(s)
        await s.commit()
    from tests.test_reporting import _auth

    return {"tenant_id": t, **{r: _auth(u.id, t) for r, u in users.items()}}


@pytest.fixture
async def ws():
    from app.db.base import engine
    from app.platform.tenancy.context import current_tenant_id

    await engine.dispose()
    yield await _workspace()
    await engine.dispose()
    current_tenant_id.set(None)


def _client():
    from tests.test_reporting import _client as client

    return client()


@NEEDS_DB
async def test_every_record_with_a_table_has_an_extra_column(ws):
    from tests.test_reporting import _sql

    tables = [t for t in F.RECORDS.values() if t]
    rows = await _sql(ws, """SELECT table_name FROM information_schema.columns
                             WHERE column_name = 'extra' AND data_type = 'jsonb' AND table_name = ANY(:t)""", t=tables)
    assert {r[0] for r in rows} == set(tables)


@NEEDS_DB
async def test_the_owner_adds_renames_hides_and_removes_a_field(ws):
    from tests.test_reporting import _sql

    async with _client() as c:
        assert (await c.get("/settings/fields", headers=ws["cashier"])).status_code == 403
        await _sql(ws, "UPDATE tenants SET active_modules = '[\"core\", \"inventory\", \"contacts\", \"purchases\"]' WHERE id = :t", t=ws["tenant_id"])
        listing = (await c.get("/settings/fields", headers=ws["admin"])).json()
        # The records of modules that are on: repairs are off here.
        assert {r["record"] for r in listing["records"]} == {"product", "customer", "supplier"}
        assert "structured" not in listing["types"] and "long_text" in listing["types"]

        r = await c.post("/settings/fields/product", json={"label": "رقم IMEI", "label_en": "IMEI", "type": "text",
                                                           "searchable": True}, headers=ws["admin"])
        assert r.status_code == 201, r.text
        imei = r.json()
        assert (imei["key"], imei["own"], imei["searchable"]) == ("imei", True, True)
        form = (await c.get("/settings/forms/product", headers=ws["cashier"])).json()
        assert "imei" in [f["key"] for s in form["sections"] for f in s["fields"]]
        again = (await c.post("/settings/fields/product", json={"label": "IMEI 2", "label_en": "IMEI"}, headers=ws["admin"])).json()
        assert again["key"].startswith("imei_")
        builtin = (await c.post("/settings/fields/product", json={"label": "باركود", "label_en": "barcode"}, headers=ws["admin"])).json()
        assert builtin["key"] != "barcode"

        for bad in ({"label": "x", "type": "text", "sensitive": True, "public": True}, {"label": "x", "type": "number"},
                    {"label": "", "type": "text"}):
            assert (await c.put("/settings/fields/product/imei", json=bad, headers=ws["admin"])).status_code == 422, bad
        assert (await c.post("/settings/fields/product", json={"label": "x", "type": "structured"}, headers=ws["admin"])).status_code == 422
        assert (await c.post("/settings/fields/appointment", json={"label": "x"}, headers=ws["admin"])).status_code == 404
        renamed = (await c.put("/settings/fields/product/imei", json={"label": "IMEI الجهاز", "type": "text", "hidden": True},
                               headers=ws["admin"])).json()
        assert (renamed["label"], renamed["hidden"]) == ("IMEI الجهاز", True)
        form = (await c.get("/settings/forms/product", headers=ws["admin"])).json()
        assert "imei" not in [f["key"] for s in form["sections"] for f in s["fields"]]

        assert (await c.delete("/settings/fields/product/imei", headers=ws["manager"])).status_code == 204
        assert (await c.delete("/settings/fields/product/imei", headers=ws["admin"])).status_code == 404
        listing = (await c.get("/settings/fields", headers=ws["admin"])).json()
        product = next(r for r in listing["records"] if r["record"] == "product")
        assert "imei" not in [f["key"] for f in product["fields"]]


@NEEDS_DB
async def test_a_form_names_its_built_in_fields_and_sections_in_both_languages(ws):
    """The product dialog and Settings › Fields in English (E1-06b): built-in fields carry the English
    their module declares, and the default sections theirs; a saved section keeps the owner's name."""
    async with _client() as c:
        r = await c.post("/settings/fields/product", json={"label": "رقم IMEI", "label_en": "IMEI", "type": "text"},
                         headers=ws["admin"])
        assert r.status_code == 201, r.text
        form = (await c.get("/settings/forms/product", headers=ws["admin"])).json()
        assert (form["label"], form["label_en"]) == ("المنتج", "Product")
        fields = {f["key"]: f for s in form["sections"] for f in s["fields"]}
        assert (fields["barcode"]["label"], fields["barcode"]["label_en"]) == ("الباركود", "Barcode")
        assert (fields["retail_price"]["label"], fields["retail_price"]["label_en"]) == ("سعر التجزئة", "Retail price")
        assert (fields["imei"]["label"], fields["imei"]["label_en"]) == ("رقم IMEI", "IMEI")
        assert [(s["label"], s["label_en"]) for s in form["sections"]] == [
            ("البيانات الأساسية", "Basic details"), ("بيانات إضافية", "More details")]

        listing = (await c.get("/settings/fields", headers=ws["admin"])).json()
        product = next(x for x in listing["records"] if x["record"] == "product")
        assert {b["key"]: b["label_en"] for b in product["builtin"]}["barcode"] == "Barcode"

        # A layout saved before the designer's editing endpoints were removed (step 8d) keeps
        # applying: a section named as someone wrote it has no English; a default name kept reads
        # in English.
        from tests.test_reporting import _sql
        layout = ('{"sections": [{"id": "main", "label": "البيانات الأساسية", "fields": ["name", "retail_price"]},'
                  ' {"id": "shop", "label": "للمحل", "fields": ["barcode", "imei"]}], "hidden": []}')
        await _sql(ws, "INSERT INTO workspace_layouts (id, tenant_id, kind, target, layout) "
                       "VALUES (gen_random_uuid(), :t, 'form', 'product', CAST(:l AS jsonb))", t=ws["tenant_id"], l=layout)
        try:
            form = (await c.get("/settings/forms/product", headers=ws["admin"])).json()
            assert [(s["label"], s["label_en"]) for s in form["sections"][:2]] == [
                ("البيانات الأساسية", "Basic details"), ("للمحل", None)]
        finally:
            await _sql(ws, "DELETE FROM workspace_layouts WHERE tenant_id = :t AND kind = 'form' AND target = 'product'",
                       t=ws["tenant_id"])
            await c.delete("/settings/fields/product/imei", headers=ws["admin"])


@NEEDS_DB
async def test_a_sensitive_field_is_masked_without_the_privacy_permission(ws):
    from tests.test_reporting import _sql

    async with _client() as c:
        key = (await c.post("/settings/fields/customer", json={"label": "الرقم القومي", "label_en": "National ID",
                                                               "type": "text", "sensitive": True}, headers=ws["admin"])).json()["key"]
        assert key == "national_id"
        cid = (await c.post("/customers", json={"name": "منى", "phone": "01001234567", "extra": {key: "29801011234512"}},
                            headers=ws["admin"])).json()["id"]

        def extra(rows):
            return next(r for r in rows if r["id"] == cid)["extra"]

        assert extra((await c.get("/customers", headers=ws["admin"])).json())[key] == "29801011234512"
        assert extra((await c.get("/customers", headers=ws["manager"])).json())[key] == F.MASK

        # The manager's form sends the mask back: the stored value stays, and the answer stays masked.
        r = await c.put(f"/customers/{cid}", json={"name": "منى علي", "extra": {key: F.MASK}}, headers=ws["manager"])
        assert r.status_code == 200 and r.json()["extra"][key] == F.MASK
        stored = await _sql(ws, "SELECT extra ->> :k FROM customers WHERE id = :id", k=key, id=uuid.UUID(cid))
        assert stored[0][0] == "29801011234512"

        def cells(content: bytes) -> list:
            ws_ = openpyxl.load_workbook(io.BytesIO(content)).active
            col = [c.value for c in ws_[1]].index("الرقم القومي")
            return [row[col].value for row in ws_.iter_rows(min_row=2)]

        # A file leaves the shop: nobody's holds it, not even one who may read it on the screen.
        for who in ("manager", "admin"):
            assert cells((await c.get("/export/customers", headers=ws[who])).content) == [F.MASK]
        assert (await c.get(f"/reports/fields/customer/{key}", headers=ws["manager"])).status_code == 403
        assert (await c.get(f"/reports/fields/customer/{key}", headers=ws["admin"])).status_code == 200
