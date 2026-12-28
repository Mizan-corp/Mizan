"""What the shop does or promises, point by point (CATALOGUE `features`): allwirya.live's cards («ماذا نقدم؟») and its
promises with one big word each, in rows or in a grid; and a numbered list beside its title."""
from app.platform.site.sections.common import heading, label, spacing
from app.platform.site.sections.declare import SectionType, Slots, Variant
from app.platform.site.sections.kinds import Bool, Choice, Icon, Link, List, RichText, Surface, Text

_HEAD = ("eyebrow", "title", "lead", "link", "items")
_MOTION = Slots(entrance=("rise", "line-reveal", "fade"), stagger=("items",))

SECTION = SectionType(
    id="features", version=1, name=label("مميزات", "Features"), group="content",
    content={
        **heading(),
        "items": List(min=1, max=12, label=label("النقط", "Points"), item={
            "icon": Icon(optional=True, label=label("أيقونة", "Icon")),
            "word": Text(20, optional=True, label=label("كلمة كبيرة", "Big word")),
            "title": Text(80, label=label("العنوان", "Title")),
            "text": RichText(300, optional=True, label=label("الشرح", "Text")),
            "link": Link(needs_label=False, optional=True, label=label("بيودّي على", "Leads to")),
        }),
    },
    settings={
        "columns": Choice(2, 3, 4, default=3, label=label("الأعمدة", "Columns")),
        "numbers": Bool(default=True, label=label("أرقام", "Numbers")),
        "surface": Surface(label=label("الخلفية", "Background")),
        "spacing": spacing(),
    },
    variants=[
        Variant("icon-cards", name=label("كروت", "Cards"), renders=_HEAD,
                motion=Slots(entrance=("rise", "fade", "scale"), stagger=("items",), hover=("lift",),
                             pointer=("spotlight", "tilt"))),
        Variant("big-word-rows", name=label("كلمة كبيرة في كل سطر", "A big word on each row"), renders=_HEAD,
                motion=Slots(entrance=("line-reveal", "rise", "fade"), stagger=("items",))),
        Variant("big-word-grid", name=label("كلمات كبيرة جنب بعض", "Big words side by side"), renders=_HEAD, motion=_MOTION),
        Variant("numbered-list", name=label("قائمة جنب العنوان", "List beside the title"), renders=_HEAD, motion=_MOTION),
    ],
    headings={"title": "h2", "items.title": "h3"},
)
