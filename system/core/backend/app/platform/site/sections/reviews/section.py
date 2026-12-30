"""What customers said, in their own words (CATALOGUE `reviews`). The shop types them, so nothing here is counted, averaged
or marked up for search results: that needs reviews kept as records (PLAN M4-03b)."""
from app.platform.site.sections.common import heading, label, spacing
from app.platform.site.sections.declare import SectionType, Slots, Variant
from app.platform.site.sections.kinds import Choice, List, RichText, Surface, Text

SECTION = SectionType(
    id="reviews", version=1, name=label("آراء العملاء", "Customer reviews"), group="content",
    content={
        **heading(),
        "items": List(min=1, max=24, label=label("الآراء", "Reviews"), item={
            "quote": RichText(600, one_language=True, label=label("كلام العميل زي ما قاله", "What the customer said, word for word")),
            "name": Text(80, one_language=True, label=label("اسم العميل", "The customer's name")),
            "about": Text(80, optional=True, label=label("اشترى أو صلّح إيه؟", "What did they buy or have repaired?")),
        }),
    },
    settings={
        "columns": Choice(2, 3, default=3, label=label("الأعمدة", "Columns")),
        "surface": Surface(label=label("الخلفية", "Background")),
        "spacing": spacing(),
    },
    variants=[
        Variant("cards", name=label("كروت", "Cards"), renders=("eyebrow", "title", "lead", "link", "items"),
                motion=Slots(entrance=("rise", "fade"), stagger=("items",))),
    ],
    headings={"title": "h2"},
)
