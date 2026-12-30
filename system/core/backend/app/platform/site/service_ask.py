"""Where «اطلب الخدمة» leads, wherever a service is asked for (owner, 29 Dec 2026): the site's own request form
with that service already chosen; with no such form on the site, the shop's WhatsApp, then its phone; with none
of them there is no button."""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Literal
from urllib.parse import quote

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.site import render, service, shop_details
from app.platform.tenancy.context import bound_tenant_id

FORM = "service_request"  # the block a visitor asks for a service in (website: public_requests.py)
_CHAT = re.compile(r"^https://(?:wa\.me/|api\.whatsapp\.com/send\?phone=)\+?(\d{6,15})\b")


@dataclass(frozen=True)
class Ask:
    href: str  # a page of the site from its root, or an outside link
    by: Literal["form", "whatsapp", "phone"]


async def live_pages(db: AsyncSession) -> list:
    """The pages visitors can open on the shop's site, its home page first: what each wears as last published, whether
    it may show the shop's records and takes requests, and what the shop shows of itself. [] while it has no live site."""
    from app.platform.settings.business_profile import ROWS_SQL

    try:
        slug = await service._site_slug(db)
    except HTTPException:
        return []
    host = service._public_host_for(slug)
    if not host:
        return []
    return list((await db.execute(text(
        "SELECT p.slug, p.is_home, COALESCE(p.published_titles, p.titles) AS titles, a.host,"
        " COALESCE(p.published_tree->>'schema', '') = '2' AS sections, a.theme, t.country, a.allow_connected_data AS allow_data,"
        " a.allow_connected_data AND jsonb_path_exists(p.published_tree, CAST(:form AS jsonpath)) AS takes,"
        f" {ROWS_SQL.format(tenant='a.tenant_id')} AS profile"
        " FROM site_pages p JOIN site_activation a ON a.tenant_id = p.tenant_id AND a.page_path = p.slug"
        "  AND a.host = :host AND a.slug = :slug AND a.enabled IS TRUE JOIN tenants t ON t.id = a.tenant_id"
        " WHERE p.tenant_id = :tid AND p.status = 'published' AND p.published_tree IS NOT NULL"
        " ORDER BY p.is_home DESC, p.slug"
    ), {"host": host, "slug": slug, "tid": bound_tenant_id(), "form": f'$.** ? (@.type == "{FORM}")'})).all())


async def way(db: AsyncSession, service_id: uuid.UUID | str, lang: str, name: str = "") -> Ask | None:
    """Where a visitor asks for this service, or None. `name` opens the chat with the service in it."""
    from app.platform.settings.business_profile import published

    rows = await live_pages(db)
    if not rows:
        return None
    # A page of its own before the form at the end of the home page.
    form = next((r for r in sorted(rows, key=lambda r: r.is_home) if r.takes), None)
    if form is not None:
        return Ask(f"{'/' if form.is_home else '/' + form.slug}?service={service_id}", "form")
    first = rows[0]
    theme = shop_details.with_brand(first.theme if isinstance(first.theme, dict) else {}, published(first.profile, first.country))
    chat = render._whatsapp_href(theme)
    if chat:
        number = _CHAT.match(chat)
        if number and name:
            words = f"السلام عليكم، عايز أطلب: {name}" if lang == "ar" else f"Hello, I’d like to ask for: {name}"
            chat = f"https://wa.me/{number[1]}?text={quote(words)}"
        return Ask(chat, "whatsapp")
    phone = render._phone_href(theme)
    return Ask(phone, "phone") if phone else None
