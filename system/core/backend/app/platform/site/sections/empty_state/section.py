"""Nothing here (CATALOGUE `empty-state`): the site's not-found page, and later the empty state of a list.
allwirya.live's 404 (a huge number on its dark band), a card, a line with quick links, and plain words."""
from app.platform.site.sections.common import label
from app.platform.site.sections.declare import SectionType, Slots, Variant
from app.platform.site.sections.kinds import Bool, Icon, Link, List, Surface, Text

_WORDS = ("title", "text", "actions")
_MOTION = Slots(entrance=("fade", "rise"))

SECTION = SectionType(
    id="empty-state", version=1, name=label("صفحة غير موجودة", "Empty state and not found"), group="content",
    content={
        "icon": Icon(optional=True, label=label("أيقونة", "Icon")),
        "title": Text(120, label=label("العنوان", "Title")),
        "text": Text(300, optional=True, label=label("سطر تحته", "Line below it")),
        "actions": List(max=3, label=label("زراير", "Buttons"), item={"link": Link(40, label=label("الزرار", "Button"))}),
        "chips": List(max=8, label=label("روابط سريعة", "Quick links"), item={
            "link": Link(40, styles=("link",), label=label("الرابط", "Link"))}),
    },
    settings={
        "show_search": Bool(default=False, label=label("خانة البحث", "Search field")),
        "surface": Surface(label=label("الخلفية", "Background")),
    },
    variants=[
        Variant("card-actions", name=label("كارت", "Card"), renders=("icon", *_WORDS), motion=_MOTION),
        Variant("big-number", name=label("رقم كبير", "Big number"), renders=_WORDS, motion=_MOTION),
        Variant("chips", name=label("روابط سريعة", "Quick links"), renders=(*_WORDS, "chips"), motion=_MOTION),
        Variant("simple", name=label("كلام بس", "Words only"), renders=_WORDS, motion=_MOTION),
    ],
    allowed_in=("template:*",),
    headings={"title": "h2"},
)
