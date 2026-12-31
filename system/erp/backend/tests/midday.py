"""It is just past noon in the workspace, whenever the tests run.

For tests that sell "half an hour ago", as a till that lost its connection does: the server and the database measure how long a
sale waited by the real clock, so that one is left alone and the workspace's zone moves instead. Run at a quarter past midnight,
half an hour ago is yesterday, and a medicine is sold on another day than the test means.

A test file takes it by importing `midday`."""
from datetime import UTC, datetime, timedelta, timezone

import pytest

from app.platform.tenancy import clock


@pytest.fixture(autouse=True)
def midday(monkeypatch):
    monkeypatch.setattr(clock, "TZ", timezone(timedelta(hours=12 - datetime.now(UTC).hour)))
