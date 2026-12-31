"""The electronics shop and repair activity (ERP-GAPS §3.1): what the package declares, and what a
new workspace of it gets at sign-up: its variants, the repair tickets' stages and fields, the
products' fields and demo products, and a repair ticket booked and moved with them. The workspace
tests run on a real, migrated Postgres (DATABASE_URL)."""
import os
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, text

from app.models.registry import load_all_models
from app.platform.tenancy.context import install_tenancy_events

load_all_models()
install_tenancy_events()  # as the app does at start: new rows take the bound workspace

REPAIR_STAGES = ["received", "diagnosis", "quote_sent", "approved", "declined", "waiting_parts", "repairing",
                 "ready", "delivered", "returned_unrepaired", "cancelled"]
REPAIR_FIELDS = ["device_type", "brand", "model", "serial", "device_condition", "accessories", "important_data",
                 "handover", "device_password"]


def test_the_package_declares_its_variants_stages_fields_and_settings():
    from app.catalog.sectors import OFFERED, SECTOR_PRIMARY_ROUTES, SECTORS
    from app.framework import fields as F
    from app.framework import stages as S
    from app.framework import variants
    from app.framework.composition import base_modules

    assert "electronics" in SECTORS and SECTOR_PRIMARY_ROUTES["electronics"] == "/pos"
    # Not finished by the sign-up rule (PLAN E1-08): no intake receipt, repair price or customer
    # messages yet (M3-06, M3-07, M3-09, M3-10). Admins and tests still create it.
    assert "electronics" not in OFFERED
    assert {"pos", "inventory", "repairs", "website", "site", "helpdesk"} <= set(base_modules("electronics"))
    assert variants.variants_for("electronics") == {"inventory": "electronics", "helpdesk": "electronics",
                                                    "repairs": "electronics"}
    stages = S.declared("repair_ticket", "electronics")
    assert [s["id"] for s in stages] == REPAIR_STAGES
    by_id = {s["id"]: s for s in stages}
    # The quote waits on the customer, who is told; a declined one goes back unrepaired, as step 6.
    assert (by_id["quote_sent"]["kind"], by_id["quote_sent"]["notify"], by_id["quote_sent"]["public"]) == ("waiting", True, 3)
    assert (by_id["returned_unrepaired"]["kind"], by_id["returned_unrepaired"]["public"]) == ("done", 6)
    # The team waits on the customer; the customer is told the shop waits on them.
    assert (by_id["quote_sent"]["name"], by_id["quote_sent"]["customer_name"]) == ("مستني موافقة العميل", "بانتظار موافقتك على التكلفة")
    # Website orders keep the standard set (their ids are the orders' statuses).
    assert S.declared("website_order", "electronics") == S.declared("website_order", None)

    fields = {f["key"]: f for f in F.variant_fields("repair_ticket", "electronics")}
    assert list(fields) == REPAIR_FIELDS
    assert fields["device_password"]["sensitive"] and not fields["device_password"].get("public")
    assert fields["serial"]["searchable"]
    assert F.option_values(fields["accessories"]) == ["charger", "bag", "battery", "cable", "box"]
    product = {f["key"]: f for f in F.variant_fields("product", "electronics")}
    assert list(product) == ["condition", "warranty_months", "box_contents"]
    assert all(f["public"] for f in product.values())  # the site may show them (none is sensitive)
    assert variants.setting("helpdesk", "service_catalog", "electronics") is True
    assert variants.setting("site", "order_code", "electronics") == "WO-{YYMM}-{seq4}"
    # The clerk types brand and model once; the ticket's device line is built from them.
    assert variants.setting("repairs", "device_label_from", "electronics") == ["brand", "model"]
    assert variants.terms_for("electronics")["ticket"] == "تذكرة صيانة"


def test_other_activities_show_the_standard_ladder():
    from app.framework import stages as S

    stages = S.declared("repair_ticket", "retail")
    assert [s["id"] for s in stages if s["shown"]] == [
        "received", "diagnosis", "waiting_parts", "repairing", "ready", "delivered", "returned_unrepaired", "cancelled"]
    # The rest are there for a ticket that stands at one: a shop may have changed activity.
    assert [s["id"] for s in stages] == REPAIR_STAGES


def test_the_site_kit_tracks_repairs_and_sells_products_and_services():
    from app.platform.site.simple.site_kit import site_kit

    kit = site_kit("electronics")
    assert kit["activity"] == "electronics"
    assert kit["sells"] == {"products": True, "services": True, "track": True, "accounts": False}


def test_the_demo_records_name_no_maker_and_promise_no_warranty():
    """A shop opens on them, and its site can show them: neither stock figures of a brand nor terms it never gave."""
    from app.activities.electronics import seed

    names = [n for _, items in seed.CATALOG for n, _ in items]
    words = " ".join([*names, *(" ".join(map(str, t)) for t in (*seed.TICKETS, seed.DELIVERED)), *(" ".join(map(str, s)) for s in seed.SERVICES)])
    for said in ("ضمان", "warranty", "أصلي", "HP", "Dell", "Lenovo", "Samsung", "Xiaomi", "iPhone", "Apple", "JBL", "Logitech"):
        assert said.lower() not in words.lower(), said
    assert len(names) == len(set(names)) and len(dict(seed.CATALOG)["قطع غيار"]) >= 10
    assert any("مستعمل" in n for n in names) and any("مجدد" in n for n in names)


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
async def test_a_new_electronics_workspace_gets_the_package():
    from app.db.base import AsyncSessionLocal, engine
    from app.framework import fields as F
    from app.framework import stages as S
    from app.framework.activation import get_active_modules
    from app.activities.general.modules.repairs.bill import view
    from app.activities.general.modules.repairs.router import create_ticket, list_tickets, move_ticket
    from app.activities.general.modules.repairs.schemas import StageMoveIn, TicketIn
    from app.platform.tenancy.context import bind_tenant, current_tenant_id
    from app.platform.tenancy.models import Tenant
    from app.platform.tenancy.service import create_workspace

    await engine.dispose()
    current_tenant_id.set(None)
    created = []
    try:
        async with AsyncSessionLocal() as db:
            tenant, owner = await create_workspace(
                db, name=f"Wirya-like {uuid.uuid4().hex[:6]}", sector="electronics", scale="small",
                admin_username=f"elec_{uuid.uuid4().hex[:8]}", admin_full_name="Owner", admin_password_hash="x", demo_data=True)
            await db.commit()
            created.append(tenant.id)
        async with AsyncSessionLocal() as db:
            await bind_tenant(db, tenant.id)
            assert await db.scalar(text("SELECT sector FROM tenants WHERE id = :t"), {"t": tenant.id}) == "electronics"
            assert {"repairs", "website", "helpdesk", "pos", "inventory"} <= set(await get_active_modules(db))
            assert [s["id"] for s in await S.stages_for(db, "repair_ticket")] == REPAIR_STAGES
            fields = {f["key"]: f for f in await F.fields_for(db, "repair_ticket", "electronics")}
            assert list(fields) == REPAIR_FIELDS and fields["device_password"]["sensitive"]
            used = await db.scalar(text("SELECT count(*) FROM products WHERE tenant_id = :t AND extra ->> 'condition' = 'used'"),
                                   {"t": tenant.id})
            assert used and used > 0
            assert not await db.scalar(text("SELECT count(*) FROM products WHERE tenant_id = :t AND extra ? 'warranty_months'"), {"t": tenant.id})

            # A ticket at each point of a repair, the delivered one with its invoice, and what the shop does.
            tickets = (await list_tickets(page=1, page_size=50, db=db, user=SimpleNamespace(tenant_id=tenant.id)))["items"]
            assert {i["stage"] for i in tickets} == {"received", "diagnosis", "quote_sent", "repairing", "ready", "delivered"} and len(tickets) == 6
            assert {i["stage"]: i["price"]["state"] for i in tickets if i["price"]} == {
                "quote_sent": "asked", "repairing": "approved", "ready": "approved", "delivered": "approved"}
            done = next(i for i in tickets if i["stage"] == "delivered")
            bill = await view(db, uuid.UUID(done["id"]), SimpleNamespace(tenant_id=tenant.id))
            assert bill["invoice"]["total"] == bill["invoice"]["paid"] == done["price"]["amount"] and len(bill["parts"]) == 1
            assert bill["labour"] == "300.00" and not bill["can_bill"] and not bill["can_change"]
            assert await db.scalar(text("SELECT count(*) FROM helpdesk_offerings WHERE tenant_id = :t AND is_active"), {"t": tenant.id}) == 4

            # A ticket booked as the front desk would, by someone without the privacy permission.
            desk = SimpleNamespace(tenant_id=tenant.id, id=owner.id, full_name="الاستقبال", effective_permissions=frozenset())
            out = await create_ticket(TicketIn(
                customer_name="منى", customer_phone="01012345678", fault="الشاشة مش بتنور",
                extra={"device_type": "laptop", "brand": "Lenovo", "model": "IdeaPad 3", "serial": "PF3ABC12",
                       "accessories": ["charger", "bag"], "device_password": "2468"}), db=db, user=desk)
            item = out["item"]
            assert item["device_label"] == "Lenovo IdeaPad 3"  # typed once, as brand and model
            assert (item["stage"], item["extra"]["device_password"], item["extra"]["accessories"]) == (
                "received", F.MASK, ["charger", "bag"])
            stored = await db.scalar(text("SELECT extra ->> 'device_password' FROM repair_tickets WHERE id = :i"),
                                     {"i": uuid.UUID(item["id"])})
            assert stored == "2468"
            for stage in ("diagnosis", "quote_sent"):
                item = (await move_ticket(uuid.UUID(item["id"]), StageMoveIn(stage=stage), db=db, user=desk))["item"]
            assert (item["stage"], item["step"]) == ("quote_sent", 2)
            found = await list_tickets(search="PF3ABC", page=1, page_size=50, db=db, user=desk)
            assert [i["tracking_code"] for i in found["items"]] == [item["tracking_code"]]
            assert [s["id"] for s in found["stages"]] == REPAIR_STAGES
            assert found["label_from"] == ["brand", "model"]
    finally:
        current_tenant_id.set(None)
        async with AsyncSessionLocal() as db:
            await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
            await db.execute(text("DELETE FROM record_stage_events WHERE tenant_id = ANY(:t)"), {"t": created})
            await db.execute(delete(Tenant).where(Tenant.id.in_(created)))
            await db.commit()
        await engine.dispose()
