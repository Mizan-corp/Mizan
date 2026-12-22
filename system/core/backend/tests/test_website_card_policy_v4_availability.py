import json

import pytest

from app.framework.storefront_runtime import SourceUnavailable
from app.activities.general.modules.inventory.storefront.cards import (
    SCHEMA_V3,
    SCHEMA_V4,
    card_policy,
)

V4 = {
    'schema': SCHEMA_V4,
    'products': [],
    'show_price': False,
    'show_image': False,
    'show_description': True,
    'currency': None,
}


def _raw(**over):
    value = dict(V4)
    value.update(over)
    return json.dumps(value)


def test_v4_policy_carrying_availability_resolves():
    """The stored policy the rebuild tenant writes must render: availability on and off."""
    on = card_policy(_raw(show_availability=True), schema=SCHEMA_V4)
    assert on['show_availability'] is True
    assert on['show_description'] is True
    off = card_policy(_raw(show_availability=False), schema=SCHEMA_V4)
    assert off['show_availability'] is False


def test_the_empty_policy_carries_every_field_the_settings_panel_reads():
    """A workspace that has never saved a card policy gets the empty one. It must have the same
    shape as a saved v4 policy: the panel refuses a response missing any of its four display
    fields, so an incomplete default left the panel showing "unverified", every box off, and no
    edit token to save with."""
    empty = card_policy(None)
    assert set(empty) == {'products', 'show_price', 'show_image', 'show_description',
                          'show_availability', 'currency'}
    assert empty['show_availability'] is False
    assert empty['show_description'] is False
    assert empty['currency'] is None
    assert list(empty['products']) == []


def test_v4_policy_without_availability_still_resolves():
    """Older v4 rows never named availability: they stay readable and read as refused."""
    assert card_policy(_raw(), schema=SCHEMA_V4)['show_availability'] is False


def test_v4_policy_with_unknown_key_still_refuses():
    with pytest.raises(SourceUnavailable):
        card_policy(_raw(show_colour=True), schema=SCHEMA_V4)


def test_v4_policy_with_non_bool_availability_refuses():
    with pytest.raises(SourceUnavailable):
        card_policy(_raw(show_availability='yes'), schema=SCHEMA_V4)


def test_v3_policy_may_not_carry_availability():
    v3 = {'schema': SCHEMA_V3, 'products': [], 'show_price': False, 'show_image': False, 'currency': None}
    assert card_policy(json.dumps(v3), schema=SCHEMA_V3)['show_availability'] is False
    v3['show_availability'] = True
    with pytest.raises(SourceUnavailable):
        card_policy(json.dumps(v3), schema=SCHEMA_V3)
