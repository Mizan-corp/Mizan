"""The site's header (CATALOGUE `header`), on every page: the logo, a menu, search and the visitor's
shortcuts. allwirya.live's two rows (its second is `category-bar`), and Mizan's one row and centred logo."""
from app.platform.site.sections.common import label
from app.platform.site.sections.declare import SectionType, Slots, Variant
from app.platform.site.sections.kinds import Bool, Link, Menu, Options, Surface, Text

ACTIONS = ("search", "phone", "language", "account", "saved", "compare", "cart", "whatsapp")
_CHROME = Slots(chrome=("glass-on-scroll",))

SECTION = SectionType(
    id="header", version=1, name=label("الهيدر", "Header"), group="header",
    content={
        "nav": Menu(optional=True, label=label("القائمة", "Menu")),
        "actions": Options(*ACTIONS, max=len(ACTIONS), optional=True, label=label("أيقونات الزائر", "Visitor's shortcuts")),
        "search_placeholder": Text(60, optional=True, label=label("كلام خانة البحث", "Search field's hint")),
        "cta": Link(30, optional=True, label=label("الزرار الأساسي", "Main button")),
    },
    settings={
        "sticky": Bool(default=True, label=label("يفضل ظاهر وإنت نازل", "Stays while scrolling")),
        "surface": Surface(label=label("الخلفية", "Background")),
    },
    variants=[
        Variant("two-row", name=label("بحث كبير في النص", "Wide search"),
                renders=("actions", "search_placeholder", "cta"), motion=_CHROME, runtime=("core",)),
        Variant("inline", name=label("سطر واحد", "One row"),
                renders=("nav", "actions", "cta"), motion=_CHROME, runtime=("core", "overlay")),
        Variant("centered", name=label("الشعار في النص", "Logo in the middle"),
                renders=("nav", "actions", "cta"), motion=_CHROME, runtime=("core", "overlay")),
    ],
    allowed_in=("group:header",),
)
