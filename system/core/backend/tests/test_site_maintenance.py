"""Offline tests for the Website tab's maintenance surface (app/platform/site/maintenance.py):
the list stays inside the caller's workspace, step and cancelled filters and search behave,
an unknown step filter is a 422, create generates an unguessable Crockford code, a foreign
or missing request is a 404, a cancelled request refuses step updates, the step call sets/keeps/clears the two notes,
and cancel is idempotent. Design: docs/studio-maintenance-tracking-design.md."""

import os
import sys
import unittest
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@127.0.0.1/unused")
os.environ.setdefault("SECRET_KEY", "offline-test-not-used-for-signing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException

from app.models.registry import load_all_models

load_all_models()  # mapper configuration cascades across the full registry

from app.platform.site import maintenance
from app.platform.site.maintenance import MaintenanceIn, MaintenanceStepIn, _new_code
from app.platform.site.models import MAINTENANCE_STEPS

TID = uuid.uuid4()


def make_request(**over):
    r = SimpleNamespace(
        id=uuid.uuid4(), tenant_id=TID, tracking_code="MNT-0123ABCD",
        customer_name="عميل", customer_phone="01001234567", device_label="HP EliteBook",
        fault="لا يعمل", step=0, public_note=None, internal_note="داخلي",
        cancelled_at=None, created_at=None, updated_at=None,
    )
    for k, v in over.items():
        setattr(r, k, v)
    return r


def db_returning(value, mode="all"):
    db = AsyncMock()
    result = MagicMock()
    if mode == "all":
        result.scalars.return_value.all.return_value = value
    else:
        result.scalar_one_or_none.return_value = value
    db.execute.return_value = result
    return db


USER = SimpleNamespace(tenant_id=TID)


class CodeTests(unittest.TestCase):
    def test_code_shape_is_unguessable_crockford(self):
        codes = {_new_code() for _ in range(200)}
        self.assertEqual(len(codes), 200)
        for code in codes:
            self.assertRegex(code, r"^MNT-[0-9A-HJKMNP-TV-Z]{8}$")

    def test_the_database_set_updated_at_comes_back_in_the_update_itself(self):
        # The step and cancel answers read updated_at after the commit. Without eager_defaults
        # that read is a lazy load an async session refuses: a 500 after a saved change
        # (the real-session check is test_site_maintenance_pg.py).
        from app.platform.site.models import SiteMaintenanceRequest

        self.assertIs(SiteMaintenanceRequest.__mapper__.eager_defaults, True)


class ListTests(unittest.IsolatedAsyncioTestCase):
    async def test_list_stays_inside_caller_workspace(self):
        db = db_returning([make_request()])
        out = await maintenance.list_maintenance(page=1, page_size=50, db=db, user=USER)
        self.assertEqual(len(out["items"]), 1)
        self.assertEqual(out["items"][0]["tracking_code"], "MNT-0123ABCD")
        self.assertEqual(out["steps"], list(MAINTENANCE_STEPS))
        compiled = str(db.execute.call_args[0][0].compile(compile_kwargs={"literal_binds": True}))
        self.assertIn(TID.hex, compiled.replace("-", ""))

    async def test_step_and_cancelled_filters(self):
        db = db_returning([])
        await maintenance.list_maintenance(step="2", page=1, page_size=50, db=db, user=USER)
        self.assertIn("step = 2", str(db.execute.call_args[0][0].compile(
            compile_kwargs={"literal_binds": True})))
        db = db_returning([])
        await maintenance.list_maintenance(step="cancelled", page=1, page_size=50, db=db, user=USER)
        self.assertIn("cancelled_at IS NOT NULL", str(db.execute.call_args[0][0].compile(
            compile_kwargs={"literal_binds": True})))

    async def test_unknown_step_filter_is_422(self):
        db = db_returning([])
        with self.assertRaises(HTTPException) as ctx:
            await maintenance.list_maintenance(step="hacked", page=1, page_size=50, db=db, user=USER)
        self.assertEqual(ctx.exception.status_code, 422)
        db.execute.assert_not_called()

    async def test_search_covers_code_phone_device(self):
        db = db_returning([])
        await maintenance.list_maintenance(search="MNT", page=1, page_size=50, db=db, user=USER)
        compiled = str(db.execute.call_args[0][0].compile(compile_kwargs={"literal_binds": True}))
        self.assertIn("tracking_code", compiled)
        self.assertIn("customer_phone", compiled)
        self.assertIn("device_label", compiled)


class CreateTests(unittest.IsolatedAsyncioTestCase):
    async def test_create_generates_code_and_starts_at_received(self):
        db = AsyncMock()
        payload = MaintenanceIn(customer_name=" عميل ", customer_phone="0100",
                                device_label="لابتوب", fault="شاشة")
        out = await maintenance.create_maintenance(payload, db=db, user=USER)
        self.assertTrue(out["ok"])
        item = out["item"]
        self.assertRegex(item["tracking_code"], r"^MNT-[0-9A-HJKMNP-TV-Z]{8}$")
        self.assertEqual(item["step"], 0)
        self.assertEqual(item["step_key"], "received")
        self.assertEqual(item["customer_name"], "عميل")  # stripped
        db.add.assert_called_once()
        db.commit.assert_awaited_once()


class StepTests(unittest.IsolatedAsyncioTestCase):
    async def test_step_update(self):
        request = make_request()
        db = db_returning(request, mode="one")
        out = await maintenance.update_maintenance_step(
            request.id, MaintenanceStepIn(step=3), db=db, user=USER)
        self.assertEqual(request.step, 3)
        self.assertEqual(out["item"]["step_key"], "repairing")
        db.commit.assert_awaited_once()

    async def test_missing_or_foreign_request_is_404(self):
        db = db_returning(None, mode="one")
        with self.assertRaises(HTTPException) as ctx:
            await maintenance.update_maintenance_step(
                uuid.uuid4(), MaintenanceStepIn(step=1), db=db, user=USER)
        self.assertEqual(ctx.exception.status_code, 404)
        compiled = str(db.execute.call_args[0][0].compile(compile_kwargs={"literal_binds": True}))
        self.assertIn(TID.hex, compiled.replace("-", ""))

    async def test_step_call_sets_both_notes_trimmed(self):
        request = make_request()
        db = db_returning(request, mode="one")
        out = await maintenance.update_maintenance_step(
            request.id, MaintenanceStepIn(step=2, public_note="  القطعة هتوصل الأحد  ", internal_note=" طلبنا من المورد "),
            db=db, user=USER)
        self.assertEqual(request.public_note, "القطعة هتوصل الأحد")
        self.assertEqual(request.internal_note, "طلبنا من المورد")
        self.assertEqual(out["item"]["public_note"], "القطعة هتوصل الأحد")
        db.commit.assert_awaited_once()

    async def test_omitted_notes_stay_as_they_are(self):
        request = make_request(public_note="قديمة", internal_note="داخلي")
        await maintenance.update_maintenance_step(
            request.id, MaintenanceStepIn(step=1), db=db_returning(request, mode="one"), user=USER)
        self.assertEqual(request.public_note, "قديمة")
        self.assertEqual(request.internal_note, "داخلي")

    async def test_blank_or_null_note_clears_only_that_note(self):
        request = make_request(public_note="قديمة", internal_note="داخلي")
        await maintenance.update_maintenance_step(
            request.id, MaintenanceStepIn(step=1, public_note="   "), db=db_returning(request, mode="one"), user=USER)
        self.assertIsNone(request.public_note)
        self.assertEqual(request.internal_note, "داخلي")
        await maintenance.update_maintenance_step(
            request.id, MaintenanceStepIn(step=1, internal_note=None), db=db_returning(request, mode="one"), user=USER)
        self.assertIsNone(request.internal_note)

    async def test_cancelled_request_keeps_its_notes_when_step_is_refused(self):
        request = make_request(cancelled_at=datetime.now(timezone.utc), public_note="قديمة")
        db = db_returning(request, mode="one")
        with self.assertRaises(HTTPException) as ctx:
            await maintenance.update_maintenance_step(
                request.id, MaintenanceStepIn(step=1, public_note="جديدة"), db=db, user=USER)
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(request.public_note, "قديمة")
        db.commit.assert_not_awaited()

    def test_note_length_is_bounded(self):
        with self.assertRaises(Exception):
            MaintenanceStepIn(step=1, public_note="x" * 2001)
        with self.assertRaises(Exception):
            MaintenanceStepIn(step=1, internal_note="x" * 2001)
        MaintenanceStepIn(step=1, public_note="x" * 2000, internal_note="x" * 2000)

    async def test_cancelled_request_refuses_step_updates(self):
        request = make_request(cancelled_at=datetime.now(timezone.utc))
        db = db_returning(request, mode="one")
        with self.assertRaises(HTTPException) as ctx:
            await maintenance.update_maintenance_step(
                request.id, MaintenanceStepIn(step=1), db=db, user=USER)
        self.assertEqual(ctx.exception.status_code, 400)
        db.commit.assert_not_called()

    async def test_step_values_are_bounded(self):
        with self.assertRaises(Exception):
            MaintenanceStepIn(step=6)


class CancelTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancel_marks_and_is_idempotent(self):
        request = make_request()
        db = db_returning(request, mode="one")
        out = await maintenance.cancel_maintenance(request.id, db=db, user=USER)
        self.assertIsNotNone(request.cancelled_at)
        self.assertTrue(out["item"]["cancelled"])
        db.commit.assert_awaited_once()
        # Second cancel is a no-op.
        db2 = db_returning(request, mode="one")
        await maintenance.cancel_maintenance(request.id, db=db2, user=USER)
        db2.commit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
