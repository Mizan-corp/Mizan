"""Ways into the site (CATALOGUE `link-cards`): allwirya.live's «إيه اللي محتاجه؟», what a visitor may need and where each
leads; its small shortcut tiles and dark finder bar on phones; and plain rows with an arrow."""
from app.platform.site.sections.common import heading, label, spacing
from app.platform.site.sections.declare import SectionType, Slots, Variant
from app.platform.site.sections.kinds import Choice, Icon, Link, List, Surface, Text

_HEAD = ("eyebrow", "title", "lead", "link", "items")
_MOTION = Slots(entrance=("rise", "fade"), stagger=("items",))

SECTION = SectionType(
    id="link-cards", version=1, name=label("كروت بتودّي", "Link cards"), group="content",
    content={
        **heading(),
        "items": List(min=1, max=12, label=label("الكروت", "Cards"), item={
            "icon": Icon(optional=True, label=label("أيقونة", "Icon")),
            "badge": Text(20, optional=True, label=label("كلمة صغيرة في الركن", "A small word in the corner")),
            "tone": Choice("brand", "green", "amber", default="brand", optional=True, label=label("لون الكلمة", "Its colour")),
            "title": Text(80, label=label("العنوان", "Title")),
            "hint": Text(120, optional=True, label=label("سطر توضيح", "One line more")),
            "link": Link(needs_label=False, optional=True, label=label("بيودّي على", "Leads to")),
            "extra": List(max=3, optional=True, label=label("روابط تانية", "More links"), item={"link": Link(label=label("الرابط", "Link"))}),
        }),
    },
    settings={
        "columns": Choice(2, 3, 4, default=4, label=label("الأعمدة", "Columns")),
        "surface": Surface(label=label("الخلفية", "Background")),
        "spacing": spacing(),
    },
    variants=[
        Variant("intent-grid", name=label("كروت بكلمة في الركن", "Cards with a word in the corner"), renders=_HEAD,
                motion=Slots(entrance=("rise", "fade"), stagger=("items",), hover=("lift",), pointer=("spotlight",))),
        Variant("two-up", name=label("اختصارات صغيرة", "Small shortcuts"), renders=_HEAD, motion=_MOTION),
        Variant("link-bar", name=label("شريط غامق", "A dark bar"), renders=_HEAD, motion=_MOTION),
        Variant("icon-rows", name=label("سطور", "Rows"), renders=_HEAD, motion=_MOTION),
    ],
    headings={"title": "h2", "items.title": "h3"},
)
