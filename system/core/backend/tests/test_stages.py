"""Stages (ERP-GAPS G3, app/framework/stages.py), with no database: every shipped stage set is
well formed, the move rules (forward to a later visible stage, back one with a note, cancel while
open, nothing else), the visitor's rail and the stage a customer reads, and the account orders
block showing the shop's own name for a stage. The database side: erp tests/test_order_stages.py."""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused:unused@127.0.0.1/unused")
os.environ.setdefault("SECRET_KEY", "offline-test-not-used-for-signing")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException

from app.framework import stages as S
from app.framework.manifest import activity_package_problems, stage_set_problems
from app.framework.variants import all_variants


def run(**changes) -> list[dict]:
    """The standard website order stages as a workspace runs them; `changes` per stage id."""
    return [{**st, "hidden": False, "declared": {"name": st["name"], "name_en": st["name_en"], "public": st["public"]},
             **changes.get(st["id"], {})} for st in S.declared("website_order", None)]


class ShippedSets(unittest.TestCase):
    def test_every_variant_ships_well_formed_stage_sets(self):
        seen = 0
        for module_id, variants in all_variants().items():
            for variant_id, v in variants.items():
                for record, stages in (v.get("stages") or {}).items():
                    self.assertEqual(S.check_set(stages), [], (module_id, variant_id, record))
                    self.assertIn(record, S.RECORD_LABELS, (module_id, variant_id, record))
                    if variant_id != "standard":
                        # An activity replaces a set its module declares; it doesn't invent records.
                        self.assertEqual(S.stage_records().get(record), module_id, (variant_id, record))
                    seen += 1
        self.assertGreaterEqual(seen, 1)

    def test_website_orders_keep_their_status_ids(self):
        from app.activities.general.modules.storefront.service import ORDER_STATUSES

        stages = S.declared("website_order", None)
        self.assertEqual(tuple(st["id"] for st in stages), ORDER_STATUSES)
        self.assertTrue(stages[0]["required"])  # where every order starts
        self.assertEqual([st["kind"] for st in stages], ["open", "active", "active", "active", "done", "cancelled"])

    def test_the_checker_refuses_bad_sets(self):
        self.assertTrue(stage_set_problems([]))
        self.assertTrue(stage_set_problems([{"id": "a", "name": "أ"}, {"id": "a", "name": "ب"}]))
        self.assertTrue(stage_set_problems([{"id": "a", "name": "أ", "kind": "finished"}]))
        self.assertTrue(stage_set_problems([{"id": "a", "name": "أ", "public": 0}]))
        self.assertTrue(stage_set_problems([{"id": "a", "name": "أ", "public": True}]))
        self.assertTrue(stage_set_problems([{"id": "a", "name": "أ", "colour": "red"}]))
        self.assertTrue(stage_set_problems([{"id": "done", "name": "خلص", "kind": "done"}]))
        self.assertEqual(stage_set_problems([{"id": "new", "name": "جديد", "kind": "open", "public": 1},
                                             {"id": "done", "name": "خلص", "kind": "done", "notify": True}]), [])

    def test_a_package_variant_ships_stages_only_for_records_its_module_has(self):
        import json

        from app.catalog import activity_package_files
        from app.framework.package import known_catalogue

        known = known_catalogue()
        self.assertEqual(known["stage_records"]["site"], {"website_order"})
        files = activity_package_files("retail", "mizan")
        module = next(n.split("/")[1] for n in files if n.startswith("variants/"))

        def problems(stages):
            variant = {**json.loads(files[f"variants/{module}/variant.json"]), "stages": stages}
            changed = {**files, f"variants/{module}/variant.json": json.dumps(variant).encode()}
            return [p for p in activity_package_problems(changed, known) if f"variants/{module}" in p]

        good = [{"id": "new", "name": "جديد", "kind": "open", "public": 1},
                {"id": "delivered", "name": "اتسلّم", "kind": "done", "public": 2}]
        self.assertTrue(any("no record 'website_order'" in p for p in problems({"website_order": good})))
        self.assertTrue(any("kind" in p for p in problems({"website_order": [{**good[0], "kind": "x"}]})))


class Moves(unittest.TestCase):
    def check(self, stages, current, target, note=None):
        try:
            return S.check_move(stages, current, target, note=note)
        except HTTPException as e:
            return e.status_code

    def test_forward_to_any_later_visible_stage(self):
        st = run()
        self.assertEqual(self.check(st, "pending", "confirmed"), "forward")
        self.assertEqual(self.check(st, "pending", "completed"), "forward")
        self.assertEqual(self.check(st, "confirmed", "out_for_delivery"), "forward")

    def test_back_one_stage_with_a_note_and_never_two(self):
        st = run()
        self.assertEqual(self.check(st, "preparing", "confirmed", "العميل غيّر العنوان"), "back")
        self.assertEqual(self.check(st, "preparing", "confirmed"), 422)
        self.assertEqual(self.check(st, "preparing", "confirmed", "   "), 422)
        self.assertEqual(self.check(st, "out_for_delivery", "confirmed", "سبب"), 409)
        self.assertEqual(self.check(st, "completed", "out_for_delivery", "رجع"), "back")

    def test_cancel_while_open_and_a_cancelled_order_stays_cancelled(self):
        st = run()
        for current in ("pending", "confirmed", "preparing", "out_for_delivery"):
            self.assertEqual(self.check(st, current, "cancelled"), "cancel", current)
        self.assertEqual(self.check(st, "completed", "cancelled"), 409)
        for target in ("pending", "confirmed", "completed"):
            self.assertEqual(self.check(st, "cancelled", target, "سبب"), 409, target)

    def test_unknown_same_and_hidden_targets_are_refused(self):
        st = run(preparing={"hidden": True})
        self.assertEqual(self.check(st, "pending", "shipped"), 422)
        self.assertEqual(self.check(st, "pending", "pending"), 409)
        self.assertEqual(self.check(st, "confirmed", "preparing"), 409)
        # Back one skips the hidden stage; an order still in it moves on.
        self.assertEqual(self.check(st, "out_for_delivery", "confirmed", "سبب"), "back")
        self.assertEqual(self.check(st, "preparing", "out_for_delivery"), "forward")

    def test_an_order_whose_stage_left_the_set_moves_anywhere_visible(self):
        st = run()
        self.assertEqual(self.check(st, "on_hold", "confirmed"), "forward")
        self.assertEqual(self.check(st, "on_hold", "cancelled"), "cancel")


class Customers(unittest.TestCase):
    def test_the_rail_has_one_step_per_public_step(self):
        rail = S.rail(run(), "preparing")
        self.assertEqual([s["step"] for s in rail["steps"]], [1, 2, 3, 4, 5])
        self.assertEqual([s["done"] for s in rail["steps"]], [True, True, False, False, False])
        self.assertTrue(rail["steps"][2]["current"])
        self.assertEqual(rail["label"]["name"], "بيتحضّر")
        self.assertTrue(S.rail(run(), "cancelled")["cancelled"])

    def test_a_stage_kept_from_customers_reads_as_the_one_before(self):
        st = run(preparing={"public": None})
        self.assertEqual(S.for_customer(st, "preparing")["id"], "confirmed")
        self.assertEqual(S.rail(st, "preparing")["label"]["name"], "مؤكد")
        st = run(preparing={"hidden": True})
        self.assertEqual(S.for_customer(st, "preparing")["id"], "confirmed")
        self.assertEqual(S.for_customer(run(), "cancelled")["id"], "cancelled")

    def test_shown_though_the_activity_keeps_it_back_reads_as_the_step_before(self):
        base = [{"id": "new", "name": "جديد", "kind": "open", "public": 1},
                {"id": "checking", "name": "بنراجع", "kind": "active", "public": None},
                {"id": "done", "name": "خلص", "kind": "done", "public": 2}]
        self.assertEqual(S._effective_step(base, 1, None), None)
        self.assertEqual(S._effective_step(base, 1, True), 1)
        self.assertEqual(S._effective_step(base, 2, False), None)

    def test_a_renamed_stage_shows_on_the_account_orders_block(self):
        from app.platform.site.render import render_page

        renamed = run(confirmed={"name": "اتأكد", "name_en": "Accepted"})
        shown = S.for_customer(renamed, "confirmed")
        self.assertTrue(shown["renamed"])
        order = {"order_number": "ORD-2612-0001", "status": "confirmed", "total_amount": 10.0, "created_at": None,
                 "status_shown": shown["id"], "status_names": {"ar": shown["name"], "en": shown["name_en"]}}
        node = {"id": "ord01", "type": "account_orders", "settings": {},
                "content": {"en": {"title": "Your orders", "status_confirmed": "Confirmed"},
                            "ar": {"title": "طلباتي", "status_confirmed": "مؤكد"}}}
        account = {"post_base": "/account/x", "state": "signed_in", "error": False, "name": None, "phone": None,
                   "orders": [order]}
        self.assertIn("Accepted", render_page(node, lang="en", validate=False, account=account))
        html = render_page(node, lang="ar", validate=False, account=account)
        self.assertIn("اتأكد", html)
        self.assertNotIn(">مؤكد<", html)


if __name__ == "__main__":
    unittest.main()
