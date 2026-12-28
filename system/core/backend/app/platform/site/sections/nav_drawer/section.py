"""The menus that open over the page (CATALOGUE `nav-drawer`), as allwirya.live's: the site's links on a full
sheet, rising one after another, opened by the header's menu button; and the shop's categories in a sheet from
the bottom, opened by the category bar on tablets."""
from app.platform.site.sections.common import label
from app.platform.site.sections.declare import DataSlot, SectionType, Slots, Variant
from app.platform.site.sections.kinds import Bool, Link, Menu, Surface

SECTION = SectionType(
    id="nav-drawer", version=1, name=label("القائمة", "Menu"), group="overlays",
    content={
        "nav": Menu(optional=True, label=label("القائمة", "Menu")),
        "categories": Menu(optional=True, label=label("الأقسام", "Categories")),
        "all": Link(30, optional=True, label=label("زرار كل المنتجات", "All products button")),
    },
    settings={
        "show_contact": Bool(default=True, label=label("واتساب والتليفون", "WhatsApp and phone")),
        "show_account": Bool(default=True, label=label("الحساب واللغة", "Account and language")),
        "surface": Surface(label=label("الخلفية", "Background")),
    },
    data={"categories": DataSlot(sources=("inventory.shop_categories",), modes=("query", "pick"), limit=24)},
    variants=[
        Variant("full-screen-sheet", name=label("شاشة كاملة", "Full screen"), renders=("nav",),
                motion=Slots(stagger=("menu",)), runtime=("overlay",)),
        Variant("category-sheet", name=label("الأقسام من تحت", "Categories from the bottom"),
                renders=("categories", "all"), runtime=("overlay",)),
    ],
    allowed_in=("group:overlays",),
)
