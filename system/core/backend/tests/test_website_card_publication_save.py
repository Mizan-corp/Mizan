import json

import pytest
from pydantic import ValidationError

from app.activities.general.modules.inventory.storefront.cards import SCHEMA_V4, card_policy
from app.activities.general.modules.inventory.storefront.router import (
    CardPublicationIn,
    publication_value,
)

# The settings panel's save body, in the shape it actually sends: the edit token,
# the wording acknowledgement, every display field the panel offers (availability
# included) and the chosen currency.
PANEL_BODY = {
    'expected_token': 'tok',
    'consent_version': SCHEMA_V4,
    'products': ['6f1d1b7e-3f0e-4a5e-9a1f-2b3c4d5e6f70'],
    'show_price': True,
    'show_image': True,
    'show_description': True,
    'show_availability': True,
    'currency': 'EGP',
}


def test_panel_save_body_is_accepted():
    """Regression: the model refused show_availability, so every panel save 422'd."""
    data = CardPublicationIn(**PANEL_BODY)
    assert data.show_availability is True


def test_availability_survives_into_the_recorded_policy():
    on = publication_value(CardPublicationIn(**PANEL_BODY), schema=SCHEMA_V4)
    assert card_policy(json.dumps(on), schema=SCHEMA_V4)['show_availability'] is True
    off = publication_value(
        CardPublicationIn(**dict(PANEL_BODY, show_availability=False)), schema=SCHEMA_V4
    )
    assert card_policy(json.dumps(off), schema=SCHEMA_V4)['show_availability'] is False


def test_client_that_omits_availability_still_saves():
    body = {key: value for key, value in PANEL_BODY.items() if key != 'show_availability'}
    assert CardPublicationIn(**body).show_availability is False


def test_unknown_key_is_still_refused():
    with pytest.raises(ValidationError):
        CardPublicationIn(**dict(PANEL_BODY, show_colour=True))
