"""Admin layout studio (step 7): overrides apply over activity defaults, the workspace layout
still wins, drafts validate like any builder layout, and unknown activities/roles refuse."""
import pytest
from fastapi import HTTPException

from app.framework import screens
from app.platform.layout_studio import service

ALL_PERMS = frozenset({"*"})
CORE_SCREEN = "core.home"
CORE_SCREEN_2 = "core.archive"


def test_apply_override_replaces_only_given_keys():
    base = {"home": "a", "menu": [1], "dashboard": [2]}
    out = service.apply_override(base, {"menu": [3]})
    assert out == {"home": "a", "menu": [3], "dashboard": [2]}
    assert base["menu"] == [1]  # the input is not mutated
    assert service.apply_override(base, None) is base


def test_resolve_applies_activity_override():
    base = screens.resolve({}, "retail", "cashier", ALL_PERMS, ["core"])
    override = {"home": CORE_SCREEN,
                "menu": [{"id": "main", "label": "رئيسي", "items": [{"screen": CORE_SCREEN}]}],
                "dashboard": []}
    out = screens.resolve({}, "retail", "cashier", ALL_PERMS, ["core"], activity_override=override)
    assert [g["id"] for g in out["menu"]] == ["main"]
    assert [i["id"] for g in out["menu"] for i in g["items"]] == [CORE_SCREEN]
    assert out["dashboard"] == []
    assert out["home"] == "/"  # core.home's path
    assert out["home"] != base["home"] or base["home"] == "/"


def test_override_keys_left_out_fall_back_to_the_file():
    override = {"dashboard": []}
    out = screens.resolve({}, "retail", "cashier", ALL_PERMS, ["core"], activity_override=override)
    plain = screens.resolve({}, "retail", "cashier", ALL_PERMS, ["core"])
    assert out["home"] == plain["home"]
    assert out["menu"] == plain["menu"]


def test_workspace_layout_still_wins_over_activity_override():
    granted = frozenset({"archive"})
    override = {"home": CORE_SCREEN_2,
                "menu": [{"id": "main", "label": "رئيسي", "items": [{"screen": CORE_SCREEN_2}]}]}
    ws = {"menu": [{"id": "mine", "label": "خاص", "items": [{"screen": CORE_SCREEN}]}]}
    out = screens.resolve(ws, "retail", "cashier", granted, ["core"], activity_override=override)
    assert [g["id"] for g in out["menu"]] == ["mine"]  # workspace menu, not the override's
    assert out["home"] == "/archive"  # the override's home still applies (workspace has none)
    assert out["custom"] is True


def test_override_with_unknown_screen_drops_it_like_any_layout():
    out = screens.resolve({}, "retail", "cashier", ALL_PERMS, ["core"],
                          activity_override={"menu": [{"id": "main", "label": "رئيسي",
                                                       "items": [{"screen": "no.such.screen"}]}]})
    # Empty groups drop, same as file defaults. The resolver's placement rule does not resurrect
    # this menu: with only `core` installed the one screen it could append is the index screen,
    # which the shell reaches on its own.
    assert out["menu"] == []


def test_draft_shape_validates_with_check_layout():
    cleaned = screens.check_layout({"home": CORE_SCREEN,
                                    "menu": [{"id": "main", "label": "رئيسي",
                                              "items": [{"screen": CORE_SCREEN}]}],
                                    "dashboard": []})
    assert cleaned["home"] == CORE_SCREEN


def test_unknown_activity_and_role_refuse():
    with pytest.raises(HTTPException):
        service.check_activity("no-such-activity")
    with pytest.raises(HTTPException):
        service.check_role("no-such-role")
    service.check_activity("retail")
    service.check_role("cashier")
