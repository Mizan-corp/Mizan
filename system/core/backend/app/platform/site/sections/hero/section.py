"""The first thing on the home page (CATALOGUE `hero`): the title in two tones, and up to three paths a visitor can
take. The three layouts of the approved editor mockup: allwirya.live's cards side by side, a photo across the
page, and text beside a photo. All read the same content."""
from app.platform.site.sections.common import label
from app.platform.site.sections.declare import DataSlot, SectionType, Slots, Variant
from app.platform.site.sections.kinds import Choice, Icon, Link, List, Media, RichText, Surface, Text

_PHOTO = Slots(entrance=("line-reveal", "rise", "fade"), scroll=("photo-settle", "parallax-soft"))

SECTION = SectionType(
    id="hero", version=1, name=label("الواجهة", "Hero"), group="intro",
    content={
        "eyebrow": Text(60, optional=True, label=label("سطر صغير فوق العنوان", "Small line above the title")),
        "title": Text(120, label=label("العنوان", "Title")),
        "accent": Text(80, optional=True, label=label("آخر العنوان، بلون مميز", "End of the title, in the accent colour")),
        "lead": RichText(300, optional=True, label=label("السطر الشارح", "Lead line")),
        "pill": Link(40, optional=True, styles=("link",), label=label("رابط جانبي صغير", "Small side link")),
        "pill_icon": Icon(optional=True, label=label("أيقونة الرابط", "The side link's icon")),
        "photo": Media(optional=True, label=label("الصورة", "Photo")),
        "cards": List(max=3, label=label("الطرق", "Paths"), item={
            "tone": Choice("light", "dark", default="light", optional=True, label=label("لون الكارت", "Card colour")),
            "icon": Icon(optional=True, label=label("أيقونة", "Icon")),
            "title": Text(60, label=label("العنوان", "Title")),
            "text": Text(160, optional=True, label=label("الكلام", "Text")),
            "points": List(max=4, label=label("نقط ✓", "Check points"), item={"text": Text(60)}),
            "photo": Media(optional=True, label=label("صورة جنب الكلام", "Photo beside the text")),
            "products": List(max=3, label=label("منتجات", "Products"), item={"photo": Media(), "link": Link(needs_label=False, optional=True)}),
            "note": Text(100, optional=True, label=label("سطر تحت المنتجات", "Line below the products")),
            "actions": List(max=2, label=label("زراير", "Buttons"), item={
                "link": Link(30), "icon": Icon(optional=True)}),
        }),
    },
    settings={
        "surface": Surface(default="ink", label=label("الخلفية", "Background")),
        "height": Choice("auto", "screen", default="auto", label=label("الارتفاع", "Height")),
    },
    data={"cards.*.products": DataSlot(sources=("inventory.products",), modes=("query", "pick"), limit=3),
          "cards.*.services": DataSlot(sources=("helpdesk.service_prices",), modes=("query", "pick"), limit=3, by_hand=False)},
    variants=[
        Variant("split-paths", name=label("طريقين جنب بعض", "Two paths side by side"),
                renders=("eyebrow", "title", "accent", "lead", "pill", "pill_icon", "cards"),
                motion=Slots(entrance=("line-reveal", "rise", "fade"), stagger=("items",), hover=("lift",)), above_fold=True),
        Variant("banner", name=label("صورة بعرض الصفحة", "Full-width photo"),
                renders=("eyebrow", "title", "accent", "lead", "photo", "cards"), motion=_PHOTO, above_fold=True),
        Variant("split", name=label("نص وصورة", "Text and photo"),
                renders=("eyebrow", "title", "accent", "lead", "photo", "cards"), motion=_PHOTO, above_fold=True),
    ],
    headings={"title": "h2", "cards.title": "h3"},
)
