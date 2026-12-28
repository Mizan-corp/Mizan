"""What the shop does, in tiles of different sizes (CATALOGUE `bento`): allwirya.live's services on its home page. A tall
photo, a tile that lists services with their prices, one that shows what following a repair looks like, and a row of
services under them."""
from app.platform.site.sections.common import heading, label, spacing
from app.platform.site.sections.declare import DataSlot, SectionType, Slots, Variant
from app.platform.site.sections.kinds import Choice, Icon, Link, List, Media, RichText, Surface, Text

SERVICES = ("helpdesk.service_prices",)

SECTION = SectionType(
    id="bento", version=1, name=label("مربعات بأحجام مختلفة", "Feature tiles"), group="content",
    content={
        **heading(),
        "tiles": List(min=1, max=4, label=label("المربعات", "Tiles"), item={
            "kind": Choice("photo", "list", "example", default="photo", label=label("النوع", "Kind")),
            "icon": Icon(optional=True, label=label("أيقونة", "Icon")),
            "badge": Text(40, optional=True, label=label("سطر فوق العنوان", "A line over the title")),
            "title": Text(80, label=label("العنوان", "Title")),
            "text": RichText(300, optional=True, label=label("النص", "Text")),
            "photo": Media(optional=True, label=label("الصورة", "Photo")),
            # A list without services of its own shows these; an example shows them as its stages.
            "points": List(max=7, optional=True, label=label("السطور أو المراحل", "Lines or stages"), item={"label": Text(60, label=label("النص", "Text"))}),
            "code": Text(24, optional=True, label=label("رقم المثال", "The example's number")),
            "device": Text(80, optional=True, label=label("الجهاز في المثال", "The example's device")),
            "action_icon": Icon(optional=True, label=label("أيقونة الزرار", "The button's icon")),
            "link": Link(optional=True, label=label("الزرار", "Button")),
        }),
        "service_link": Link(needs_label=False, optional=True, label=label("كل خدمة بتودّي على", "Each service leads to")),
    },
    settings={"surface": Surface(default="ink", label=label("الخلفية", "Background")), "spacing": spacing()},
    data={"tiles.*.services": DataSlot(sources=SERVICES, modes=("pick",), limit=6, by_hand=False),
          "services": DataSlot(sources=SERVICES, modes=("query", "pick"), limit=8, by_hand=False)},
    variants=[Variant("feature-tiles", name=label("صورة طويلة وجنبها مربعين", "A tall photo with two tiles beside it"),
                      renders=("eyebrow", "title", "lead", "link", "tiles", "service_link"), runtime=("carousel",),
                      motion=Slots(entrance=("rise", "fade"), stagger=("items",), pointer=("tilt", "spotlight")))],
    headings={"title": "h2", "tiles.title": "h3"},
)
