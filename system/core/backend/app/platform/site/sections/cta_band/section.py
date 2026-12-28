"""A call to do one thing (CATALOGUE `cta-band`), as allwirya.live's: a dark panel with an icon and its buttons in one
row, the closing panel with centred buttons, and a quiet one with small covers («ونكتب أيضًا»). Each has its own
panel colour, which the owner may change."""
from app.platform.site.sections.common import label, spacing
from app.platform.site.sections.declare import DataSlot, SectionType, Slots, Variant
from app.platform.site.sections.kinds import Choice, Icon, Link, List, Media, RichText, Surface, Text

_MOTION = Slots(entrance=("rise", "fade"), hover=("arrow-nudge",))
_BUTTONS = Slots(entrance=("rise", "fade"), hover=("arrow-nudge",), pointer=("magnetic",))  # allwirya.live's last call on its services page

SECTION = SectionType(
    id="cta-band", version=1, name=label("نداء بزراير", "Call to action"), group="content",
    content={
        "icon": Icon(optional=True, label=label("أيقونة", "Icon")),
        "eyebrow": Text(60, optional=True, label=label("سطر صغير فوق العنوان", "Small line above the title")),
        "badge": Text(20, optional=True, label=label("علامة صغيرة", "Badge")),
        "title": Text(120, label=label("العنوان", "Title")),
        "text": RichText(300, optional=True, label=label("الكلام", "Text")),
        "actions": List(max=3, label=label("زراير", "Buttons"), item={
            "link": Link(30, label=label("الزرار", "Button")), "icon": Icon(optional=True, label=label("أيقونة", "Icon"))}),
        "thumbs": List(max=4, label=label("صور صغيرة", "Small photos"), item={
            "photo": Media(label=label("الصورة", "Photo")), "link": Link(needs_label=False, optional=True, label=label("بتودّي على", "Leads to"))}),
    },
    settings={
        "panel": Choice("auto", "paper", "soft", "ink", "brand", default="auto", label=label("لون اللوحة", "The panel's colour")),
        "thumb_shape": Choice("photo", "book", default="photo", label=label("شكل الصور الصغيرة", "The small photos' shape")),
        "surface": Surface(label=label("الخلفية", "Background")),
        "spacing": spacing(),
    },
    data={"thumbs": DataSlot(sources=("inventory.products",), modes=("query", "pick"), limit=4)},
    variants=[
        Variant("icon-text-buttons", name=label("أيقونة وكلام وزراير", "Icon, words and buttons"),
                renders=("icon", "eyebrow", "title", "text", "actions"), motion=_BUTTONS),
        Variant("centered-buttons", name=label("في النص", "Centred"),
                renders=("eyebrow", "title", "text", "actions"), motion=_BUTTONS),
        Variant("thumbs-band", name=label("كلام وصور صغيرة", "Words and small photos"),
                renders=("icon", "eyebrow", "badge", "title", "text", "actions", "thumbs"), items_max={"actions": 1}, motion=_MOTION),
    ],
    allowed_in=("page", "template:*", "group:footer"),
    headings={"title": "h2"},
)
