"""Fields many section types share (CATALOGUE §1, "the common heading")."""
from __future__ import annotations

from .kinds import Link, RichText, Text


def label(ar: str, en: str) -> dict[str, str]:
    return {"ar": ar, "en": en}


def heading() -> dict:
    """The optional heading most types start with: it belongs to the section it introduces."""
    return {
        "eyebrow": Text(60, optional=True, label=label("سطر صغير فوق العنوان", "Eyebrow")),
        "title": Text(120, optional=True, label=label("العنوان", "Title")),
        "lead": RichText(400, optional=True, label=label("مقدمة", "Lead")),
        "link": Link(optional=True, label=label("رابط بجانب العنوان", "Link beside the title")),
    }
