"""What the shop promises, in a few short facts with icons (CATALOGUE `trust-strip`): allwirya.live's strip
on its home page, and the two-column tiles of its product page."""
from app.platform.site.sections.common import label
from app.platform.site.sections.declare import SectionType, Slots, Variant
from app.platform.site.sections.kinds import Icon, Link, List, Surface, Text

_MOTION = Slots(entrance=("rise", "fade"), stagger=("items",))

SECTION = SectionType(
    id="trust-strip", version=1, name=label("وعود المحل", "Trust strip"), group="content",
    content={
        "items": List(min=1, max=6, label=label("الوعود", "Facts"), item={
            "icon": Icon(optional=True, label=label("أيقونة", "Icon")),
            "title": Text(60, label=label("العنوان", "Title")),
            "text": Text(160, optional=True, label=label("الشرح", "Text")),
            "link": Link(optional=True, needs_label=False, label=label("رابط", "Link")),
        }),
    },
    settings={"surface": Surface(default="paper", label=label("الخلفية", "Background"))},
    variants=[
        Variant("icon-strip", name=label("سطر بأيقونات", "Row with icons"), renders=("items",), motion=_MOTION),
        Variant("grid-2", name=label("مربعات صغيرة", "Small tiles"), renders=("items",), motion=_MOTION),
    ],
    allowed_in=("page", "template:*", "group:footer"),
)
