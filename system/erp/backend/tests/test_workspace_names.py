"""A workspace's URL name is also its subdomain (ADR-008): a DNS label, not a platform name, and not
a shop site's host (PUBLIC_SITE_HOST)."""
import ast
import asyncio
import uuid
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import HTTPException

import main  # noqa: F401  (every model mapped: unique_slug's query compiles)
from app.core.config import settings
from app.platform.tenancy.service import RESERVED_SLUGS, check_slug, slugify, unique_slug

PRODUCTION = "{slug}-c.allmizan.live"
SITE_HOST_EN = "This URL name is reserved for shop sites; choose another"
SITE_HOST_AR = "هذا الاسم محجوز لمواقع المتاجر؛ اختر غيره."


@pytest.mark.parametrize("slug", ["acme", "monset-gym", "a1b", "x" * 48])
def test_valid_names(slug):
    assert check_slug(slug) == slug


@pytest.mark.parametrize("slug", ["ab", "-acme", "acme-", "Acme", "ac_me", "ac.me", "x" * 49, ""])
def test_invalid_names(slug):
    with pytest.raises(HTTPException) as e:
        check_slug(slug)
    assert e.value.status_code == 422


@pytest.mark.parametrize("slug", sorted(RESERVED_SLUGS - {"c"}))
def test_reserved_names_are_refused(slug):
    with pytest.raises(HTTPException):
        check_slug(slug)


def test_generated_names_are_valid_labels():
    for name in ("Acme Trading", "صيدلية النور", "--x--", "A" * 80):
        assert check_slug(slugify(name))


def test_the_api_hosts_labels_are_reserved():
    """deploy/server/asgi.py sends these labels to the APIs; a workspace can't be one of them."""
    asgi = Path(__file__).resolve().parents[4] / "deploy" / "server" / "asgi.py"
    products = next(ast.literal_eval(node.value) for node in ast.parse(asgi.read_text()).body
                    if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "PRODUCTS")
    assert set(products) | {"www", "dev"} <= RESERVED_SLUGS


# --- shop site hosts (PUBLIC_SITE_HOST) -----------------------------------------------------------

def refused(slug: str, host: str) -> bool:
    with patch.object(settings, "PUBLIC_SITE_HOST", host):
        try:
            check_slug(slug)
        except HTTPException:
            return True
    return False


@pytest.mark.parametrize("slug", ["shop-c", "monset-gym-c", "a1b-c", "x-c"])
def test_a_name_that_is_another_workspaces_shop_host_is_refused_in_both_languages(slug):
    """With shop sites at {slug}-c.allmizan.live, the workspace `shop-c` would live at
    shop-c.allmizan.live, which is the shop site of `shop`."""
    with patch.object(settings, "PUBLIC_SITE_HOST", PRODUCTION):
        with pytest.raises(HTTPException) as en:
            check_slug(slug)
        with pytest.raises(HTTPException) as ar:
            check_slug(slug, lang="ar")
    assert en.value.status_code == ar.value.status_code == 422
    assert en.value.detail == SITE_HOST_EN
    assert ar.value.detail == SITE_HOST_AR


@pytest.mark.parametrize("slug", ["shop", "shop-cc", "shop-c2", "shopc", "c-shop", "shop-c-2"])
def test_names_that_are_no_shop_host_stay_free(slug):
    assert not refused(slug, PRODUCTION)


def test_a_literal_shop_host_refuses_its_own_label():
    assert refused("shops", "shops.allmizan.live")
    assert not refused("shop-c", "shops.allmizan.live")


@pytest.mark.parametrize("host, slug, taken", [
    ("site-{slug}.allmizan.live", "site-shop", True),
    ("site-{slug}.allmizan.live", "site", False),
    ("{slug}.c.allmizan.live", "shop-c", False),   # shop hosts are two levels down: no workspace name
    (".c.allmizan.live", "shop-c", False),
    ("*.c.allmizan.live", "shop-c", False),
    ("{slug}.allmizan.live", "shop", False),       # the shop host is the workspace's own name
    ("shop.{slug}.allmizan.live", "shop", True),   # the first label is fixed text
    ("", "shop-c", False),                         # no shop hosts
])
def test_the_rule_follows_the_configured_shape(host, slug, taken):
    assert refused(slug, host) is taken


class FreeNames:
    """A database where the given URL names are taken."""

    def __init__(self, *taken: str):
        self.taken = set(taken)
        self.asked: list[str] = []

    async def scalar(self, stmt):
        slug = next(iter(stmt.compile().params.values()))
        self.asked.append(slug)
        return uuid.uuid4() if slug in self.taken else None


def derive(name: str, host: str, *taken: str) -> str:
    with patch.object(settings, "PUBLIC_SITE_HOST", host):
        return asyncio.run(unique_slug(FreeNames(*taken), None, name))


def test_a_name_derived_from_the_business_name_is_never_a_shop_host():
    assert derive("Shop C", PRODUCTION) == "shop-c-2"
    assert derive("Shop C", PRODUCTION, "shop-c-2") == "shop-c-3"
    assert derive("Monset Gym", PRODUCTION) == "monset-gym"
    assert derive("Shop C", "") == "shop-c"  # no shop hosts on this deployment
    prefixed = derive("Site Shop", "site-{slug}.allmizan.live")
    assert not prefixed.startswith("site-") and check_slug(prefixed)
    with patch.object(settings, "PUBLIC_SITE_HOST", PRODUCTION):
        for name in ("Shop C", "A - C", "Café C", "Admin", "c c c"):
            assert check_slug(derive(name, PRODUCTION)), name


def test_a_wanted_name_is_checked_before_it_is_looked_up():
    db = FreeNames()
    with patch.object(settings, "PUBLIC_SITE_HOST", PRODUCTION), pytest.raises(HTTPException) as e:
        asyncio.run(unique_slug(db, "shop-c", "Shop"))
    assert e.value.status_code == 422 and e.value.detail == SITE_HOST_EN and db.asked == []
    with pytest.raises(HTTPException) as e:
        asyncio.run(unique_slug(FreeNames("shop"), "shop", "Shop"))
    assert e.value.status_code == 409
