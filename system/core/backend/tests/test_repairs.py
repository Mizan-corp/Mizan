"""Offline tests for repair tickets (the repairs module):
the list stays inside the caller's workspace, stage filters and search behave, an unknown stage
filter is a 422, create generates an unguessable Crockford code and starts at the first stage with
the fields' values checked, a foreign or missing request is a 404, a move follows the stage rules
(forward, back one with a new note, cancel; a cancelled request moves no more) and sets, keeps or
clears the two notes, cancel is idempotent, and a sensitive field's value is masked.
Design: docs/studio-maintenance-tracking-design.md; stages: app/framework/stages.py (ERP-GAPS G3)."""

import os
import sys
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@127.0.0.1/unused")
os.environ.setdefault("SECRET_KEY", "offline-test-not-used-for-signing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException

from app.models.registry import load_all_models

load_all_models()  # mapper configuration cascades across the full registry

from app.framework import stages as S
from app.activities.general.modules.repairs import router as api
from app.activities.general.modules.repairs import service, tracking
from app.activities.general.modules.repairs.schemas import CancelIn, StageMoveIn, TicketIn
from app.activities.general.modules.repairs.service import LADDER, new_code

TID = uuid.uuid4()


def run(record="repair_ticket", activity=None, **changes) -> list[dict]:
    """A record's declared stages as a workspace runs them; `changes` per stage id."""
    return [{**st, "hidden": not st["shown"], "declared": {"name": st["name"], "name_en": st["name_en"], "public": st["public"]},
             "changed": False, **changes.get(st["id"], {})} for st in S.declared(record, activity)]


STANDARD = run()
SERIAL = {"key": "serial", "label": "السيريال أو IMEI", "type": "text", "searchable": True, "sensitive": False,
          "hidden": False, "required": False, "public": False}


def make_request(**over):
    r = SimpleNamespace(
        id=uuid.uuid4(), tenant_id=TID, tracking_code="MNT-0123ABCD",
        customer_name="عميل", customer_phone="01001234567", device_label="HP EliteBook",
        fault="لا يعمل", step=0, stage="received", public_note=None, internal_note="داخلي",
        cancelled_at=None, created_at=None, updated_at=None, unbilled_at=None, warehouse_id=None, extra={},
        warranty_days=None, warranty_until=None, returned_from=None, returned_covered=None,
    )
    for k, v in over.items():
        setattr(r, k, v)
    return r


def db_returning(value, mode="all"):
    db = AsyncMock()
    db.add = MagicMock()
    result = MagicMock()
    if mode == "all":
        result.scalars.return_value.all.return_value = value
    else:
        result.scalar_one_or_none.return_value = value
    db.execute.return_value = result
    db.scalars.return_value = MagicMock(all=MagicMock(return_value=[]))  # no ticket at a hidden stage
    return db


USER = SimpleNamespace(tenant_id=TID, id=uuid.uuid4(), full_name="صاحب المحل")


class TrackingDayTests(unittest.TestCase):
    def test_a_move_just_after_midnight_has_the_new_day(self):
        moved = datetime(2026, 12, 31, 22, 30, tzinfo=timezone.utc)  # 00:30 on 1 January in Cairo
        self.assertEqual(tracking.public_view(run(), "received", False, "iPhone 13", None, moved)["updated_on"], "2027-01-01")


class Workspace(unittest.IsolatedAsyncioTestCase):
    """The workspace's stages and fields, without a database; stage events are recorded."""
    stages = STANDARD
    fields: list = []
    label_from: list = []

    def setUp(self):
        def mask(extra):
            return extra and {k: ("••••" if k == "device_password" else v) for k, v in extra.items()}

        self.patches = [patch.object(service, "stages_of", AsyncMock(return_value=self.stages)),
                        patch.object(service, "fields_of", AsyncMock(return_value=self.fields)),
                        patch.object(service.B, "of_shop", AsyncMock(return_value=[])),
                        patch.object(service.W, "usual", AsyncMock(return_value=None)),
                        patch.object(service.R, "codes", AsyncMock(return_value={})),
                        patch.object(service.R, "any_covered", AsyncMock(return_value=False)),
                        patch.object(service.F, "masker", AsyncMock(return_value=mask)),
                        patch.object(service, "label_from", AsyncMock(return_value=self.label_from)),
                        patch("app.framework.events.notify", AsyncMock()),
                        patch.object(service, "workspace_activity", AsyncMock(return_value=None))]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()

    def events(self, db) -> list:
        return [c.args[0] for c in db.add.call_args_list if isinstance(c.args[0], S.StageEvent)]


class CodeTests(unittest.TestCase):
    def test_code_shape_is_unguessable_crockford(self):
        codes = {new_code() for _ in range(200)}
        self.assertEqual(len(codes), 200)
        for code in codes:
            self.assertRegex(code, r"^MNT-[0-9A-HJKMNP-TV-Z]{8}$")

    def test_the_database_set_updated_at_comes_back_in_the_update_itself(self):
        # The stage and cancel answers read updated_at after the commit. Without eager_defaults
        # that read is a lazy load an async session refuses: a 500 after a saved change
        # (the real-session check is test_repairs_pg.py).
        from app.activities.general.modules.repairs.models import RepairTicket

        self.assertIs(RepairTicket.__mapper__.eager_defaults, True)

    def test_the_standard_stages_shown_are_the_old_ladder_a_device_given_back_unrepaired_and_cancelled(self):
        shown = [s for s in STANDARD if s["shown"]]
        self.assertEqual([s["id"] for s in shown], [*LADDER, "returned_unrepaired", "cancelled"])
        # «ملغي» is declared null; a closed stage is always seen, as the step before it (#519, sf7).
        self.assertEqual([s["public"] for s in shown], [1, 2, 3, 4, 5, 6, 6, 6])
        self.assertEqual(service.step_of(STANDARD, "repairing"), 3)


class ListTests(Workspace):
    fields = [SERIAL]

    async def test_list_stays_inside_caller_workspace_and_carries_the_stages(self):
        db = db_returning([make_request(stage="waiting_parts", step=2)])
        out = await api.list_tickets(page=1, page_size=50, db=db, user=USER)
        self.assertEqual(len(out["items"]), 1)
        item = out["items"][0]
        self.assertEqual((item["tracking_code"], item["stage"], item["step_key"]), ("MNT-0123ABCD", "waiting_parts", "waiting_parts"))
        self.assertEqual([s["id"] for s in out["stages"]], [s["id"] for s in STANDARD])
        self.assertEqual(out["fields"], [SERIAL])
        self.assertEqual(out["label_from"], [])
        # Where it may go: on, back one (with a note), or cancelled.
        self.assertEqual({m["id"]: m["how"] for m in item["moves"]},
                         {"repairing": "forward", "ready": "forward", "delivered": "forward", "returned_unrepaired": "forward",
                          "diagnosis": "back", "cancelled": "cancel"})
        compiled = str(db.execute.call_args[0][0].compile(compile_kwargs={"literal_binds": True}))
        self.assertIn(TID.hex, compiled.replace("-", ""))

    async def test_stage_filter(self):
        db = db_returning([])
        await api.list_tickets(stage="repairing", page=1, page_size=50, db=db, user=USER)
        self.assertIn("stage = 'repairing'", str(db.execute.call_args[0][0].compile(
            compile_kwargs={"literal_binds": True})))

    async def test_unknown_stage_filter_is_422(self):
        db = db_returning([])
        with self.assertRaises(HTTPException) as ctx:
            await api.list_tickets(stage="hacked", page=1, page_size=50, db=db, user=USER)
        self.assertEqual(ctx.exception.status_code, 422)
        db.execute.assert_not_called()

    async def test_search_covers_code_phone_device_and_searchable_fields(self):
        db = db_returning([])
        await api.list_tickets(search="MNT", page=1, page_size=50, db=db, user=USER)
        compiled = str(db.execute.call_args[0][0].compile(compile_kwargs={"literal_binds": True}))
        for column in ("tracking_code", "customer_phone", "device_label", "extra ->> 'serial'"):
            self.assertIn(column, compiled)

    async def test_a_sensitive_value_is_masked(self):
        db = db_returning([make_request(extra={"device_password": "1234", "serial": "SN1"})])
        out = await api.list_tickets(page=1, page_size=50, db=db, user=USER)
        self.assertEqual(out["items"][0]["extra"], {"device_password": "••••", "serial": "SN1"})


class CreateTests(Workspace):
    async def test_create_generates_code_and_starts_at_the_first_stage(self):
        db = db_returning(None, mode="one")
        payload = TicketIn(customer_name=" عميل ", customer_phone="01001234567",
                                device_label="لابتوب", fault="شاشة")
        with patch.object(service.F, "clean_extra", AsyncMock(return_value={})):
            out = await api.create_ticket(payload, db=db, user=USER)
        self.assertTrue(out["ok"])
        item = out["item"]
        self.assertRegex(item["tracking_code"], r"^MNT-[0-9A-HJKMNP-TV-Z]{8}$")
        self.assertEqual((item["stage"], item["step"]), ("received", 0))
        self.assertEqual(item["customer_name"], "عميل")  # stripped
        db.add.assert_called_once()
        db.commit.assert_awaited_once()

    async def test_the_fields_values_are_checked_and_stored(self):
        db = db_returning(None, mode="one")
        cleaned = {"serial": "SN1", "device_password": "1234"}
        payload = TicketIn(customer_name="عميل", customer_phone="01001234567", device_label="لابتوب",
                                extra={"serial": " SN1 ", "device_password": "1234"})
        with patch.object(service.F, "clean_extra", AsyncMock(return_value=cleaned)) as clean:
            out = await api.create_ticket(payload, db=db, user=USER)
        self.assertEqual(clean.await_args.args[1:3], ("repair_ticket", {"serial": " SN1 ", "device_password": "1234"}))
        self.assertEqual(db.add.call_args.args[0].extra, cleaned)
        self.assertEqual(out["item"]["extra"], {"serial": "SN1", "device_password": "••••"})

    async def test_a_blank_device_line_needs_something_to_build_it_from(self):
        db = db_returning(None, mode="one")
        payload = TicketIn(customer_name="عميل", customer_phone="01001234567", device_label="  ")
        with patch.object(service.F, "clean_extra", AsyncMock(return_value={})):
            with self.assertRaises(HTTPException) as ctx:
                await api.create_ticket(payload, db=db, user=USER)
        self.assertEqual((ctx.exception.status_code, ctx.exception.detail), (422, service.NO_DEVICE))
        db.add.assert_not_called()

    async def test_a_bad_value_is_refused_before_anything_is_saved(self):
        db = db_returning(None, mode="one")
        payload = TicketIn(customer_name="عميل", customer_phone="01001234567", device_label="لابتوب", extra={"x": 1})
        with patch.object(service.F, "clean_extra", AsyncMock(side_effect=HTTPException(422, "حقل غير معروف: x"))):
            with self.assertRaises(HTTPException) as ctx:
                await api.create_ticket(payload, db=db, user=USER)
        self.assertEqual(ctx.exception.status_code, 422)
        db.add.assert_not_called()


class StageTests(Workspace):
    async def test_moving_forward_records_the_move(self):
        request = make_request(stage="waiting_parts", step=2)
        db = db_returning(request, mode="one")
        out = await api.move_ticket(
            request.id, StageMoveIn(stage="ready", public_note="جاهز"), db=db, user=USER)
        self.assertEqual((request.stage, request.step), ("ready", 4))
        self.assertEqual(out["item"]["stage"], "ready")
        [event] = self.events(db)
        self.assertEqual((event.from_stage, event.to_stage, event.public_note, event.user_name),
                         ("waiting_parts", "ready", "جاهز", "صاحب المحل"))
        db.commit.assert_awaited_once()

    async def test_missing_or_foreign_request_is_404(self):
        db = db_returning(None, mode="one")
        with self.assertRaises(HTTPException) as ctx:
            await api.move_ticket(uuid.uuid4(), StageMoveIn(stage="diagnosis"), db=db, user=USER)
        self.assertEqual(ctx.exception.status_code, 404)
        compiled = str(db.execute.call_args[0][0].compile(compile_kwargs={"literal_binds": True}))
        self.assertIn(TID.hex, compiled.replace("-", ""))

    async def test_moving_back_needs_a_new_note(self):
        request = make_request(stage="repairing", step=3, internal_note="داخلي")
        # The note it already has, sent back as it is, isn't a reason.
        with self.assertRaises(HTTPException) as ctx:
            await api.move_ticket(
                request.id, StageMoveIn(stage="waiting_parts", internal_note="داخلي"),
                db=db_returning(request, mode="one"), user=USER)
        self.assertEqual((ctx.exception.status_code, ctx.exception.detail), (422, S.NOTE_NEEDED))
        self.assertEqual(request.stage, "repairing")
        db = db_returning(request, mode="one")
        await api.move_ticket(
            request.id, StageMoveIn(stage="waiting_parts", internal_note="القطعة طلعت غلط"), db=db, user=USER)
        self.assertEqual((request.stage, request.step, request.internal_note), ("waiting_parts", 2, "القطعة طلعت غلط"))
        self.assertEqual(self.events(db)[0].internal_note, "القطعة طلعت غلط")

    async def test_more_than_one_back_is_refused(self):
        request = make_request(stage="repairing", step=3)
        with self.assertRaises(HTTPException) as ctx:
            await api.move_ticket(
                request.id, StageMoveIn(stage="received", internal_note="غلط"),
                db=db_returning(request, mode="one"), user=USER)
        self.assertEqual(ctx.exception.status_code, 409)

    async def test_the_same_stage_only_saves_the_notes(self):
        request = make_request(stage="diagnosis", step=1)
        db = db_returning(request, mode="one")
        await api.move_ticket(
            request.id, StageMoveIn(stage="diagnosis", public_note="  القطعة هتوصل الأحد  ", internal_note=" طلبنا من المورد "),
            db=db, user=USER)
        self.assertEqual((request.public_note, request.internal_note), ("القطعة هتوصل الأحد", "طلبنا من المورد"))
        self.assertEqual(self.events(db), [])
        db.commit.assert_awaited_once()

    async def test_omitted_notes_stay_and_blank_or_null_clears_only_that_note(self):
        request = make_request(public_note="قديمة", internal_note="داخلي")
        await api.move_ticket(
            request.id, StageMoveIn(stage="diagnosis"), db=db_returning(request, mode="one"), user=USER)
        self.assertEqual((request.public_note, request.internal_note), ("قديمة", "داخلي"))
        await api.move_ticket(
            request.id, StageMoveIn(stage="diagnosis", public_note="   "), db=db_returning(request, mode="one"), user=USER)
        self.assertEqual((request.public_note, request.internal_note), (None, "داخلي"))
        await api.move_ticket(
            request.id, StageMoveIn(stage="diagnosis", internal_note=None), db=db_returning(request, mode="one"), user=USER)
        self.assertIsNone(request.internal_note)

    async def test_a_cancelled_request_moves_no_more_and_keeps_its_notes(self):
        request = make_request(stage="cancelled", cancelled_at=datetime.now(timezone.utc), public_note="قديمة")
        db = db_returning(request, mode="one")
        with self.assertRaises(HTTPException) as ctx:
            await api.move_ticket(
                request.id, StageMoveIn(stage="diagnosis", public_note="جديدة"), db=db, user=USER)
        self.assertEqual(ctx.exception.status_code, 409)
        self.assertEqual(request.public_note, "قديمة")
        db.commit.assert_not_awaited()

    async def test_a_hidden_or_unknown_stage_is_refused(self):
        with patch.object(service, "stages_of", AsyncMock(return_value=run(diagnosis={"hidden": True}))):
            request = make_request()
            with self.assertRaises(HTTPException) as ctx:
                await api.move_ticket(
                    request.id, StageMoveIn(stage="diagnosis"), db=db_returning(request, mode="one"), user=USER)
            self.assertEqual((ctx.exception.status_code, ctx.exception.detail), (409, S.HIDDEN))
        with self.assertRaises(HTTPException) as ctx:
            await api.move_ticket(
                request.id, StageMoveIn(stage="nowhere"), db=db_returning(request, mode="one"), user=USER)
        self.assertEqual(ctx.exception.status_code, 422)

    def test_note_length_is_bounded(self):
        with self.assertRaises(Exception):
            StageMoveIn(stage="ready", public_note="x" * 2001)
        with self.assertRaises(Exception):
            StageMoveIn(stage="ready", internal_note="x" * 2001)
        with self.assertRaises(Exception):
            StageMoveIn(stage="Ready; drop")
        StageMoveIn(stage="ready", public_note="x" * 2000, internal_note="x" * 2000)


@patch.object(service.parts, "check_closing", AsyncMock())  # erp/backend/tests/test_repairs_deposit.py has its rules
class ElectronicsStageTests(Workspace):
    """The electronics activity's own stages: the quote waits on the customer, and `step` keeps
    the place of each stage's public step."""
    stages = run(activity="electronics")

    async def test_the_activity_stages_drive_the_moves(self):
        request = make_request(stage="diagnosis", step=1)
        db = db_returning(request, mode="one")
        await api.move_ticket(request.id, StageMoveIn(stage="quote_sent"), db=db, user=USER)
        self.assertEqual((request.stage, request.step), ("quote_sent", 2))
        await api.move_ticket(request.id, StageMoveIn(stage="returned_unrepaired"),
                                           db=db_returning(request, mode="one"), user=USER)
        self.assertEqual((request.stage, request.step), ("returned_unrepaired", 5))
        # Done: only one back, with a note; no cancel.
        with self.assertRaises(HTTPException) as ctx:
            await api.cancel_ticket(request.id, db=db_returning(request, mode="one"), user=USER)
        self.assertEqual(ctx.exception.status_code, 409)


# The ticket's parts and invoice have their own rules, against the database: erp/backend/tests/test_repairs_bill.py.
@patch.object(service.parts, "check_closing", AsyncMock())
class CancelTests(Workspace):
    async def test_cancel_moves_to_the_cancelled_stage_and_is_idempotent(self):
        request = make_request(stage="repairing", step=3)
        db = db_returning(request, mode="one")
        out = await api.cancel_ticket(
            request.id, CancelIn(internal_note="العميل رجع في كلامه"), db=db, user=USER)
        self.assertIsNotNone(request.cancelled_at)
        self.assertEqual((request.stage, request.step), ("cancelled", 3))
        self.assertTrue(out["item"]["cancelled"])
        [event] = self.events(db)
        self.assertEqual((event.from_stage, event.to_stage, event.internal_note), ("repairing", "cancelled", "العميل رجع في كلامه"))
        db.commit.assert_awaited_once()
        # Second cancel is a no-op.
        db2 = db_returning(request, mode="one")
        await api.cancel_ticket(request.id, db=db2, user=USER)
        db2.commit.assert_not_called()
        self.assertEqual(self.events(db2), [])



class HistoryTests(Workspace):
    """sf7 (Wirya acceptance of #497): a ticket from before v167 has no moves recorded. The history says
    when this database began recording them and whether the ticket is older."""

    async def test_the_history_says_when_it_starts_and_whether_the_ticket_is_older(self):
        self.assertEqual(S.HISTORY_FROM["repair_ticket"], "v167_repair_ticket_stages")
        since = datetime(2026, 12, 25, 5, 58, tzinfo=timezone.utc)
        for created, older in ((since - timedelta(days=3), True), (since + timedelta(hours=1), False)):
            with patch.object(service, "own_ticket", AsyncMock(return_value=make_request(created_at=created))), \
                    patch.object(S, "history", AsyncMock(return_value=[])), \
                    patch.object(service.B, "moves", AsyncMock(return_value=[])), \
                    patch.object(S, "history_start", AsyncMock(return_value=since)) as start, \
                    patch.object(service.countries, "workspace_time_zone", AsyncMock(return_value="Africa/Cairo")):
                out = await api.ticket_history(uuid.uuid4(), db=AsyncMock(), user=USER)
            self.assertEqual(out, {"items": [], "branches": [], "since": since.isoformat(), "older": older, "time_zone": "Africa/Cairo"})
            self.assertEqual(start.await_args.args[1], "repair_ticket")


class DeviceLineTests(Workspace):
    """The clerk types the device once: the activity names the fields the line is built from."""
    label_from = ["brand", "model"]

    async def test_a_blank_device_line_is_the_brand_and_model(self):
        db = db_returning(None, mode="one")
        payload = TicketIn(customer_name="عميل", customer_phone="01001234567", extra={"brand": "Lenovo", "model": "IdeaPad 3"})
        with patch.object(service.F, "clean_extra", AsyncMock(return_value={"brand": " Lenovo ", "model": "IdeaPad 3"})):
            out = await api.create_ticket(payload, db=db, user=USER)
        self.assertEqual(out["item"]["device_label"], "Lenovo IdeaPad 3")
        # Only the brand typed: the line is the brand.
        with patch.object(service.F, "clean_extra", AsyncMock(return_value={"brand": "HP"})):
            out = await api.create_ticket(payload, db=db_returning(None, mode="one"), user=USER)
        self.assertEqual(out["item"]["device_label"], "HP")

    async def test_a_typed_device_line_is_kept(self):
        payload = TicketIn(customer_name="عميل", customer_phone="01001234567", device_label=" لابتوب الشغل ",
                                extra={"brand": "Lenovo"})
        with patch.object(service.F, "clean_extra", AsyncMock(return_value={"brand": "Lenovo"})):
            out = await api.create_ticket(payload, db=db_returning(None, mode="one"), user=USER)
        self.assertEqual(out["item"]["device_label"], "لابتوب الشغل")


class LabelFromTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_shown_text_fields_that_are_not_sensitive_build_the_line(self):
        fields = [{"key": "brand", "type": "text", "sensitive": False}, {"key": "model", "type": "text", "sensitive": False},
                  {"key": "device_password", "type": "text", "sensitive": True},
                  {"key": "device_type", "type": "choice", "sensitive": False}]
        named = ["brand", "device_password", "device_type", "gone", 3, "model"]
        with patch.object(service, "workspace_activity", AsyncMock(return_value="electronics")), \
                patch("app.framework.variants.setting", MagicMock(return_value=named)) as setting:
            self.assertEqual(await service.label_from(AsyncMock(), fields), ["brand", "model"])
        self.assertEqual(setting.call_args.args[:3], ("repairs", "device_label_from", "electronics"))
        with patch.object(service, "workspace_activity", AsyncMock(return_value=None)):
            self.assertEqual(await service.label_from(AsyncMock(), fields), [])


if __name__ == "__main__":
    unittest.main()
