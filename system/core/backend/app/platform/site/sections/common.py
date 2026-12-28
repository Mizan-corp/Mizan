"""Fields many section types share (CATALOGUE §1, "the common heading")."""
from __future__ import annotations

from app.platform.site.shop_details import FACTS

from .kinds import Choice, Link, List, Options, RichText, Text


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


def spacing() -> Choice:
    """The room above and below a section (setting `spacing`): the theme's own, or about a half or a quarter."""
    return Choice("s", "m", "l", default="l", label=label("المسافة فوق وتحت", "Space above and below"))


def reach() -> Options:
    """Which facts of the business profile a section shows, in the owner's order; all of them by default."""
    return Options(*FACTS, max=len(FACTS), optional=True, label=label("اللي يظهر", "What to show"))


def hours() -> List:
    return List(max=7, optional=True, label=label("مواعيد العمل", "Opening hours"), item={
        "days": Text(60, label=label("الأيام", "Days")), "time": Text(60, label=label("المواعيد", "Hours"))})
