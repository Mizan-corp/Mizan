"""Products to buy from the page (CATALOGUE `product-rail`): allwirya.live's rows on its home page, one for each of the
shop's first categories. The products, prices and stock are the shop's own."""
from app.platform.site.sections.common import heading, label, spacing
from app.platform.site.sections.declare import DataSlot, SectionType, Slots, Variant
from app.platform.site.sections.kinds import Surface

SECTION = SectionType(
    id="product-rail", version=1, name=label("منتجات", "Products"), group="shop",
    content=heading(),
    settings={"surface": Surface(label=label("الخلفية", "Background")), "spacing": spacing()},
    data={"products": DataSlot(sources=("inventory.category_rows", "inventory.shop_products"), modes=("query", "pick"), limit=24, by_hand=False)},
    variants=[Variant("compact", name=label("كروت صغيرة في صف", "Small cards in a row"),
                      renders=("eyebrow", "title", "lead", "link"), runtime=("carousel", "cart", "overlay"),
                      motion=Slots(entrance=("rise", "fade"), stagger=("items",), hover=("zoom",)))],
    headings={"title": "h2"},
)
