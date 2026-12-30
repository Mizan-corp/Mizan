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
from app.framework.manifest import activity_package_problems, one_list_problems, stage_set_problems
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

    def test_no_activity_has_a_repair_stage_of_its_own(self):
        """The ids are one list (S.ONE_LIST): an activity chooses the words, the order and which it shows."""
        for record in S.ONE_LIST:
            module = all_variants()[S.stage_records()[record]]
            everyone = module["standard"]["stages"][record]
            for activity, v in module.items():
                if stages := (v.get("stages") or {}).get(record):
                    self.assertEqual(one_list_problems(stages, everyone), [], (record, activity))
            invented = [*everyone, {"id": "sent_out", "name": "عند ورشة تانية"}]
            self.assertIn("sent_out: not one of", one_list_problems(invented, everyone)[0])
            closed = next(s for s in everyone if s["kind"] == "done")
            reopened = [{**s, "kind": "active"} if s is closed else s for s in everyone]
            self.assertIn("is done in every activity", one_list_problems(reopened, everyone)[0])
            for missing in ([s for s in everyone if s is not closed], [{**s, "shown": False} if s is closed else s for s in everyone]):
                self.assertEqual(one_list_problems(missing, everyone), [f"stage {closed['id']}: every activity shows it"])

    def test_a_stage_an_activity_leaves_out_stays_in_its_place_unshown(self):
        from unittest.mock import patch

        few = [{"id": i, "name": i, "kind": k, "public": n} for i, k, n in (
            ("received", "open", 1), ("repairing", "active", 2), ("ready", "active", 3), ("delivered", "done", 4), ("cancelled", "cancelled", None))]
        with patch("app.framework.stages.variants.variant", return_value={"stages": {"repair_ticket": few}}):
            stages = S.declared("repair_ticket", "salon")
        everyone = [s["id"] for s in S.declared("repair_ticket", None)]
        self.assertEqual([s["id"] for s in stages], everyone)
        self.assertEqual({s["id"]: s["public"] for s in stages if not s["shown"]}, {
            "diagnosis": 1, "quote_sent": 1, "approved": 1, "declined": 1, "waiting_parts": 1, "returned_unrepaired": 4})
        self.assertEqual([s["kind"] for s in stages if s["id"] == "returned_unrepaired"], ["done"])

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
        self.assertTrue(stage_set_problems([{"id": "new", "name": "جديد", "shown": False}]))
        self.assertTrue(stage_set_problems([{"id": "new", "name": "جديد"}, {"id": "b", "name": "ب", "required": True, "shown": False}]))
        self.assertEqual(stage_set_problems([{"id": "new", "name": "جديد", "kind": "open", "public": 1},
                                             {"id": "done", "name": "خلص", "kind": "done", "notify": True}]), [])

    def test_a_package_variant_ships_stages_only_for_records_its_module_has(self):
        import json

        from app.catalog import activity_package_files
        from app.framework.package import known_catalogue

        known = known_catalogue()
        self.assertEqual(known["stage_records"]["site"], {"website_order"})
        self.assertEqual(known["stage_records"]["repairs"], {"repair_ticket"})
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
        # Nor one of its own for a record whose stages are one list everywhere.
        own = json.dumps({"module": "repairs", "stages": {"repair_ticket": good}}).encode()
        self.assertTrue(any("stage new: not one of" in p for p in activity_package_problems({**files, "variants/repairs/variant.json": own}, known)))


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
        # A closed stage is always seen, whatever the workspace stored (sf7).
        self.assertEqual(S._effective_step(base, 2, False), 2)

    def test_customers_always_see_how_a_record_ended(self):
        """Wirya acceptance of #497 (sf7): «ملغي» shipped as kept from customers, and «مكتمل» could be
        kept from them. A closed stage is always seen; declared null, it reads as the step before it,
        and the rail still shows a cancelled record as cancelled, not as a step."""
        st = run()
        self.assertEqual(S.by_id(st, "cancelled")["public"], 5)
        self.assertEqual(S.by_id(st, "completed")["public"], 5)
        rail = S.rail(st, "cancelled")
        self.assertEqual([s["step"] for s in rail["steps"]], [1, 2, 3, 4, 5])
        self.assertTrue(rail["cancelled"])
        self.assertEqual(rail["label"]["name"], "ملغي")
        self.assertEqual(S.for_customer(st, "completed")["id"], "completed")
        base = [{"id": "new", "name": "جديد", "kind": "open", "public": None},
                {"id": "dropped", "name": "اتلغى", "kind": "cancelled", "public": None}]
        self.assertEqual(S._effective_step(base, 1, False), 1)

    def test_the_order_confirmation_says_where_the_order_is(self):
        """The confirmation address opened again later: «ملغي» or «مكتمل» with nothing left to happen
        next; a new order keeps the next steps."""
        from app.platform.site.shop_render import confirmation_html

        conf = {"number": "ORD-2612-0001", "lines": [], "subtotal": "30.00 EGP", "total": "30.00 EGP"}
        for kind, name, name_en in (("cancelled", "ملغي", "Cancelled"), ("done", "مكتمل", "Completed")):
            stage = {"name": name, "name_en": name_en, "kind": kind}
            html = confirmation_html({**conf, "stage": stage}, {"success_message": "هنكلمك نأكد الطلب"}, "ar")
            self.assertIn(f'حالة الطلب: <b dir="auto">{name}</b>', html)
            self.assertNotIn("mz-order-next", html)
            self.assertNotIn("هنكلمك نأكد الطلب", html)
            self.assertIn(f'Order status: <b dir="auto">{name_en}</b>', confirmation_html({**conf, "stage": stage}, {}, "en"))
        fresh = confirmation_html({**conf, "stage": {"name": "جديد", "name_en": "New", "kind": "open"}},
                                  {"success_message": "We will call you"}, "en")
        self.assertIn('Order status: <b dir="auto">New</b>', fresh)
        self.assertIn("mz-order-next", fresh)
        self.assertIn("We will call you", fresh)
        self.assertNotIn("mz-order-stage", confirmation_html(conf, {}, "en"))

    def test_customers_read_a_stage_in_words_meant_for_them(self):
        """A repair shop reads «مستني موافقة العميل»; its customer reads «بانتظار موافقتك على التكلفة»."""
        st = [{**s, "hidden": False} for s in S.declared("repair_ticket", "electronics")]
        theirs = {"name": "بانتظار موافقتك على التكلفة", "name_en": "Waiting for your approval of the cost"}
        self.assertEqual((S.by_id(st, "quote_sent")["name"], S.by_id(st, "quote_sent")["name_en"]),
                         ("مستني موافقة العميل", "Waiting for the customer's approval"))
        shown, rail = S.for_customer(st, "quote_sent"), S.rail(st, "quote_sent")
        self.assertEqual({k: shown[k] for k in theirs}, theirs)
        self.assertEqual(rail["label"], theirs)
        self.assertEqual([s["name"] for s in rail["steps"] if s["current"]], [theirs["name"]])
        # A stage with one name reads the same to both.
        self.assertEqual(S.for_customer(st, "received")["name"], S.by_id(st, "received")["name"])
        self.assertTrue(stage_set_problems([{"id": "a", "name": "أ", "customer_name": ""}]))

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
