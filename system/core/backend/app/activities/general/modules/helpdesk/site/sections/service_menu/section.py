"""The shop's services with their prices (CATALOGUE `service-menu`): allwirya.live's cards on a phone's home page, two in a
row under a dark bar with two ways on below, and its small tiles."""
from app.platform.site.sections.common import heading, label, spacing
from app.platform.site.sections.declare import DataSlot, SectionType, Slots, Variant
from app.platform.site.sections.kinds import Icon, Link, List, Surface

_HEAD = ("eyebrow", "title", "lead", "link", "service_link")

SECTION = SectionType(
    id="service-menu", version=1, name=label("خدمات بأسعارها", "Services with prices"), group="shop",
    content={
        **heading(),
        "service_link": Link(needs_label=False, optional=True, label=label("كل خدمة بتودّي على", "Each service leads to")),
        "bar_icon": Icon(optional=True, label=label("أيقونة الشريط", "The bar's icon")),
        "bar": Link(optional=True, label=label("شريط فوق الكروت", "A bar over the cards")),
        "shortcuts": List(max=2, optional=True, label=label("زرارين تحت الكروت", "Two buttons under the cards"), item={
            "icon": Icon(optional=True, label=label("أيقونة", "Icon")), "link": Link(label=label("الزرار", "Button"))}),
    },
    settings={"surface": Surface(label=label("الخلفية", "Background")), "spacing": spacing()},
    data={"services": DataSlot(sources=("helpdesk.service_prices",), modes=("query", "pick"), limit=24, by_hand=False)},
    variants=[
        Variant("compact-priced", name=label("كروت صغيرة بالسعر", "Small cards with the price"), renders=(*_HEAD, "bar_icon", "bar", "shortcuts"),
                motion=Slots(entrance=("rise", "fade"), stagger=("items",))),
        Variant("spot-tiles", name=label("صف مربعات", "A row of tiles"), renders=_HEAD, runtime=("carousel",),
                motion=Slots(entrance=("rise", "fade"), stagger=("items",), pointer=("spotlight",))),
    ],
    headings={"title": "h2"},
)
