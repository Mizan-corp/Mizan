"""Bounded inline markup in headings (G4 rich text): the accent span, bold, italic and a
line break survive; every other tag, and any tag carrying attributes, escapes; the output
is always balanced so a stored heading can never break the page around it.
"""

from app.platform.site.render import _accented, render_page


def test_the_allowed_inline_set_passes_through():
    assert _accented("عادي <mark>أكسنت</mark>") == "عادي <mark>أكسنت</mark>"
    assert _accented("<strong>عريض</strong> و<em>مائل</em>") == "<strong>عريض</strong> و<em>مائل</em>"
    assert _accented("سطر<br>تاني") == "سطر<br>تاني"
    assert _accented("<b>ب</b><i>م</i>") == "<b>ب</b><i>م</i>"


def test_other_tags_and_attributes_escape():
    assert _accented("<script>x</script>") == "&lt;script&gt;x&lt;/script&gt;"
    # a tag carrying attributes escapes whole, quotes included (html.escape quote=True)
    assert _accented('<mark class="bad">no</mark>') == '&lt;mark class=&quot;bad&quot;&gt;no&lt;/mark&gt;'
    assert _accented('<a href="/x">link</a>') == '&lt;a href=&quot;/x&quot;&gt;link&lt;/a&gt;'
    assert _accented("<div>block</div>") == "&lt;div&gt;block&lt;/div&gt;"


def test_the_output_is_always_balanced():
    assert _accented("<strong>open") == "<strong>open</strong>"
    assert _accented("close</em> only") == "close&lt;/em&gt; only"
    # crossing tags close the inner one first; the leftover closer is printed, not dropped
    assert _accented("<mark>a<strong>b</mark>c</strong>") == "<mark>a<strong>b</strong></mark>c&lt;/strong&gt;"


def test_a_heading_renders_the_inline_markup_inside_its_own_tag():
    tree = {
        "id": "n_root0001", "type": "section", "settings": {"desktop": {}}, "content": {},
        "children": [{
            "id": "n_col00001", "type": "columns", "settings": {"desktop": {"columns": 1}}, "content": {},
            "children": [{
                "id": "n_column01", "type": "column", "settings": {"desktop": {}}, "content": {},
                "children": [{
                    "id": "n_head0001", "type": "heading", "settings": {"desktop": {"level": 2}},
                    "content": {"ar": {"text": "<strong>قوي</strong> و<mark>أكسنت</mark>"}},
                }],
            }],
        }],
    }
    html = render_page(tree, lang="ar")
    assert '<h2 class="mz-heading" dir="auto"><strong>قوي</strong> و<mark>أكسنت</mark></h2>' in html
