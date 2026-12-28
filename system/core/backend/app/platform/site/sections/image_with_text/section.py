"""A photo and the words about it (CATALOGUE `image-with-text`): allwirya.live's story beside its photo, a panel the
photo fills to the edge, and a person's words beside their portrait."""
from app.platform.site.sections.common import heading, label, spacing
from app.platform.site.sections.declare import SectionType, Slots, Variant
from app.platform.site.sections.kinds import Choice, Icon, Link, List, Media, RichText, Surface, Text

_HEAD = ("eyebrow", "title", "lead", "link")
_MOTION = Slots(entrance=("rise", "fade", "clip-reveal"), scroll=("photo-settle", "parallax-soft"), hover=("zoom",))

SECTION = SectionType(
    id="image-with-text", version=1, name=label("صورة ونص", "Photo with text"), group="content",
    content={
        **heading(),
        "body": RichText(4000, long=True, optional=True, label=label("النص", "Text")),
        "photo": Media(optional=True, label=label("الصورة", "Photo")),
        "caption": Text(160, optional=True, label=label("سطر تحت الصورة", "Caption")),
        "quote": Text(400, optional=True, label=label("كلام الشخص", "Their words")),
        "quote_name": Text(60, optional=True, label=label("اسمه", "Their name")),
        "quote_role": Text(80, optional=True, label=label("شغله", "Their role")),
        "actions": List(max=2, label=label("زراير", "Buttons"), item={
            "link": Link(30, label=label("الزرار", "Button")), "icon": Icon(optional=True, label=label("أيقونة", "Icon"))}),
    },
    settings={
        "side": Choice("start", "end", default="end", label=label("مكان الصورة", "The photo's side")),
        "ratio": Choice("landscape", "square", "portrait", default="landscape", label=label("شكل الصورة", "The photo's shape")),
        "panel": Choice("paper", "soft", "ink", "brand", default="soft", label=label("لون اللوحة", "The panel's colour")),
        "surface": Surface(label=label("الخلفية", "Background")),
        "spacing": spacing(),
    },
    variants=[
        Variant("side-by-side", name=label("صورة جنب النص", "Photo beside the text"),
                renders=(*_HEAD, "body", "photo", "caption", "actions"), motion=_MOTION),
        Variant("panel", name=label("لوحة نصها صورة", "Panel with a photo side"),
                renders=(*_HEAD, "body", "photo", "actions"), motion=_MOTION),
        Variant("portrait-quote", name=label("صورة شخص وكلامه", "A person and their words"),
                renders=("eyebrow", "title", "photo", "quote", "quote_name", "quote_role"), motion=_MOTION),
    ],
    headings={"title": "h2"},
)
