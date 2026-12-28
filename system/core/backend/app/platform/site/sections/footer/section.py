"""The site's footer (CATALOGUE `footer`), on every page: allwirya.live's (a call to ask, how to reach the shop,
link columns, the logo and the last line), and Mizan's short one.

How to reach the shop is written here, line by line; a footer with no lines of its own draws what the shop's
business profile shows (Settings, PLAN E1-07), and so do its socials. A line's phone, email, map or WhatsApp link
takes the profile's when it names none."""
from app.platform.site.icons import SOCIAL_ICONS
from app.platform.site.sections.common import label
from app.platform.site.sections.declare import SectionType, Variant
from app.platform.site.sections.kinds import Bool, Icon, Link, List, Surface, Text, TokenText

SECTION = SectionType(
    id="footer", version=1, name=label("الفوتر", "Footer"), group="footer",
    content={
        "cta_title": Text(60, optional=True, label=label("عنوان كبير", "Large title")),
        "cta_text": Text(240, optional=True, label=label("سطر تحته", "Line below it")),
        "cta_actions": List(max=2, label=label("زراير", "Buttons"), item={
            "link": Link(30, label=label("الزرار", "Button")), "icon": Icon(optional=True, label=label("أيقونة", "Icon"))}),
        "contact": List(max=6, label=label("طرق التواصل", "How to reach the shop"), item={
            "icon": Icon(optional=True, label=label("أيقونة", "Icon")),
            "text": Text(160, label=label("الكلام", "Text")),
            "link": Link(40, optional=True, label=label("رابط", "Link"))}),
        "columns": List(max=5, label=label("أعمدة الروابط", "Link columns"), item={
            "title": Text(40, label=label("العنوان", "Title")),
            "links": List(max=10, label=label("الروابط", "Links"), item={"link": Link(40, styles=("link",))}),
            "text": Text(240, optional=True, label=label("كلام", "Text"))}),
        "socials": List(max=3, label=label("صفحات المحل", "The shop's pages"), item={
            "network": Icon(SOCIAL_ICONS, label=label("الموقع", "Network")), "link": Link(needs_label=False, label=label("الرابط", "Address"))}),
        "about": Text(240, optional=True, label=label("سطر عن المحل", "A line about the shop")),
        "bottom_text": TokenText(120, tokens=("year", "shop.name"), optional=True, label=label("آخر سطر", "Last line")),
    },
    settings={
        "show_logo": Bool(default=True, label=label("الشعار", "Logo")),
        "show_language": Bool(default=False, label=label("تغيير اللغة", "Language switch")),
        "surface": Surface(default="ink", label=label("الخلفية", "Background")),
    },
    variants=[
        Variant("cta-columns", name=label("دعوة وأعمدة", "Call and columns"),
                renders=("cta_title", "cta_text", "cta_actions", "contact", "columns", "socials", "about", "bottom_text")),
        Variant("stacked", name=label("بسيط في النص", "Simple, centred"),
                renders=("columns", "socials", "bottom_text"), items_max={"columns": 1}),
    ],
    allowed_in=("group:footer",),
)
