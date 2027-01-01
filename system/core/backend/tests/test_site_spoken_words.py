"""The site's own Arabic has one voice (Repairs' list, 30 Dec): a sentence Mizan wrote in written Arabic, saved in a page
built before, is drawn as Mizan writes it today. What the owner wrote stays, and nothing saved changes."""
import copy

from app.platform.site.render import render_document, render_page
from app.platform.site.simple import kit
from app.platform.site.spoken import SPOKEN, spoken

SERVICE = {"items": [{"key": "a" * 32, "name": "صيانة", "description": None, "starting_price": None}]}


def _page(ntype, content):
    return {"id": "n_root01", "type": "section", "settings": {}, "content": {}, "children": [
        {"id": "n_cols01", "type": "columns", "settings": {}, "content": {}, "children": [
            {"id": "n_col001", "type": "column", "settings": {}, "content": {}, "children": [
                {"id": "n_block1", "type": ntype, "settings": {}, "content": content}]}]}]}


def test_an_older_sentence_of_mizans_is_drawn_as_it_is_said_now():
    saved = {"ar": {"title": "اطلب خدمة", "intro": "أخبرنا بما تحتاجه وسنتصل بك.", "phone_label": "رقم الهاتف",
                    "note_label": "ما الذي تحتاجه؟", "submit_label": "إرسال الطلب", "name_label": "اسم حضرتك"}}
    tree = _page("service_request", saved)
    before = copy.deepcopy(tree)
    html = render_page(tree, lang="ar", form_action_base="/forms/site/services", services=SERVICE)
    for words in ("قول لنا محتاج إيه وهنكلمك.", "رقم الموبايل", "محتاج إيه؟", "ابعت الطلب", "اسم حضرتك"):
        assert words in html
    assert not [old for old in SPOKEN if old in html]
    assert tree == before


def test_a_sentence_the_owner_changed_stays_as_he_wrote_it():
    his = "أخبرنا بما تحتاجه وسنتصل بك خلال ساعة."
    html = render_page(_page("service_request", {"ar": {"intro": his}}), lang="ar", form_action_base="/forms/site/services", services=SERVICE)
    assert his in html


def test_the_page_a_device_is_followed_on_has_one_name():
    """The menu, the page, its tab in the browser and the button to it, on a site built when each had its own."""
    theme = {"header": {"brand": "دلتا", "links": [{"href": "/track", "label": "تتبع الصيانة", "labels": {"ar": "تتبع الصيانة", "en": "Track a repair"}}]},
             "footer": {"lines": ["دلتا"], "links": []}, "storefront": {"version": 1}}
    tree = _page("maintenance_track", {"ar": {"title": "تتبع الصيانة"}, "en": {"title": "Track your repair"}})
    for lang, name, olds in (("ar", "تتبع جهازك", ("تتبع الصيانة",)), ("en", "Track your device", ("Track a repair", "Track your repair"))):
        html = render_document(tree, {"titles": {"ar": "تتبع الصيانة", "en": "Track a repair"}, "canonical": "https://shop.example/track", "languages": ["ar", "en"]},
                               theme, lang=lang)
        assert html.count(name) >= 3 and not [old for old in olds if old in html]
    his = {**theme, "header": {"brand": "دلتا", "links": [{"href": "/track", "label": "تتبع الموبايل بتاعك"}]}}
    assert "تتبع الموبايل بتاعك" in render_document(tree, {"titles": {"ar": "موبايلك وصل لفين"}, "canonical": "https://shop.example/track"}, his, lang="ar")


def test_the_presets_say_nothing_the_older_way():
    said = {v for block in kit.PRESETS.values() for lang in ("ar", "en") for v in block[lang].values()} | {v for pair in kit.COPY.values() for v in pair}
    assert said & set(SPOKEN) == set()
    assert [new for new in SPOKEN.values() if spoken(new) != new] == []
