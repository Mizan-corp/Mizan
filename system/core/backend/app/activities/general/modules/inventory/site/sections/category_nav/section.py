"""The shop's categories, each with a photo (CATALOGUE `category-nav`): allwirya.live's strip on its home page, round photos
to swipe on a phone and one row of squares on a computer."""
from app.platform.site.sections.common import heading, label, spacing
from app.platform.site.sections.declare import DataSlot, SectionType, Slots, Variant
from app.platform.site.sections.kinds import Bool, Surface, Text

SECTION = SectionType(
    id="category-nav", version=1, name=label("أقسام بصورها", "Categories with photos"), group="shop",
    content={**heading(), "strip_title": Text(80, optional=True, label=label("عنوان فوق الأقسام", "Title over the categories"))},
    settings={
        "count": Bool(default=True, label=label("عدد المنتجات", "How many products")),
        "surface": Surface(label=label("الخلفية", "Background")),
        "spacing": spacing(),
    },
    data={"categories": DataSlot(sources=("inventory.category_photos",), modes=("query", "pick"), limit=24, by_hand=False)},
    variants=[Variant("photo-strip", name=label("صور في صف", "Photos in a row"),
                      renders=("eyebrow", "title", "lead", "link", "strip_title"), motion=Slots(entrance=("rise", "fade")))],
    headings={"title": "h2"},
)
