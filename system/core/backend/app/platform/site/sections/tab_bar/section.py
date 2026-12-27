"""The tabs at the bottom of the site on phones (CATALOGUE `tab-bar`), as allwirya.live's five. Shown where the
page's shell has `tabs` at the bottom (site/shell.py)."""
from app.platform.site.icons import TAB_ICONS
from app.platform.site.sections.common import label
from app.platform.site.sections.declare import SectionType, Variant
from app.platform.site.sections.kinds import Choice, Icon, Link, List, Surface

SECTION = SectionType(
    id="tab-bar", version=1, name=label("التبويبات اللي تحت في الموبايل", "Phone bottom tabs"), group="phone",
    content={
        "tabs": List(min=3, max=5, label=label("التبويبات", "Tabs"), item={
            "link": Link(16, styles=("link",), label=label("الاسم والرابط", "Name and link")),
            "icon": Icon(TAB_ICONS, label=label("أيقونة", "Icon")),
            "badge": Choice("none", "cart", "saved", optional=True, label=label("رقم فوق الأيقونة", "Number on the icon")),
        }),
    },
    settings={"surface": Surface(default="paper", label=label("الخلفية", "Background"))},
    variants=[Variant("five-tabs", name=label("أيقونات وأسماء", "Icons and names"), renders=("tabs",), runtime=("core",))],
    allowed_in=("group:phone",),
)
