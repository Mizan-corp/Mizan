"""A workspace's URL name is also its subdomain (ADR-008): a DNS label, not a platform name, and not
a shop site's host (PUBLIC_SITE_HOST)."""
import ast
import asyncio
import uuid
from pathlib import Path
from types import SimpleNamespace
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


@pytest.mark.parametrize("slug", ["control", "sandbox", "autodiscover", "mta-sts", "postmaster", "ns1", "mizan", "payments"])
def test_a_reserved_name_is_refused_in_plain_words(slug):
    for lang, says in (("en", "That name is reserved. Choose another."), ("ar", "الاسم ده محجوز. اختار اسم تاني.")):
        with pytest.raises(HTTPException) as e:
            check_slug(slug, lang)
        assert (e.value.status_code, e.value.detail) == (422, says)


@pytest.mark.parametrize("slug", ["gym", "sales", "pharmacy", "print", "reports", "restaurant"])
def test_the_words_of_the_apps_own_pages_are_free(slug):
    assert check_slug(slug) == slug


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

    async def execute(self, _stmt, params):
        slug = params["s"]
        self.asked.append(slug)
        row = SimpleNamespace(slug=slug, tenant_id=uuid.uuid4()) if slug in self.taken else None
        return SimpleNamespace(first=lambda: row)


def derive(name: str, host: str, *taken: str) -> str:
    with patch.object(settings, "PUBLIC_SITE_HOST", host):
        return asyncio.run(unique_slug(FreeNames(*taken), None, name))


def test_a_name_derived_from_the_business_name_is_never_a_shop_host():
    assert derive("Shop C", PRODUCTION) == "shop-c-2"
    assert derive("Shop C", PRODUCTION, "shop-c-2") == "shop-c-3"
    assert derive("Monset Gym", PRODUCTION) == "monset-gym"
    assert derive("Shop C", "") == "shop-c"  # no shop hosts on this deployment
    assert derive("Sandbox", PRODUCTION) == "sandbox-workspace"  # signing up asks for no URL name, so nothing is refused there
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


# --- the reverse case: a name whose shop site would be another workspace's subdomain --------------

@pytest.mark.parametrize("host, label", [
    (PRODUCTION, "shop-c"),
    ("site-{slug}.allmizan.live", "site-shop"),
    ("sites.allmizan.live", None),          # one literal host: no shop host per workspace
    ("{slug}.c.allmizan.live", None),       # two levels down: never a workspace's subdomain
    ("{slug}.allmizan.live", None),         # the workspace's own subdomain
    ("shop.{slug}.allmizan.live", None),
    ("", None),
])
def test_the_shop_host_a_name_would_take(host, label):
    from app.platform.tenancy.service import shop_host_label

    with patch.object(settings, "PUBLIC_SITE_HOST", host):
        assert shop_host_label("shop") == label


def test_a_derived_name_skips_names_whose_shop_site_is_another_workspace():
    """"Shop" while `shop-c` exists (a workspace from before the rule) gets `shop-2`."""
    assert derive("Shop", PRODUCTION, "shop-c") == "shop-2"
    assert derive("Shop", PRODUCTION, "shop-c", "shop-2") == "shop-3"
    assert derive("Shop", PRODUCTION, "shop-c", "shop-2-c") == "shop-3"
    assert derive("Shop", "sites.allmizan.live", "shop-c") == "shop"  # a literal host: no reverse check
    assert derive("Shop", "", "shop-c") == "shop"                     # no shop hosts


def test_a_wanted_name_whose_shop_site_is_another_workspace_is_refused():
    with patch.object(settings, "PUBLIC_SITE_HOST", PRODUCTION), pytest.raises(HTTPException) as e:
        asyncio.run(unique_slug(FreeNames("shop-c"), "shop", "Shop"))
    assert e.value.status_code == 422 and e.value.detail == SITE_HOST_EN
    for host in ("", "sites.allmizan.live"):
        with patch.object(settings, "PUBLIC_SITE_HOST", host):
            assert asyncio.run(unique_slug(FreeNames("shop-c"), "shop", "Shop")) == "shop"
