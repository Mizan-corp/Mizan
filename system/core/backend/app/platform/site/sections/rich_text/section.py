"""Text (CATALOGUE `rich-text`): about and guide bodies, policies, an SEO paragraph. allwirya.live's
layouts: plain prose, prose on a paper card, a heading column beside the prose, and the shop
intro clamped with «اقرأ المزيد» on phones."""
from app.platform.site.sections.common import heading, label, spacing
from app.platform.site.sections.declare import SectionType, Slots, Variant
from app.platform.site.sections.kinds import Bool, Choice, Link, List, RichText, Surface

SECTION = SectionType(
    id="rich-text", version=1, name=label("نص", "Text"), group="content",
    content={
        **heading(),
        "body": RichText(20000, long=True, label=label("النص", "Text")),
        "links": List(max=3, label=label("أزرار تحت النص", "Buttons below the text"),
                      item={"link": Link(label=label("زر", "Button"))}),
    },
    settings={
        "width": Choice("narrow", "normal", default="normal", label=label("العرض", "Width")),
        "surface": Surface(label=label("الخلفية", "Background")),
        "spacing": spacing(),
        "anchors": Bool(default=False, label=label("روابط للعناوين داخل النص", "Links to the headings inside")),
    },
    variants=[
        Variant("prose", name=label("نص", "Prose"), renders=("eyebrow", "title", "lead", "body", "links"),
                motion=Slots(entrance=("fade", "line-reveal"))),
        Variant("prose-card", name=label("نص على كارت", "Prose on a card"),
                renders=("eyebrow", "title", "lead", "body", "links"), motion=Slots(entrance=("fade", "rise"))),
        Variant("split-heading", name=label("العنوان جنب النص", "Heading beside the text"),
                renders=("eyebrow", "title", "lead", "link", "body", "links"), motion=Slots(entrance=("fade", "line-reveal"))),
        Variant("clamp-on-phone", name=label("نص مختصر بزر اقرأ المزيد", "Clamped with «Read more»"),
                renders=("title", "body"), runtime=("core",), phone_alternative=True),
    ],
    headings={"title": "h2"},
)
