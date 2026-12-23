"""Pages offered the title band (ADR-020 D9, owner trial sf1): a page whose first heading is its
main heading gets the band, whether or not that heading is the page's name (the policies page's
«سياسات وريا»), and whether or not its card holds more under it."""
import os
import sys
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.framework.manifest import page_problems  # noqa: E402
from app.platform.site import render  # noqa: E402
from app.platform.site.simple.titles import band_card, with_band  # noqa: E402


def heading(nid, text, level=1):
    return {"id": nid, "type": "heading", "settings": {"desktop": {"level": level}}, "content": {"ar": {"text": text}}}


def text(nid, html):
    return {"id": nid, "type": "text", "settings": {"desktop": {}}, "content": {"ar": {"html": html}}}


def page(column_children):
    return {"id": "n_root000001", "type": "section", "settings": {"desktop": {}}, "content": {}, "children": [
        {"id": "n_row0000001", "type": "columns", "settings": {"desktop": {"columns": 1}}, "content": {}, "children": [
            {"id": "n_col0000001", "type": "column", "settings": {"desktop": {"padding": "l", "background": "card"}},
             "content": {}, "children": column_children}]}]}


def test_policies_card_with_its_own_heading_and_sections_gets_a_band_row_of_its_own():
    tree = page([heading("n_h1policies", "سياسات وريا"), heading("n_h2shipping", "الشحن والتوصيل", 2),
                 text("n_txshipping", "<p>التوصيل داخل السويس.</p>")])
    found = band_card(tree, {"ar": "السياسات"})
    assert found["alone"] is False
    assert found["band"] == {"ar": {"title": "سياسات وريا"}}
    out = with_band(tree, found)
    assert page_problems(out, ("en", "ar")) == []
    band = out["children"][0]["children"][0]["children"][0]
    assert band["type"] == "page_band" and band["content"] == {"ar": {"title": "سياسات وريا"}}
    card = out["children"][1]["children"][0]
    assert [k["id"] for k in card["children"]] == ["n_h2shipping", "n_txshipping"]
    html = render.render_document(out, {"canonical": "", "titles": {"ar": "السياسات"}, "languages": ["ar"],
                                        "default_language": "ar"}, lang="ar")
    assert html.count("<h1") == 1 and '<h1 dir="auto">سياسات وريا</h1>' in html


def test_a_card_holding_only_the_page_name_becomes_the_band_and_prints_the_page_title():
    tree = page([heading("n_h1about0001", "من نحن")])
    found = band_card(tree, {"ar": "من نحن"})
    assert (found["alone"], found["band"]) == (True, {})
    out = with_band(tree, found)
    assert out["children"][0]["children"][0]["children"][0]["type"] == "page_band"
    assert out["children"][0]["children"][0]["settings"] == {"desktop": {"padding": "none"}}


def test_pages_that_open_with_a_band_or_a_smaller_heading_are_not_offered():
    assert band_card(page([heading("n_h2xxxxxxxx", "x", 2)]), {"ar": "x"}) is None
    assert band_card({**page([]), "children": [{"id": "n_bandxxxxxxx", "type": "page_band", "settings": {}, "content": {}}]},
                     {"ar": "x"}) is None
