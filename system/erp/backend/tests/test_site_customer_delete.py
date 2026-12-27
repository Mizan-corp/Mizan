"""Deleting a visitor account from the Website tab (DELETE /site/customers/{id}), two workspaces.

A visitor account is personal data. Deleting one removes the account, its sessions, codes,
addresses and wishlist; its carts and orders stay, unlinked, the orders with the name and phone
they recorded (app/platform/site/customer_delete.py). It takes site.customers, and another
workspace's account is a 404 that changes nothing there. Two shops hold an account on the same
phone, so a delete that forgot its workspace would show here.
"""
import uuid

from sqlalchemy import text

from app.db.base import AsyncSessionLocal
from app.platform.tenancy.context import current_tenant_id
from tests.test_reporting import _auth, _client
from tests.test_site_permissions import _order, _shop, needs_db

PHONE = "+201012345678"


async def _sql(sql: str, **params):
    current_tenant_id.set(None)
    async with AsyncSessionLocal() as s:
        await s.execute(text("SELECT set_config('app.bypass', 'on', true)"))
        result = await s.execute(text(sql), params)
        rows = result.all() if result.returns_rows else None
        await s.commit()
        return rows


async def _account(env: dict) -> uuid.UUID:
    """A signed-in visitor of this shop: a session, an address, a saved product, a waiting code, a
    cart and an order of theirs."""
    t, c = env["tenant_id"], uuid.uuid4()
    oid = await _order(env)
    await _sql("INSERT INTO site_customers (id, tenant_id, phone_e164, name) VALUES (:c, :t, :p, 'منى')",
               c=c, t=t, p=PHONE)
    await _sql("INSERT INTO site_customer_sessions (id, tenant_id, customer_id, token_hash, expires_at)"
               " VALUES (gen_random_uuid(), :t, :c, :h, now() + interval '1 day')", t=t, c=c, h=uuid.uuid4().hex * 2)
    await _sql("INSERT INTO site_customer_addresses (id, tenant_id, customer_id, recipient_name, phone_e164,"
               " address_text) VALUES (gen_random_uuid(), :t, :c, 'منى', :p, 'شارع الجيش')", t=t, c=c, p=PHONE)
    await _sql("INSERT INTO site_customer_wishlist_items (id, tenant_id, customer_id, product_id)"
               " VALUES (gen_random_uuid(), :t, :c, :m)", t=t, c=c, m=env["mouse"])
    await _sql("INSERT INTO site_customer_codes (id, tenant_id, phone_e164, code_hash, code_salt, expires_at)"
               " VALUES (gen_random_uuid(), :t, :p, 'h', 's', now() + interval '5 minutes')", t=t, p=PHONE)
    await _sql("INSERT INTO site_carts (id, tenant_id, token_hash, items, status, customer_id)"
               " VALUES (gen_random_uuid(), :t, :h, '[]', 'open', :c)", t=t, h=uuid.uuid4().hex * 2, c=c)
    await _sql("UPDATE storefront_orders SET customer_id = :c WHERE tenant_id = :t AND id = :o", c=c, t=t, o=oid)
    env["order"] = oid
    return c


async def _left(t: uuid.UUID) -> dict:
    """What the shop holds of the visitor, part by part."""
    out = {}
    for table in ("site_customers", "site_customer_sessions", "site_customer_addresses",
                  "site_customer_wishlist_items", "site_customer_codes"):
        out[table] = (await _sql(f"SELECT count(*) FROM {table} WHERE tenant_id = :t", t=t))[0][0]
    out["carts"] = [tuple(r) for r in await _sql(
        "SELECT customer_id IS NOT NULL FROM site_carts WHERE tenant_id = :t", t=t)]
    out["orders"] = [tuple(r) for r in await _sql(
        "SELECT customer_name, customer_phone, customer_id IS NOT NULL FROM storefront_orders WHERE tenant_id = :t", t=t)]
    return out


KEPT = {"site_customers": 1, "site_customer_sessions": 1, "site_customer_addresses": 1,
        "site_customer_wishlist_items": 1, "site_customer_codes": 1, "carts": [(True,)],
        "orders": [("زائر", "01012345678", True)]}


@needs_db
async def test_the_panel_deletes_its_own_shops_account_and_nothing_of_another_shop():
    a, b = await _shop(), await _shop()
    ca, cb = await _account(a), await _account(b)
    assert await _left(a["tenant_id"]) == await _left(b["tenant_id"]) == KEPT

    async with _client() as c:
        # Another shop's account: a 404, like a missing one, and nothing goes there.
        r = await c.delete(f"/site/customers/{cb}", headers=_auth(a["admin"], a["tenant_id"]))
        assert r.status_code == 404, r.text
        r = await c.delete(f"/site/customers/{uuid.uuid4()}", headers=_auth(a["admin"], a["tenant_id"]))
        assert r.status_code == 404, r.text
        # Without site.customers (a clerk on orders only): refused.
        r = await c.delete(f"/site/customers/{ca}", headers=_auth(a["orders"], a["tenant_id"]))
        assert r.status_code == 403, r.text
        assert await _left(a["tenant_id"]) == KEPT

        r = await c.delete(f"/site/customers/{ca}", headers=_auth(a["customers"], a["tenant_id"]))
        assert r.status_code == 200, r.text
        assert r.json() == {"deleted": True, "orders_unlinked": 1, "carts_unlinked": 1, "sessions": 1,
                            "addresses": 1, "wishlist": 1, "codes": 1}
        # Gone from the list.
        r = await c.get("/site/customers", headers=_auth(a["customers"], a["tenant_id"]))
        assert r.json()["items"] == []

    # The account and its personal data are gone; the cart and the order stay, unlinked, and the
    # order keeps the name and phone it recorded.
    assert await _left(a["tenant_id"]) == {
        "site_customers": 0, "site_customer_sessions": 0, "site_customer_addresses": 0,
        "site_customer_wishlist_items": 0, "site_customer_codes": 0, "carts": [(False,)],
        "orders": [("زائر", "01012345678", False)]}
    # The other shop's account on the same phone is untouched.
    assert await _left(b["tenant_id"]) == KEPT
    # The audit line names the account by id, without its phone or name.
    audit = await _sql("SELECT entity_id, details, user_id FROM audit_log WHERE tenant_id = :t AND"
                       " entity_type = 'site_customer' AND action_type = 'delete'", t=a["tenant_id"])
    assert [(str(r[0]), r[2]) for r in audit] == [(str(ca), a["customers"])]
    assert "1012345678" not in str(audit[0][1]) and "منى" not in str(audit[0][1])
