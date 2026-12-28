"""The bar of shop categories under the header (CATALOGUE `category-bar`): allwirya.live's second row.
The categories come from the shop by themselves, or the links of one of the site's menus."""
from app.platform.site.sections.common import label
from app.platform.site.sections.declare import DataSlot, SectionType, Slots, Variant
from app.platform.site.sections.kinds import Choice, Icon, Link, List, Menu, Surface

SECTION = SectionType(
    id="category-bar", version=1, name=label("شريط الأقسام", "Category bar"), group="header",
    content={
        "all": Link(30, optional=True, label=label("زرار كل المنتجات", "All products button")),
        "nav": Menu(optional=True, label=label("الأقسام أو قائمة", "Categories, or a menu")),
        "extra_links": List(max=4, label=label("روابط بعد الأقسام", "Links after the categories"), item={
            "link": Link(30, label=label("الرابط", "Link")),
            "icon": Icon(optional=True, label=label("أيقونة", "Icon")),
        }),
    },
    settings={
        "show_from": Choice("tablet", "desktop", default="tablet", label=label("يظهر من", "Shown from")),
        "surface": Surface(label=label("الخلفية", "Background")),
    },
    data={"nav": DataSlot(sources=("inventory.shop_categories",), modes=("query", "pick"), limit=24)},
    variants=[Variant("pill-row", name=label("سطر أقسام", "One row"), renders=("all", "nav", "extra_links"),
                      motion=Slots(hover=("underline-grow",)))],
    allowed_in=("group:header",),
)
