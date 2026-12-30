"""«يظهر في جوجل»: whether search engines may index the site (owner decision, 25 Dec 2026).

Off for every site until the owner turns it on, so a trial site never shows up in Google. It is a
site setting (`seo.index` in the site settings value, `site_service.check_settings`), so it travels
like the header and footer: on a live site it waits in the Simple Studio's draft and reaches
visitors with «انشر»; on a site nobody sees yet it is written straight away (`menu.write_chrome`).
The kit never sets it and keeps the owner's choice when it writes the header and footer again.

The public site reads it from each page's activation snapshot: on, the site's pages carry no
noindex and its robots.txt allows crawling; off, every answer of the site host says noindex
(website_api/routers/public_robots.py).

The owner meets it in two places: a row with a switch in the publish list (`put_google`), and the
same switch in «المحل» (`menu.ShopIn.google`).
"""
from __future__ import annotations

import copy

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.platform.site import service as site_service


class GoogleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state_token: str = Field(pattern=r"^[0-9a-f]{64}$")
    on: bool = Field(strict=True)


def with_google(value: dict, on: bool) -> dict:
    """`value` with «يظهر في جوجل» on or off; nothing else changes."""
    out = copy.deepcopy(value) if isinstance(value, dict) else {}
    if on:
        out["seo"] = {"index": True}
    else:
        out.pop("seo", None)
    return out


def without_seo(value) -> dict:
    """The header, footer and colours of a settings value: everything but «يظهر في جوجل»."""
    return {k: v for k, v in value.items() if k != "seo"} if isinstance(value, dict) else {}


async def put_google(db, body: GoogleIn, user) -> dict:
    """The publish list's switch. Answers the publish view, whose list and pending count now
    show the change."""
    from app.platform.audit import service as audit

    from . import menu, publish
    from .service import MSG_STALE, load_snapshot, state_token
    snap = await load_snapshot(db, lock=True)
    if snap.record is None:
        await db.rollback()
        raise HTTPException(409, menu.MSG_NOT_BUILT)
    if body.state_token != state_token(snap):
        await db.rollback()
        raise HTTPException(409, MSG_STALE)
    current = menu.effective(snap)
    value = site_service.check_settings(with_google(current, body.on))
    outcome = await menu.write_chrome(db, snap, dict(snap.record), value)
    await audit.log(db, "site_simple_google", outcome, user.id, getattr(user, "full_name", None),
                    changes={"on": body.on, "live": snap.live})
    await db.commit()
    return await publish.publish_view(db, user)
