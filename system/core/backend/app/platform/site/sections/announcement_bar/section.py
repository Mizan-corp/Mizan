"""One line above the header (CATALOGUE `announcement-bar`), as allwirya.live's: an offer or a piece of
news, the whole strip a link when it has one."""
from app.platform.site.sections.common import label
from app.platform.site.sections.declare import SectionType, Variant
from app.platform.site.sections.kinds import Icon, Link, List, Surface, Text

SECTION = SectionType(
    id="announcement-bar", version=1, name=label("شريط إعلان", "Announcement bar"), group="header",
    content={
        "items": List(min=1, max=6, label=label("الإعلانات", "Announcements"), item={
            "text": Text(120, label=label("الكلام", "Text")),
            "icon": Icon(optional=True, label=label("أيقونة", "Icon")),
            "link": Link(optional=True, needs_label=False, label=label("رابط", "Link")),
        }),
    },
    settings={"surface": Surface(default="brand", label=label("الخلفية", "Background"))},
    variants=[Variant("strip", name=label("سطر ثابت", "One line"), renders=("items",), items_max=1)],
    allowed_in=("group:header",),
)
