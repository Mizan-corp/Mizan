"""Offline tests for the Website tab's orders surface (app/platform/site/orders.py):
the list stays inside the caller's workspace, an unknown status filter is a 422, a
foreign or missing order is a 404, completing a COD order marks it paid, and stock moves
when an order is taken on and comes back when it is cancelled, and an order moves only as its
stages allow (ERP-GAPS G3). The same flow against a real database:
system/erp/backend/tests/test_site_order_warehouse.py and test_order_stages.py."""

import os
import sys
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@127.0.0.1/unused")
os.environ.setdefault("SECRET_KEY", "offline-test-not-used-for-signing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException

from app.models.registry import load_all_models

load_all_models()  # mapper configuration cascades across the full registry

from app.activities.general.modules.storefront import service
from app.activities.general.modules.storefront.service import apply_order_status_transition
from app.core.exceptions import BusinessError
from app.framework import stages as S
from app.platform.site import orders
from app.platform.site.orders import OrderStatusIn

TID = uuid.uuid4()
OTHER_TID = uuid.uuid4()
ORDER_STATUSES = service.ORDER_STATUSES


def standard_stages(**changes) -> list[dict]:
    """The standard website order stages as a workspace runs them; `changes` per stage id."""
    out = []
    for st in S.declared("website_order", None):
        out.append({**st, "hidden": False, "changed": False,
                    "declared": {"name": st["name"], "name_en": st["name_en"], "public": st["public"]},
                    **changes.get(st["id"], {})})
    return out


def setUpModule():
    # These sessions are mocks: the workspace's stages come from the activity, unchanged, and what the
    # customer is told has tests of its own (test_customer_messages, the ERP's test_message_queue).
    for mock in (patch.object(orders, "_stages", new=AsyncMock(side_effect=lambda db: standard_stages())),
                 patch.object(orders, "messages_of", new=AsyncMock(side_effect=lambda db, found, stages: {o.id: {"of": o.id} for o in found})),
                 patch.object(orders.queue, "offer", new=AsyncMock())):
        mock.start()
        unittest.addModuleCleanup(mock.stop)


def make_order(**over):
    o = SimpleNamespace(
        id=uuid.uuid4(), tenant_id=TID, order_number="WEB-1001", customer_name="عميل",
        customer_phone="0100", customer_email=None, delivery_type="delivery",
        delivery_address="عنوان", table_number=None, notes=None, subtotal=100.0,
        delivery_fee=30.0, discount_amount=0.0, coupon_code=None, total_amount=130.0,
        status="pending", payment_method="cod", payment_status="unpaid",
        created_at=None,
        items=[SimpleNamespace(product_id=None, product_name="عصير", unit_price=25.0, quantity=2.0,
                               total_price=50.0, unit_cost=None, notes=None)],
    )
    for k, v in over.items():
        setattr(o, k, v)
    return o


def db_returning(value, mode="all"):
    db = AsyncMock()
    db.add = MagicMock()
    result = MagicMock()
    if mode == "all":
        result.scalars.return_value.all.return_value = value
    else:
        result.scalar_one_or_none.return_value = value
    db.execute.return_value = result
    return db


class ListOrdersTests(unittest.IsolatedAsyncioTestCase):
    async def test_list_filters_by_caller_workspace(self):
        db = db_returning([make_order()])
        user = SimpleNamespace(tenant_id=TID)
        out = await orders.list_orders(page=1, page_size=50, db=db, user=user)
        self.assertEqual(len(out["items"]), 1)
        self.assertEqual(out["items"][0]["order_number"], "WEB-1001")
        self.assertEqual(out["items"][0]["items"][0]["product_name"], "عصير")
        self.assertEqual(out["statuses"], list(ORDER_STATUSES))
        self.assertEqual(out["items"][0]["messages"], {"of": uuid.UUID(out["items"][0]["id"])})
        self.assertEqual([m["id"] for m in out["items"][0]["moves"]],
                         ["confirmed", "preparing", "out_for_delivery", "completed", "cancelled"])
        # The workspace filter is on the statement, not applied in Python.
        compiled = str(db.execute.call_args[0][0].compile(compile_kwargs={"literal_binds": True}))
        self.assertIn(TID.hex, compiled.replace("-", ""))

    async def test_unknown_status_filter_is_422(self):
        db = db_returning([])
        user = SimpleNamespace(tenant_id=TID)
        with self.assertRaises(HTTPException) as ctx:
            await orders.list_orders(status_filter="refunded", page=1, page_size=50, db=db, user=user)
        self.assertEqual(ctx.exception.status_code, 422)
        db.execute.assert_not_called()

    async def test_search_stays_workspace_scoped(self):
        db = db_returning([])
        user = SimpleNamespace(tenant_id=TID)
        await orders.list_orders(search="WEB", page=1, page_size=50, db=db, user=user)
        compiled = str(db.execute.call_args[0][0].compile(compile_kwargs={"literal_binds": True}))
        self.assertIn(TID.hex, compiled.replace("-", ""))
        self.assertIn("%WEB%", compiled)


class UpdateStatusTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_or_foreign_order_is_404(self):
        db = db_returning(None, mode="one")
        user = SimpleNamespace(tenant_id=TID)
        with self.assertRaises(HTTPException) as ctx:
            await orders.update_order_status(uuid.uuid4(), OrderStatusIn(status="confirmed"), db=db, user=user)
        self.assertEqual(ctx.exception.status_code, 404)
        # The lookup was constrained to the caller's workspace.
        compiled = str(db.execute.call_args[0][0].compile(compile_kwargs={"literal_binds": True}))
        self.assertIn(TID.hex, compiled.replace("-", ""))

    async def test_completing_cod_order_marks_paid(self):
        order = make_order()
        db = db_returning(order, mode="one")
        user = SimpleNamespace(tenant_id=TID)
        out = await orders.update_order_status(order.id, OrderStatusIn(status="completed"), db=db, user=user)
        self.assertEqual(order.status, "completed")
        self.assertEqual(order.payment_status, "paid")
        self.assertEqual(out["status"], "completed")
        db.commit.assert_awaited_once()

    async def test_completing_non_cod_order_leaves_payment(self):
        order = make_order(payment_method="fawry")
        db = db_returning(order, mode="one")
        user = SimpleNamespace(tenant_id=TID)
        await orders.update_order_status(order.id, OrderStatusIn(status="completed"), db=db, user=user)
        self.assertEqual(order.payment_status, "unpaid")

    async def test_status_values_are_whitelisted(self):
        with self.assertRaises(Exception):
            OrderStatusIn(status="Robert'); DROP")
        order = make_order()
        db = db_returning(order, mode="one")
        with self.assertRaises(HTTPException) as ctx:
            await orders.update_order_status(order.id, OrderStatusIn(status="hacked"), db=db,
                                             user=SimpleNamespace(tenant_id=TID))
        self.assertEqual(ctx.exception.status_code, 422)
        self.assertEqual(order.status, "pending")

    async def test_illegal_moves_are_refused_before_anything_changes(self):
        user = SimpleNamespace(tenant_id=TID)
        for current, target, note, code in (
                ("out_for_delivery", "confirmed", "سبب", 409),   # two stages back
                ("preparing", "confirmed", None, 422),           # one back, without a note
                ("cancelled", "confirmed", "سبب", 409),          # a cancelled order stays cancelled
                ("completed", "cancelled", None, 409),           # a done order isn't cancelled
                ("confirmed", "confirmed", None, 409)):          # where it already is
            order = make_order(status=current)
            db = db_returning(order, mode="one")
            with self.assertRaises(HTTPException) as ctx:
                await orders.update_order_status(order.id, OrderStatusIn(status=target, internal_note=note),
                                                 db=db, user=user)
            self.assertEqual(ctx.exception.status_code, code, (current, target))
            self.assertEqual(order.status, current)
            db.add.assert_not_called()
            db.commit.assert_not_awaited()

    async def test_a_move_writes_its_event_and_back_one_takes_a_note(self):
        order = make_order(status="preparing")
        db = db_returning(order, mode="one")
        user = SimpleNamespace(tenant_id=TID, id=uuid.uuid4(), full_name="منى")
        await orders.update_order_status(order.id, OrderStatusIn(status="confirmed", internal_note="العميل غيّر العنوان"),
                                         db=db, user=user)
        self.assertEqual(order.status, "confirmed")
        event = db.add.call_args[0][0]
        self.assertIsInstance(event, S.StageEvent)
        self.assertEqual((event.record, event.record_id, event.from_stage, event.to_stage, event.user_name,
                          event.internal_note), ("website_order", order.id, "preparing", "confirmed", "منى",
                                                 "العميل غيّر العنوان"))

    async def test_a_hidden_stage_is_skipped_not_entered(self):
        hidden = standard_stages(preparing={"hidden": True})
        with patch.object(orders, "_stages", new=AsyncMock(return_value=hidden)):
            order = make_order(status="confirmed")
            db = db_returning(order, mode="one")
            with self.assertRaises(HTTPException) as ctx:
                await orders.update_order_status(order.id, OrderStatusIn(status="preparing"), db=db,
                                                 user=SimpleNamespace(tenant_id=TID))
            self.assertEqual(ctx.exception.status_code, 409)
            await orders.update_order_status(order.id, OrderStatusIn(status="out_for_delivery"), db=db,
                                             user=SimpleNamespace(tenant_id=TID))
            self.assertEqual(order.status, "out_for_delivery")
            # Back one from there skips the hidden stage too.
            self.assertEqual([m for m in S.moves_from(hidden, "out_for_delivery") if m["how"] == "back"],
                             [{"id": "confirmed", "how": "back"}])


class DomainTransitionTests(unittest.TestCase):
    """The lifecycle rule lives in the storefront module's domain service; the site
    controller delegates to it (parent 19:00: no new site-controller business logic)."""

    def test_documented_statuses_accepted(self):
        for s in ORDER_STATUSES:
            order = make_order(payment_method="fawry")
            apply_order_status_transition(order, s)
            self.assertEqual(order.status, s)

    def test_unknown_status_is_422(self):
        with self.assertRaises(HTTPException) as ctx:
            apply_order_status_transition(make_order(), "hacked")
        self.assertEqual(ctx.exception.status_code, 422)

    def test_completed_cod_settles_payment(self):
        order = make_order(payment_method="cod")
        apply_order_status_transition(order, "completed")
        self.assertEqual(order.payment_status, "paid")

    def test_completed_non_cod_keeps_payment(self):
        order = make_order(payment_method="fawry")
        apply_order_status_transition(order, "completed")
        self.assertEqual(order.payment_status, "unpaid")

    def test_non_completed_cod_keeps_payment(self):
        order = make_order(payment_method="cod")
        apply_order_status_transition(order, "preparing")
        self.assertEqual(order.payment_status, "unpaid")


if __name__ == "__main__":
    unittest.main()


_APPLY_MOVEMENT = "app.activities.general.modules.inventory.services.stock.apply_movement"
WID = uuid.uuid4()
UID = uuid.uuid4()


def make_item(**over):
    it = SimpleNamespace(product_id=uuid.uuid4(), product_name="عدسة", unit_price=25.0,
                         unit_cost=None, quantity=2.0, total_price=50.0, notes=None)
    for k, v in over.items():
        setattr(it, k, v)
    return it


def db_order_then_warehouses(order, wh_ids):
    db = AsyncMock()
    r1 = MagicMock()
    r1.scalar_one_or_none.return_value = order
    r2 = MagicMock()
    r2.scalars.return_value.all.return_value = [SimpleNamespace(id=w, name="مخزن") for w in wh_ids]
    db.execute.side_effect = [r1, r2]
    return db


class StockEffectTests(unittest.IsolatedAsyncioTestCase):
    """Store commerce D5: stock moves on merchant confirm, not on anonymous placement;
    cancelling a confirmed order restores each line at the cost it left at."""

    def setUp(self):
        # Which products the stock change left below zero is read from the movements; these
        # mocked sessions answer only the order and warehouse reads.
        below = patch("app.activities.general.modules.inventory.storefront.stock.below_zero",
                      new=AsyncMock(return_value=[]))
        locks = patch("app.activities.general.modules.inventory.services.stock.lock_balances", new=AsyncMock(return_value={}))
        # Nor what a box holds of a smaller unit (test_sold_in_a_smaller_unit, on a database).
        boxes = patch("app.activities.general.modules.inventory.services.small_unit.in_stock", new=AsyncMock(side_effect=lambda db, product, qty, small=False: qty))
        for p in (below, locks, boxes):
            p.start()
            self.addCleanup(p.stop)

    async def test_confirm_takes_lines_out_of_stock_at_average_cost(self):
        items = sorted((make_item(), make_item()), key=lambda i: str(i.product_id))
        order = make_order(items=items[::-1])  # bought in the other order than the one stock is taken in
        calls = []

        async def fake_movement(db, **kw):
            calls.append(kw)
            return SimpleNamespace(unit_cost=7.5), []

        with patch(_APPLY_MOVEMENT, new=AsyncMock(side_effect=fake_movement)):
            await service.apply_order_stock_effect(
                AsyncMock(), order, "confirmed", warehouse_id=WID, user_id=UID)
        self.assertEqual(len(calls), 2)
        for call, item in zip(calls, items):
            self.assertEqual(call["product_id"], item.product_id)
            self.assertEqual(call["warehouse_id"], WID)
            self.assertTrue(str(call["movement_type"]).endswith("sale"))
            self.assertEqual(call["qty"], item.quantity)
            self.assertEqual(call["unit_price"], item.unit_price)
            self.assertEqual(call["ref_id"], order.id)
            self.assertEqual(call["ref_type"], "site_order")
            self.assertEqual(call["created_by"], UID)
            self.assertEqual(item.unit_cost, 7.5)

    async def test_confirm_skips_lines_whose_product_was_deleted(self):
        order = make_order(items=[make_item(product_id=None)])
        with patch(_APPLY_MOVEMENT, new=AsyncMock()) as am:
            await service.apply_order_stock_effect(
                AsyncMock(), order, "confirmed", warehouse_id=WID, user_id=UID)
        am.assert_not_called()

    async def test_insufficient_stock_refusal_leaves_the_order_pending(self):
        order = make_order(items=[make_item()])
        db = db_order_then_warehouses(order, [WID])
        user = SimpleNamespace(tenant_id=TID, id=UID, default_warehouse_id=WID)
        with patch(_APPLY_MOVEMENT, new=AsyncMock(
                side_effect=BusinessError("الرصيد غير كافٍ"))):
            with self.assertRaises(BusinessError):
                await orders.update_order_status(
                    order.id, OrderStatusIn(status="confirmed"), db=db, user=user)
        self.assertEqual(order.status, "pending")
        db.commit.assert_not_called()

    async def test_cancel_restores_each_line_at_the_cost_it_left_at(self):
        items = sorted((make_item(unit_cost=7.5), make_item(unit_cost=7.5)), key=lambda i: str(i.product_id))
        items[1].unit_cost = 9.0
        order = make_order(status="confirmed", items=items)
        calls = []

        async def fake_movement(db, **kw):
            calls.append(kw)
            return SimpleNamespace(unit_cost=kw["unit_cost"]), []

        with patch(_APPLY_MOVEMENT, new=AsyncMock(side_effect=fake_movement)):
            await service.apply_order_stock_effect(
                AsyncMock(), order, "cancelled", warehouse_id=WID, user_id=UID)
        self.assertEqual([c["unit_cost"] for c in calls], [7.5, 9.0])
        for call in calls:
            self.assertTrue(str(call["movement_type"]).endswith("return_in"))
            self.assertEqual(call["ref_type"], "site_order_cancel")
        self.assertEqual([it.unit_cost for it in items], [None, None])

    async def test_pending_cancel_and_complete_move_no_stock(self):
        with patch(_APPLY_MOVEMENT, new=AsyncMock()) as am:
            await service.apply_order_stock_effect(
                AsyncMock(), make_order(status="pending", items=[make_item()]),
                "cancelled", warehouse_id=WID, user_id=UID)
            await service.apply_order_stock_effect(
                AsyncMock(), make_order(status="confirmed", items=[make_item(unit_cost=7.5)]),
                "completed", warehouse_id=WID, user_id=UID)
        am.assert_not_called()

    async def test_merchant_default_warehouse_is_used(self):
        order = make_order(items=[make_item()])
        db = db_order_then_warehouses(order, [uuid.uuid4(), WID])
        user = SimpleNamespace(tenant_id=TID, id=UID, default_warehouse_id=WID)
        with patch(_APPLY_MOVEMENT, new=AsyncMock(
                return_value=(SimpleNamespace(unit_cost=7.5), []))) as am:
            out = await orders.update_order_status(
                order.id, OrderStatusIn(status="confirmed"), db=db, user=user)
        self.assertEqual(out["status"], "confirmed")
        self.assertEqual(am.call_args.kwargs["warehouse_id"], WID)
        db.commit.assert_awaited_once()

    async def test_single_active_warehouse_is_the_fallback(self):
        order = make_order(items=[make_item()])
        other = uuid.uuid4()
        db = db_order_then_warehouses(order, [other])
        user = SimpleNamespace(tenant_id=TID, id=UID, default_warehouse_id=None)
        with patch(_APPLY_MOVEMENT, new=AsyncMock(
                return_value=(SimpleNamespace(unit_cost=7.5), []))) as am:
            await orders.update_order_status(
                order.id, OrderStatusIn(status="confirmed"), db=db, user=user)
        self.assertEqual(am.call_args.kwargs["warehouse_id"], other)

    async def test_ambiguous_warehouse_refuses_instead_of_guessing(self):
        order = make_order(items=[make_item()])
        db = db_order_then_warehouses(order, [uuid.uuid4(), uuid.uuid4()])
        user = SimpleNamespace(tenant_id=TID, id=UID, default_warehouse_id=None)
        with patch(_APPLY_MOVEMENT, new=AsyncMock()) as am:
            with self.assertRaises(HTTPException) as ctx:
                await orders.update_order_status(
                    order.id, OrderStatusIn(status="confirmed"), db=db, user=user)
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(ctx.exception.detail, service.NEEDS_WAREHOUSE)
        self.assertEqual(order.status, "pending")
        am.assert_not_called()
        db.commit.assert_not_called()


def db_left_from(warehouse_id):
    """A session whose lookup of where a line left from answers `warehouse_id`."""
    db = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = warehouse_id
    db.execute.return_value = result
    return db


class StockAcrossStepsTests(unittest.IsolatedAsyncioTestCase):
    """Round 6: an order cancelled after «preparing» or «out for delivery» put nothing back,
    and a new order moved straight to a later step took nothing out."""

    def setUp(self):
        # Which products the stock change left below zero is read from the movements; these
        # mocked sessions answer only the order and warehouse reads.
        below = patch("app.activities.general.modules.inventory.storefront.stock.below_zero",
                      new=AsyncMock(return_value=[]))
        locks = patch("app.activities.general.modules.inventory.services.stock.lock_balances", new=AsyncMock(return_value={}))
        # Nor what a box holds of a smaller unit (test_sold_in_a_smaller_unit, on a database).
        boxes = patch("app.activities.general.modules.inventory.services.small_unit.in_stock", new=AsyncMock(side_effect=lambda db, product, qty, small=False: qty))
        for p in (below, locks, boxes):
            p.start()
            self.addCleanup(p.stop)

    def test_which_changes_move_stock(self):
        taken = [make_item(unit_cost=7.5)]
        for old, new, expected in (
            ("pending", "confirmed", "out"), ("pending", "preparing", "out"),
            ("pending", "completed", "out"), ("cancelled", "confirmed", "out"),
            ("confirmed", "preparing", None), ("preparing", "out_for_delivery", None),
            ("pending", "cancelled", None),
        ):
            self.assertEqual(service.order_stock_change(make_order(status=old, items=[make_item()]), new),
                             expected, (old, new))
        for old in ("confirmed", "preparing", "out_for_delivery", "completed"):
            self.assertEqual(service.order_stock_change(make_order(status=old, items=taken), "cancelled"), "back")
        self.assertIsNone(service.order_stock_change(make_order(status="cancelled", items=taken), "cancelled"))
        # Lines whose product was deleted need no warehouse at all.
        self.assertIsNone(service.order_stock_change(make_order(items=[make_item(product_id=None)]), "confirmed"))

    async def test_cancel_after_preparing_puts_back_where_it_left(self):
        left = uuid.uuid4()
        order = make_order(status="out_for_delivery", items=[make_item(unit_cost=7.5)])
        with patch(_APPLY_MOVEMENT, new=AsyncMock(return_value=(SimpleNamespace(unit_cost=7.5), []))) as am:
            await service.apply_order_stock_effect(db_left_from(left), order, "cancelled",
                                                   warehouse_id=WID, user_id=UID)
        kw = am.call_args.kwargs
        self.assertEqual(kw["warehouse_id"], left)
        self.assertTrue(str(kw["movement_type"]).endswith("return_in"))
        self.assertIsNone(order.items[0].unit_cost)

    async def test_cancel_with_no_known_warehouse_is_a_409(self):
        order = make_order(status="confirmed", items=[make_item(unit_cost=7.5)])
        with patch(_APPLY_MOVEMENT, new=AsyncMock()) as am:
            with self.assertRaises(HTTPException) as ctx:
                await service.apply_order_stock_effect(db_left_from(None), order, "cancelled",
                                                       warehouse_id=None, user_id=UID)
        self.assertEqual(ctx.exception.status_code, 409)
        am.assert_not_called()

    async def test_no_warehouse_is_a_409_that_names_it(self):
        order = make_order(items=[make_item()])
        db = db_order_then_warehouses(order, [])
        user = SimpleNamespace(tenant_id=TID, id=UID, default_warehouse_id=None)
        with self.assertRaises(HTTPException) as ctx:
            await orders.update_order_status(order.id, OrderStatusIn(status="confirmed"), db=db, user=user)
        self.assertEqual((ctx.exception.status_code, ctx.exception.detail), (409, service.NEEDS_WAREHOUSE))

    async def test_a_stopped_default_warehouse_is_not_used(self):
        order = make_order(items=[make_item()])
        other = uuid.uuid4()
        db = db_order_then_warehouses(order, [other])
        user = SimpleNamespace(tenant_id=TID, id=UID, default_warehouse_id=uuid.uuid4())
        with patch(_APPLY_MOVEMENT, new=AsyncMock(return_value=(SimpleNamespace(unit_cost=7.5), []))) as am:
            await orders.update_order_status(order.id, OrderStatusIn(status="confirmed"), db=db, user=user)
        self.assertEqual(am.call_args.kwargs["warehouse_id"], other)
