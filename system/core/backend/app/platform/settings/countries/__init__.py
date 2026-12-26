"""Country profiles (ADR-021 D14, ERP-GAPS G1): one data file per country, `<code>.json` here.

A workspace has a country (`tenants.country`, Egypt by default), and everything that handles a
phone, a price or an address reads its profile: the currency and how money is written, the phone
rules, the regions (Egypt's governorates, as ids that delivery zones keep), the time zone, the
weekend, the VAT default and the site's default languages. Adding a country is a new file here,
not a code change.

`phone.normalize()` and `money.format()` in this package are the one phone rule and the one money
writer every site path uses.
"""
from __future__ import annotations

import copy
import json
from functools import cache
from pathlib import Path

_DIR = Path(__file__).resolve().parent
DEFAULT = "eg"
CODES: tuple[str, ...] = tuple(sorted(p.stem for p in _DIR.glob("*.json")))


@cache
def _load(code: str) -> dict:
    return json.loads((_DIR / f"{code}.json").read_text(encoding="utf-8"))


def _code(code: str | None) -> str:
    code = (code or DEFAULT).strip().lower()
    if code not in CODES:
        raise KeyError(f"no country profile {code!r}")
    return code


def code(value: str | None) -> str:
    """The country code `value` names ("EG" is "eg"); None is the default. KeyError for a country
    with no profile."""
    return _code(value)


def known(value: object) -> str:
    """`value` when it names a country with a profile, else the default: for a workspace row read
    on a visitor's request, which must never fail on it."""
    return value.lower() if isinstance(value, str) and value.lower() in CODES else DEFAULT


def profile(code: str | None = None) -> dict:
    """The country's profile (a copy: callers may change it freely). None is the default country;
    KeyError for a country with no file."""
    return copy.deepcopy(_load(_code(code)))


def _read(code: str | None) -> dict:
    """The cached profile itself, for this package's readers that never change it."""
    return _load(_code(code))


def region(code: str | None, region_id: str | None) -> dict | None:
    """One region of the country by its id ({"id", "ar", "en"}), or None."""
    if not isinstance(region_id, str):
        return None
    return next((dict(r) for r in _read(code)["regions"] if r["id"] == region_id), None)


async def workspace_country(db, tenant_id=None) -> str:
    """The country code of a workspace (the bound one by default); the default when unknown."""
    from sqlalchemy import text

    from app.platform.tenancy.context import current_tenant_id

    tid = tenant_id or current_tenant_id.get()
    if tid is None:
        return DEFAULT
    return known(await db.scalar(text("SELECT country FROM tenants WHERE id = CAST(:t AS uuid)"),
                                 {"t": str(tid)}))


async def workspace_time_zone(db, tenant_id=None) -> str:
    """The time zone a workspace's dates are read in: its country profile's (Egypt: Africa/Cairo),
    else the platform clock's."""
    from app.platform.tenancy import clock

    return _read(await workspace_country(db, tenant_id)).get("time_zone") or clock.TZ_NAME
