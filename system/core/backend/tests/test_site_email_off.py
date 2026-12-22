"""The public page opts out of Cloudflare's email obfuscation, whose decoder our CSP blocks."""
from app.platform.site.render import render_document


def page(text):
    return {
        "id": "n_root1", "type": "section", "settings": {"desktop": {}}, "content": {},
        "children": [{
            "id": "n_cols1", "type": "columns", "settings": {"desktop": {"columns": 1}}, "content": {},
            "children": [{"id": "n_col01", "type": "column", "settings": {}, "content": {},
                          "children": [{"id": "n_tx01", "type": "text", "settings": {},
                                        "content": {"en": {"html": f"<p>{text}</p>"}}}]}],
        }],
    }


def test_the_body_is_wrapped_so_addresses_stay_as_written():
    html = render_document(page("Write to info@allwirya.live"), {"titles": {"en": "Hi"}, "languages": ["en"]}, lang="en")
    body = html.split("<body>", 1)[1].split("</body>", 1)[0]
    assert body.startswith("<!--email_off-->")
    assert body.endswith("<!--/email_off-->")
    assert "info@allwirya.live" in body
