"""«فورم التواصل مفيهوش خانة موبايل: ضيفها؟» (owner trial, round 6).

Kits have written contact forms with the phone field on since #439, but forms made before that
still ask only for a name, an email and a message, so a contact message can't be answered on
WhatsApp. The publish checklist and «اللي وصلك من موقعك» name those forms, and one tap turns the
optional phone field on in the page's draft. It is an ordinary edit, snapshotted first like
every save, and public after «انشر». A one-line request band (`layout: "inline"`) is not a
contact form and is left alone.

The public form route reads the desktop settings only (`public_forms._enabled_fields`), so the
field is turned on there, and a per-device `field_phone` that would hide it again is dropped.
"""
from __future__ import annotations

import copy
import json

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.platform.site import service as site_service

MSG_NONE = "فورم التواصل فيه خانة الموبايل خلاص. افتح القايمة تاني."


def _walk(node):
    if not isinstance(node, dict):
        return
    yield node
    for child in node.get("children") or []:
        yield from _walk(child)


def _desktop(node) -> dict:
    settings = node.get("settings") if isinstance(node.get("settings"), dict) else {}
    return settings.get("desktop") if isinstance(settings.get("desktop"), dict) else {}


def is_contact_form(node) -> bool:
    return node.get("type") == "form" and _desktop(node).get("layout") != "inline"


def forms_without_phone(tree) -> list[str]:
    """The ids of the contact forms in `tree` that don't ask for a phone."""
    return [n["id"] for n in _walk(tree) if is_contact_form(n) and not _desktop(n).get("field_phone")
            and isinstance(n.get("id"), str)]


def with_phone(tree: dict) -> dict:
    """`tree` with the phone field on in every contact form."""
    out = copy.deepcopy(tree)
    for node in _walk(out):
        if not is_contact_form(node) or _desktop(node).get("field_phone"):
            continue
        settings = node.setdefault("settings", {})
        settings.setdefault("desktop", {})["field_phone"] = True
        for device, values in list(settings.items()):
            if device != "desktop" and isinstance(values, dict):
                values.pop("field_phone", None)
    return out


def _tree(page):
    return page.draft_tree if page.draft_tree is not None else page.published_tree


def survey(pages) -> dict | None:
    """Over the pages visitors get (or will get after «انشر»): the forms still without the field,
    and the pages whose draft has it while the public page does not yet.
    None when every contact form asks for a phone."""
    missing, waiting = [], []
    for page in pages:
        if page.status == "archived":
            continue
        forms = forms_without_phone(_tree(page))
        if forms:
            missing.append((page, len(forms)))
        elif page.published_tree is not None and forms_without_phone(page.published_tree):
            waiting.append(page)
    if not missing and not waiting:
        return None
    first = (missing or [(waiting[0], 0)])[0][0]
    titles = first.titles or {}
    return {"count": sum(n for _, n in missing), "pages": len(missing), "draft": not missing,
            "page": {k: v for k, v in titles.items() if k in ("ar", "en")} or {"ar": first.slug}}


class ContactPhoneIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # The checklist sends the token of the list it shows; «اللي وصلك» has none to send.
    state_token: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


async def add_phone(db, body: ContactPhoneIn, user) -> dict:
    """Turn the phone field on in every contact form that lacks it, in each page's draft.
    Answers the publish view, whose checklist and pending pages now show the change."""
    from app.platform.audit import service as audit

    from . import publish
    from .service import MSG_STALE, load_snapshot, state_token
    snap = await load_snapshot(db, lock=True)
    if body.state_token is not None and body.state_token != state_token(snap):
        await db.rollback()
        raise HTTPException(409, MSG_STALE)
    changed = []
    try:
        for page in snap.pages:
            if page.status == "archived" or not forms_without_phone(_tree(page)):
                continue
            tree = with_phone(_tree(page))
            await site_service.check_bound_tree(db, tree)
            changed.append((page, tree))
    except HTTPException:
        await db.rollback()
        raise
    if not changed:
        await db.rollback()
        raise HTTPException(409, MSG_NONE)
    for page, tree in changed:
        await site_service._snapshot_draft(db, page, user.id)
        page.draft_tree = json.loads(json.dumps(tree))
    await audit.log(db, "site_simple_contact_phone", "add", user.id, getattr(user, "full_name", None),
                    changes={"pages": [page.slug for page, _ in changed]})
    await db.commit()
    return await publish.publish_view(db, user)
