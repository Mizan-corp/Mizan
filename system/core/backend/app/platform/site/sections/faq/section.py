"""Questions and answers (CATALOGUE `faq`): cards that open, allwirya.live's services page (the title beside plain
rows that open, one at a time) and its guides' always-open list."""
from app.platform.site.sections.common import heading, label, spacing
from app.platform.site.sections.declare import SectionType, Slots, Variant
from app.platform.site.sections.kinds import Bool, Choice, Icon, Link, List, RichText, Surface, Text

SECTION = SectionType(
    id="faq", version=1, name=label("أسئلة شائعة", "Questions"), group="content",
    content={
        **heading(),
        "items": List(min=1, max=40, label=label("الأسئلة", "Questions"), item={
            "q": Text(160, label=label("السؤال", "Question")),
            "a": RichText(2000, label=label("الإجابة", "Answer")),
            "icon": Icon(optional=True, label=label("أيقونة", "Icon")),
        }),
        "cta": Link(optional=True, label=label("زر تحت الأسئلة", "Button below the questions")),
    },
    settings={
        "exclusive": Bool(default=True, label=label("سؤال واحد مفتوح في المرة", "One answer open at a time")),
        "columns": Choice(1, 2, default=1, label=label("الأعمدة", "Columns")),
        "surface": Surface(label=label("الخلفية", "Background")),
        "spacing": spacing(),
        "faq_schema": Bool(default=True, label=label("تظهر في نتائج جوجل كأسئلة", "Mark up for search results")),
    },
    variants=[
        Variant("accordion", name=label("قائمة تنفتح", "Accordion"),
                renders=("eyebrow", "title", "lead", "link", "items", "cta"),
                motion=Slots(entrance=("rise", "fade"), stagger=("items",)), runtime=("core",)),
        Variant("beside-title", name=label("العنوان جنب الأسئلة", "Title beside the questions"),
                renders=("eyebrow", "title", "lead", "link", "items", "cta"),
                motion=Slots(entrance=("rise", "fade"), stagger=("items",)), runtime=("core",)),
        Variant("open-list", name=label("قائمة مفتوحة", "Open list"),
                renders=("title", "lead", "items"),
                motion=Slots(entrance=("rise", "fade"))),
    ],
    seo=("FAQPage",),
    headings={"title": "h2", "items.q": "h3"},
)
