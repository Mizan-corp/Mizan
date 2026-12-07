"""The consent block: a per-language notice with a no-JavaScript allow/deny form that posts to
`/site/consent`. The visitor's answer comes back as a cookie, the page route hands it to the
renderer, and the block shows the matching state copy. No inline script and no inline handler:
the published site's CSP is `default-src 'none'`, so a form post is the only way the choice can
be recorded on a page that loads no analytics.
"""

import asyncio

import pytest
from fastapi import HTTPException

from app.framework.manifest import page_problems
from app.platform.site.render import _BASE_CSS, render_document
from website_api.routers.public_pages import CONSENT_COOKIE, set_analytics_consent

LANGS = ("ar", "en")
META = {"canonical": "https://shop.example.test/site/shop/about",
        "titles": {"ar": "من نحن", "en": "About"}}


def _content(**over):
    base = {
        "ar": {"title": "ملفات تعريف الارتباط", "body": "نستخدم تحليلات لقياس الزيارات.",
               "allow_label": "موافق", "deny_label": "رفض",
               "change_label": "يمكنك تغيير اختيارك في أي وقت.",
               "allowed_text": "تم تسجيل موافقتك.", "denied_text": "تم تسجيل رفضك.",
               "unset_text": "لم تحدد اختيارك بعد."},
        "en": {"title": "Cookies", "body": "We use analytics to measure visits.",
               "allow_label": "Allow", "deny_label": "Deny",
               "change_label": "You can change this any time.",
               "allowed_text": "Your consent is recorded.", "denied_text": "Your refusal is recorded.",
               "unset_text": "You have not chosen yet."},
    }
    for lang, patch in over.items():
        base[lang].update(patch)
    return base


def _tree(settings=None, content=None):
    node = {"id": "n_consent01", "type": "consent",
            "settings": {"desktop": dict(settings or {})},
            "content": content if content is not None else _content()}
    return {
        "id": "n_root0001", "type": "section", "settings": {"desktop": {}}, "content": {},
        "children": [{
            "id": "n_col00001", "type": "columns", "settings": {"desktop": {"columns": 1}}, "content": {},
            "children": [{
                "id": "n_column01", "type": "column", "settings": {"desktop": {}}, "content": {},
                "children": [node],
            }],
        }],
    }


def test_the_block_and_its_settings_validate():
    assert page_problems(_tree({"align": "center", "tone": "muted"}), LANGS) == []


def test_an_unknown_align_or_tone_is_refused():
    assert page_problems(_tree({"align": "middle"}), LANGS)
    assert page_problems(_tree({"tone": "neon"}), LANGS)


def test_the_block_renders_a_plain_form_and_loads_no_script():
    html = render_document(_tree(), META, lang="en")
    assert 'class="mz-consent mz-consent-unset"' in html
    assert 'method="post" action="/site/consent"' in html
    assert 'name="choice" value="allow"' in html
    assert 'name="choice" value="deny"' in html
    assert 'name="next" value="/site/shop/about"' in html
    # default-src 'none' means anything script-shaped here would never run.
    assert "<script" not in html
    assert "onclick" not in html


def test_the_state_copy_follows_the_cookie_choice():
    allowed = render_document(_tree(), META, lang="en", consent_choice="allow")
    assert "mz-consent-allowed" in allowed
    assert "Your consent is recorded." in allowed
    assert "Your refusal is recorded." not in allowed

    denied = render_document(_tree(), META, lang="en", consent_choice="deny")
    assert "mz-consent-denied" in denied
    assert "Your refusal is recorded." in denied
    assert "Your consent is recorded." not in denied

    unset = render_document(_tree(), META, lang="en")
    assert "You have not chosen yet." in unset
    assert "Your consent is recorded." not in unset


def test_the_block_keeps_its_own_language_text():
    html = render_document(_tree(), META, lang="ar", consent_choice="deny")
    assert "تم تسجيل رفضك." in html
    assert "Your refusal is recorded." not in html


def test_consent_css_ships_with_the_page():
    assert ".mz-consent{" in _BASE_CSS
    assert ".mz-consent-form" in _BASE_CSS


def _post(choice, next_value="/site/shop/about"):
    return asyncio.run(set_analytics_consent(choice=choice, next=next_value))


def test_a_choice_becomes_a_cookie_and_a_redirect_back():
    response = _post("allow")
    assert response.status_code == 303
    assert response.headers["location"] == "/site/shop/about"
    cookie = response.headers["set-cookie"]
    assert f"{CONSENT_COOKIE}=allow" in cookie
    assert "HttpOnly" not in cookie  # the page route reads it, and nothing else needs it
    assert "Secure" in cookie and "samesite=lax" in cookie.lower()


def test_an_unknown_choice_is_refused():
    with pytest.raises(HTTPException) as exc:
        _post("maybe")
    assert exc.value.status_code == 400


def test_the_redirect_never_leaves_the_site():
    for target in ("https://evil.example", "//evil.example/x", "javascript:alert(1)"):
        assert _post("deny", target).headers["location"] == "/"
