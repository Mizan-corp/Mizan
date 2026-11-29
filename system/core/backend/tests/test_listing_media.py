"""Listing images (SRS MOD-04): the manifest declares an icon and screenshots carried inside
the signed package; submit refuses anything else, and the store only serves declared paths."""
import pytest

from app.platform.marketplace.listings import (
    ICON_MAX_BYTES,
    MAX_SCREENSHOTS,
    SHOT_MAX_BYTES,
    declared_media,
    media_problems,
    media_urls,
)

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
FILES = {
    "manifest.json": b"{}",
    "assets/icon.png": PNG,
    "assets/shots/one.webp": PNG,
    "assets/shots/two.webp": PNG,
}


def test_a_listing_without_media_is_fine():
    assert media_problems({"id": "acme.visits"}, FILES) == []
    assert declared_media({"id": "acme.visits"}) == {"icon": None, "screenshots": []}
    assert media_urls("acme.visits", {}) == {"icon_image": None, "screenshots": []}


def test_a_full_listing_passes_and_gets_urls():
    manifest = {"id": "acme.visits", "icon_image": "assets/icon.png",
                "screenshots": ["assets/shots/one.webp", "assets/shots/two.webp"]}
    assert media_problems(manifest, FILES) == []
    urls = media_urls("acme.visits", manifest)
    assert urls["icon_image"] == "/modules/store/acme.visits/media/assets/icon.png"
    assert urls["screenshots"] == [
        "/modules/store/acme.visits/media/assets/shots/one.webp",
        "/modules/store/acme.visits/media/assets/shots/two.webp",
    ]


@pytest.mark.parametrize("icon_image", [
    "icon.png",                      # outside assets/
    "assets/icon.gif",               # unsupported extension
    "assets/icon.png/extra.png",     # not a real file
    "assets/missing.png",            # not in the package
    42,                              # not a string
])
def test_a_bad_icon_is_refused(icon_image):
    problems = media_problems({"id": "acme.visits", "icon_image": icon_image}, FILES)
    assert problems, icon_image


def test_an_oversized_icon_is_refused():
    files = {**FILES, "assets/big.png": b"\x00" * (ICON_MAX_BYTES + 1)}
    assert media_problems({"id": "acme.visits", "icon_image": "assets/big.png"}, files)


def test_an_oversized_screenshot_is_refused():
    files = {**FILES, "assets/big.png": b"\x00" * (SHOT_MAX_BYTES + 1)}
    assert media_problems({"id": "acme.visits", "screenshots": ["assets/big.png"]}, files)


def test_too_many_screenshots_are_refused():
    shots = [f"assets/s{i}.png" for i in range(MAX_SCREENSHOTS + 1)]
    files = {**FILES, **{s: PNG for s in shots}}
    assert media_problems({"id": "acme.visits", "screenshots": shots}, files)


def test_repeated_screenshots_are_refused():
    assert media_problems({"id": "acme.visits",
                           "screenshots": ["assets/shots/one.webp", "assets/shots/one.webp"]}, FILES)


def test_the_icon_cannot_be_a_screenshot_too():
    assert media_problems({"id": "acme.visits", "icon_image": "assets/icon.png",
                           "screenshots": ["assets/icon.png"]}, FILES)


def test_a_non_list_screenshots_value_is_refused():
    assert media_problems({"id": "acme.visits", "screenshots": "assets/icon.png"}, FILES)


def test_declared_media_ignores_unknown_shapes():
    assert declared_media({"icon_image": 42, "screenshots": "x"}) == {"icon": None, "screenshots": []}
    assert declared_media({"screenshots": ["assets/a.png", 7, None]}) == {
        "icon": None, "screenshots": ["assets/a.png"]}
