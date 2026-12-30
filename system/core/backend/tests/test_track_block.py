"""The maintenance_track block (maintenance tracking slice 4, design D4/D5/D6).

Registry validation and the render modes. Live only when a hosting runtime passes the
track dict (post_base): the public visitor route does, so a published page carries a
plain-POST lookup form (code + phone + honeypot, language on the action). A spent lookup
token shows only the public view (device, "Step N of 6", public note, update date); a
failed lookup shows the uniform not-found text. Everywhere else (Studio canvas,
signed-in preview, exports) the same tree renders inert fields that can never post.
"""
import re
import unittest

from app.framework.manifest import PAGE_BLOCKS, page_problems
from app.platform.site.render import TRACK_STEP_LABELS, render_page

POST_BASE = "/track/mysite/repair"


def track_tree(content=None, lang="en", reverse=False):
    desktop = {"reverse": True} if reverse else {}
    return {
        "id": "n_root1", "type": "section", "settings": {"desktop": {}}, "content": {},
        "children": [{
            "id": "n_cols01", "type": "columns", "settings": {"desktop": desktop}, "content": {},
            "children": [{
                "id": "n_col001", "type": "column", "settings": {}, "content": {},
                "children": [{
                    "id": "n_trk001", "type": "maintenance_track",
                    "settings": {"desktop": {}}, "content": {lang: content or {}},
                }],
            }],
        }],
    }


def view(**over):
    base = {"device_label": "HP EliteBook", "step_key": "waiting_parts", "step_position": 3,
            "step_total": 6, "public_note": "Part arrives Sunday", "updated_on": "2026-12-02"}
    base.update(over)
    return base


class TrackBlockTests(unittest.TestCase):
    def test_in_registry_and_validates(self):
        self.assertIn("maintenance_track", PAGE_BLOCKS)
        self.assertEqual(page_problems(track_tree()), [])

    def test_step_labels_cover_the_ladder_in_both_languages(self):
        for lang in ("ar", "en"):
            self.assertEqual(set(TRACK_STEP_LABELS[lang]),
                             {"received", "diagnosis", "waiting_parts", "repairing", "ready", "delivered", "cancelled"})

    def test_inert_without_track_data(self):
        html = render_page(track_tree(), lang="en")
        self.assertIn('mz-form mz-form-inert mz-track', html)
        self.assertNotIn("<form", html)
        self.assertIn("disabled", html)
        self.assertIn("Tracking code", html)
        self.assertIn("Track my device", html)

    def test_live_form_posts_code_and_phone_with_honeypot(self):
        html = render_page(track_tree(), lang="en", track={"post_base": POST_BASE, "result": None})
        self.assertIn(f'<form class="mz-form mz-track" method="post" action="{POST_BASE}?lang=en">', html)
        self.assertIn('name="code"', html)
        self.assertIn('name="phone"', html)
        self.assertIn('name="website"', html)
        self.assertEqual(html.count("required"), 2)

    def test_arabic_defaults(self):
        html = render_page(track_tree(lang="ar"), lang="ar", track={"post_base": POST_BASE})
        self.assertIn("كود التتبع", html)
        self.assertIn("تتبع جهازي", html)
        self.assertIn("?lang=ar", html)

    def test_says_where_the_code_is_and_which_phone_it_goes_with(self):
        for lang, where, phone in (("ar", "مكتوب على إيصال الاستلام، زي <bdi dir=\"ltr\">MNT-7K3Q9X2M</bdi>.", "الرقم اللي سبته لما سلّمت الجهاز."),
                                   ("en", "It’s on the receipt you got, like <bdi dir=\"ltr\">MNT-7K3Q9X2M</bdi>.", "The number you left with the device.")):
            for track in ({"post_base": POST_BASE}, {"post_base": POST_BASE, "not_found": True}):
                html = render_page(track_tree(lang=lang), lang=lang, track=track)
                for field, said in (("code", where), ("phone", phone)):
                    hint = re.search(rf'name="{field}"[^>]* aria-describedby="([^"]+)"', html).group(1)
                    self.assertIn(f'id="{hint}">{said}</p>', html)

    def test_custom_labels_and_escaping(self):
        html = render_page(track_tree({"title": "<b>Track</b>", "code_label": "Code <x>", "submit_label": "Go"}),
                           lang="en", track={"post_base": POST_BASE})
        self.assertNotIn("<b>Track</b>", html)
        self.assertIn("&lt;b&gt;Track&lt;/b&gt;", html)
        self.assertIn("Code &lt;x&gt;", html)

    def test_result_shows_only_the_public_view_in_english(self):
        html = render_page(track_tree(), lang="en", track={"post_base": POST_BASE, "result": view()})
        self.assertIn("HP EliteBook", html)
        self.assertIn("Step 3 of 6 · Waiting for parts", html)
        self.assertIn("Part arrives Sunday", html)
        self.assertIn("Last update: 2 December 2026", html)
        self.assertNotIn("<form", html)
        self.assertNotIn('name="code"', html)

    def test_the_ticket_s_code_is_next_to_the_device(self):
        # A customer with two devices tells them apart by the code they typed.
        html = render_page(track_tree(), lang="en", track={"result": view(tracking_code="MNT-7K3Q9X2M")})
        self.assertIn('<p class="mz-track-device"><bdi>HP EliteBook</bdi> · <bdi class="mz-track-code" dir="ltr">MNT-7K3Q9X2M</bdi></p>',
                      html)
        # Only a code of the tracking code's shape is printed; none, or anything else, prints the device alone.
        for bad in (None, "", "MNT-<b>x</b>", "ORD-2612-0101", 7):
            html = render_page(track_tree(), lang="en", track={"result": view(tracking_code=bad)})
            self.assertIn('<p class="mz-track-device"><bdi>HP EliteBook</bdi></p>', html)
            self.assertNotIn('class="mz-track-code"', html)

    def test_result_in_arabic(self):
        html = render_page(track_tree(lang="ar"), lang="ar", track={"post_base": POST_BASE, "result": view()})
        self.assertIn("الخطوة 3 من 6 · بانتظار قطع غيار", html)
        self.assertIn("آخر تحديث: 2 ديسمبر 2026", html)

    def test_cancelled_shows_no_step_number(self):
        html = render_page(track_tree(), lang="en", track={"result": view(step_key="cancelled", step_position=None)})
        self.assertIn("Cancelled", html)
        self.assertNotIn("Step ", html)

    def test_result_values_are_escaped_and_validated(self):
        html = render_page(track_tree(), lang="en", track={"result": view(
            device_label="<script>x</script>", public_note="<img src=x>", updated_on="2026-13-02")})
        self.assertNotIn("<script>", html)
        self.assertNotIn("<img", html)
        self.assertNotIn("2026-13-02", html)
        self.assertNotIn("Last update", html)

    def test_unknown_step_key_or_non_dict_result_falls_back_to_the_form(self):
        for result in (view(step_key="hacked"), "string", {"device_label": 5, "step_key": "ready"}):
            html = render_page(track_tree(), lang="en", track={"post_base": POST_BASE, "result": result})
            self.assertIn('name="code"', html)

    def test_the_ladder_s_words_are_the_standard_repair_stages_names(self):
        from app.framework import stages as S

        for st in S.declared("repair_ticket", None):
            if st["id"] not in TRACK_STEP_LABELS["ar"]:
                continue  # newer than the ladder: the server always sends its name
            self.assertEqual((TRACK_STEP_LABELS["ar"][st["id"]], TRACK_STEP_LABELS["en"][st["id"]]),
                             (st["name"], st["name_en"]), st["id"])

    def test_the_shop_s_name_for_the_stage_is_what_the_visitor_reads(self):
        # Renamed in Settings › Stages, or an activity's own stage (ERP-GAPS G3).
        renamed = view(step_name="مستنيين القطعة", step_name_en="Part on order")
        self.assertIn("الخطوة 3 من 6 · مستنيين القطعة", render_page(track_tree(lang="ar"), lang="ar", track={"result": renamed}))
        self.assertIn("Step 3 of 6 · Part on order", render_page(track_tree(), lang="en", track={"result": renamed}))
        own = view(step_key="quote_sent", step_name="بانتظار موافقتك على التكلفة",
                   step_name_en="Waiting for your approval of the cost")
        self.assertIn("Step 3 of 6 · Waiting for your approval of the cost",
                      render_page(track_tree(), lang="en", track={"result": own}))
        # Renamed in Arabic only: an English page keeps the ladder's English words, and a stage
        # the ladder doesn't know keeps its Arabic name.
        self.assertIn("Step 3 of 6 · Waiting for parts",
                      render_page(track_tree(), lang="en", track={"result": view(step_name="مستنيين القطعة", step_name_en=None)}))
        self.assertIn("Step 3 of 6 · بانتظار موافقتك",
                      render_page(track_tree(), lang="en", track={"result": view(step_key="quote_sent", step_name="بانتظار موافقتك")}))
        # The shop's words are escaped like every other value.
        html = render_page(track_tree(), lang="en", track={"result": view(step_name_en="<b>x</b>")})
        self.assertNotIn("<b>x</b>", html)
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", html)

    def test_bad_position_shows_the_label_only(self):
        for pos in (0, 7, True, "3", None):
            html = render_page(track_tree(), lang="en", track={"result": view(step_position=pos)})
            self.assertNotIn("Step ", html)
            self.assertIn("Waiting for parts", html)

    def test_not_found_message_default_and_custom(self):
        html = render_page(track_tree(), lang="en", track={"post_base": POST_BASE, "not_found": True})
        self.assertIn('role="alert"', html)
        self.assertIn("could not find a repair", html)
        custom = render_page(track_tree({"not_found_text": "Nope"}), lang="en",
                             track={"post_base": POST_BASE, "not_found": True})
        self.assertIn("Nope", custom)
        self.assertIn('name="code"', custom)

    def test_no_message_without_the_not_found_flag(self):
        html = render_page(track_tree(), lang="en", track={"post_base": POST_BASE, "not_found": False})
        self.assertNotIn('role="alert"', html)

    def test_reversed_columns_keep_the_live_form(self):
        html = render_page(track_tree(reverse=True), lang="en", track={"post_base": POST_BASE})
        self.assertIn(f'action="{POST_BASE}?lang=en"', html)


if __name__ == "__main__":
    unittest.main()
