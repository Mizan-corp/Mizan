"""How something is done, step by step (CATALOGUE `steps`): allwirya.live's «كيف نعمل», a card for each kind of work with
its numbered steps; the same as cards or as a ruled grid; and a line through time with a date for each step."""
from app.platform.site.sections.common import heading, label, spacing
from app.platform.site.sections.declare import SectionType, Slots, Variant
from app.platform.site.sections.kinds import Choice, Icon, List, RichText, Surface, Text

_HEAD = ("eyebrow", "title", "lead", "link", "steps")
_MOTION = Slots(entrance=("rise", "fade"), stagger=("items",))

SECTION = SectionType(
    id="steps", version=1, name=label("خطوات", "Steps"), group="content",
    content={
        **heading(),
        "steps": List(min=2, max=12, label=label("الخطوات", "Steps"), item={
            "group": Text(60, optional=True, label=label("خطوات إيه؟ (كل اسم ليه كارت)", "Steps of what? (a card for each name)")),
            "icon": Icon(optional=True, label=label("أيقونة", "Icon")),
            "title": Text(80, label=label("العنوان", "Title")),
            "text": RichText(300, optional=True, label=label("الشرح", "Text")),
            "date": Text(40, optional=True, label=label("التاريخ", "Date")),
        }),
    },
    settings={
        "columns": Choice(2, 3, 4, default=4, label=label("الأعمدة", "Columns")),
        "surface": Surface(label=label("الخلفية", "Background")),
        "spacing": spacing(),
    },
    variants=[
        Variant("numbered-columns", name=label("كارت لكل نوع شغل", "A card for each kind of work"), renders=_HEAD,
                motion=Slots(entrance=("rise", "fade"), stagger=("items",))),
        Variant("numbered-cards", name=label("كارت لكل خطوة", "A card for each step"), renders=_HEAD,
                motion=Slots(entrance=("rise", "fade", "scale"), stagger=("items",), pointer=("spotlight",))),
        Variant("hairline-grid", name=label("خطوات بينها خطوط", "Steps between thin lines"), renders=_HEAD, motion=_MOTION),
        Variant("timeline", name=label("خط زمني", "Timeline"), renders=_HEAD, motion=_MOTION),
    ],
    headings={"title": "h2", "steps.group": "h3", "steps.title": "h3"},
)
