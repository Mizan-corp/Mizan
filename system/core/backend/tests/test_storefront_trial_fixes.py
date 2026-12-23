"""Owner trial sf1 fixes at render time, for pages that already exist:
- a product page whose own tree has no main heading makes the product's name its h1;
- the contact_form preset's old owner-facing line («Visitors send a message through this form…»)
  never reaches visitors;
- a title band never sits flush on the content under it."""
import os
import re
import sys
from pathlib import Path

os.environ.setdefault('DATABASE_URL', 'postgresql+asyncpg://unused:unused@127.0.0.1/unused')
os.environ.setdefault('SECRET_KEY', 'offline-test-not-used-for-signing')
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.platform.site import render  # noqa: E402

META = {"canonical": "", "titles": {"ar": "المنتج", "en": "Product"}, "languages": ["ar", "en"], "default_language": "ar"}


def node(nid, ntype, content=None, level=None, children=None):
    settings = {"desktop": {"level": level}} if level else {"desktop": {}}
    out = {"id": nid, "type": ntype, "settings": settings, "content": content or {}}
    if children is not None:
        out["children"] = children
    return out


def product_page(level=3):
    return node("n_root000001", "section", children=[node("n_row0000001", "columns", children=[
        node("n_col0000001", "column", children=[
            node("n_name000001", "heading", {"ar": {"text": "ماوس لوجيتك B100"}, "en": {"text": "Logitech B100"}}, level=level),
            node("n_price00001", "text", {"ar": {"html": "<p>265 ج.م</p>"}}),
            node("n_other00001", "heading", {"ar": {"text": "منتجات شبهه"}}, level=2)])])])


def main(html):
    return html.split("<body>")[1]


def test_a_product_page_without_a_main_heading_makes_the_name_its_h1():
    html = main(render.render_document(product_page(), META, lang="ar", route_kind="p"))
    assert html.count("<h1") == 1
    assert '<h1 class="mz-heading mz-heading-product" dir="auto">ماوس لوجيتك B100</h1>' in html
    assert '<h2 class="mz-heading" dir="auto">منتجات شبهه</h2>' in html


def test_only_product_routes_and_only_pages_with_no_h1_change():
    assert "<h1" not in main(render.render_document(product_page(), META, lang="ar"))
    own = main(render.render_document(product_page(level=1), META, lang="ar", route_kind="p"))
    assert own.count("<h1") == 1 and "mz-heading-product" not in own
    notice = main(render.render_document(product_page(), META, lang="ar", route_kind="p", notice=True))
    assert "mz-heading-product" not in notice


def test_the_old_owner_facing_contact_line_reads_as_the_visitor_line():
    for lang, old in (("en", "<p>Visitors send a message through this form; you read every message in the Website tab.</p>"),
                      ("ar", "<p>يرسل الزوار رسائلهم من هذا النموذج، وتقرأ كل رسالة في تاب الموقع.</p>"),
                      ("en", "<p>Visitors send a message through the form below; you read every message in the Website tab.</p>")):
        tree = node("n_root000001", "section", children=[node("n_row0000001", "columns", children=[
            node("n_col0000001", "column", children=[node("n_text000001", "text", {lang: {"html": old}})])])])
        html = main(render.render_document(tree, META, lang=lang))
        assert "Website tab" not in html and "تاب الموقع" not in html
        assert render.VISITOR_CONTACT_LINE[lang] in html
    # Anything else the owner wrote is left exactly as written.
    tree = node("n_root000001", "section", children=[node("n_row0000001", "columns", children=[
        node("n_col0000001", "column", children=[node("n_text000001", "text", {"en": {"html": "<p>Visitors send us photos.</p>"}})])])])
    assert "<p>Visitors send us photos.</p>" in render.render_document(tree, META, lang="en")


def test_kit_and_studio_presets_carry_the_visitor_line():
    from app.platform.site.simple import kit
    assert kit.PRESETS["contact_text"]["en"]["html"] == render.VISITOR_CONTACT_LINE["en"]
    assert kit.PRESETS["contact_text"]["ar"]["html"] == render.VISITOR_CONTACT_LINE["ar"]


def test_a_band_never_sits_flush_on_the_content_under_it():
    css = render.STOREFRONT_CSS
    assert re.search(r'\.mz-section:not\(\[class\*="mz-gap-"\]\)>\.mz-node:has\(\.mz-band\)\+\.mz-node\{margin-top:24px\}', css)
