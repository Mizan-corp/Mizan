"""The bar at the top of the site on phones (CATALOGUE `phone-app-bar`), as allwirya.live's: the logo, search
and WhatsApp on the home page; back, the page's title and its actions on the others. The phone shell says
which, and what is in it, for each kind of page (site/shell.py)."""
from app.platform.site.sections.common import label
from app.platform.site.sections.declare import SectionType, Slots, Variant
from app.platform.site.sections.kinds import Surface, Text

_CHROME = Slots(chrome=("hide-on-scroll",))

SECTION = SectionType(
    id="phone-app-bar", version=1, name=label("الشريط اللي فوق في الموبايل", "Phone top bar"), group="phone",
    content={"search_placeholder": Text(40, optional=True, label=label("كلام خانة البحث", "Search field's hint"))},
    settings={"surface": Surface(default="ink", label=label("الخلفية", "Background"))},
    variants=[
        Variant("home", name=label("الصفحة الرئيسية: الشعار والبحث", "Home: logo and search"),
                renders=("search_placeholder",), motion=_CHROME, runtime=("core",)),
        Variant("inner", name=label("باقي الصفحات: رجوع والعنوان", "Other pages: back and title"),
                renders=(), motion=_CHROME, runtime=("core", "overlay", "share")),
    ],
    variant_from="app_bar",
    allowed_in=("group:phone",),
)
