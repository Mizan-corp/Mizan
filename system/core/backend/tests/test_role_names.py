"""Roles in English (E1-06b, sf7): the top bar and Users › Roles showed «مدير عام» in English mode.

A standard role's English name is the platform's. A workspace role's is the one stored with it,
unless that is only its Arabic name or its code again (roles made before this stored those), so
the screen falls back to the Arabic name instead of showing "cashier-1a2b3c4d".
"""
import re

from app.platform.permissions.roles import ROLE_LABELS, ROLE_LABELS_EN, role_name_en

ARABIC = re.compile(r"[\u0600-\u06FF]")


def test_every_standard_role_has_an_english_name():
    assert set(ROLE_LABELS_EN) == set(ROLE_LABELS)
    for code, name in ROLE_LABELS_EN.items():
        assert name.strip() and not ARABIC.search(name), code
        assert name != code, code


def test_a_standard_role_is_named_by_the_platform():
    stored_as_code = {"code": "admin", "name": "مدير عام", "name_en": "admin", "standard": True}
    assert role_name_en(stored_as_code) == "General manager"
    assert role_name_en({"code": "cashier", "name": "كاشير", "name_en": "cashier", "tenant_id": None}) == "Cashier"


def test_a_workspace_role_keeps_its_own_english_name():
    role = {"code": "ws-driver-1a2b3c", "name": "مندوب توصيل", "name_en": "Delivery driver", "standard": False}
    assert role_name_en(role) == "Delivery driver"


def test_a_workspace_role_with_only_its_arabic_name_or_code_has_none():
    # Made in Users › Roles: the owner wrote one name, stored in both columns.
    assert role_name_en({"code": "ws-x-1a2b3c", "name": "مندوب", "name_en": "مندوب", "standard": False}) is None
    # A user's own role from before this change: its English column held the code.
    own = {"code": "cashier-1a2b3c4d", "name": "كاشير — منى", "name_en": "cashier-1a2b3c4d", "tenant_id": "t"}
    assert role_name_en(own) is None
    assert role_name_en({"code": "ws-y", "name": "x", "name_en": None, "standard": False}) is None
    assert role_name_en({"code": "ws-y", "name": "x", "name_en": "  ", "standard": False}) is None


def test_a_workspace_role_with_a_standard_code_is_not_renamed():
    # Only the platform's own rows take the platform's name.
    role = {"code": "admin", "name": "مدير الفرع", "name_en": "Branch manager", "tenant_id": "t"}
    assert role_name_en(role) == "Branch manager"
