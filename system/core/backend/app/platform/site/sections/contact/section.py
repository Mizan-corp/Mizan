"""How to reach the shop (CATALOGUE `contact`): allwirya.live's tiles, a help panel, and cards that are the action
itself. The numbers, addresses and pages come from the business profile (Settings, PLAN E1-07), only the ones
the owner shows; opening hours are written here until the ERP keeps them (ERP-GAPS G27)."""
from app.platform.site.sections.common import hours, heading, label, reach, spacing
from app.platform.site.sections.declare import SectionType, Slots, Variant
from app.platform.site.sections.kinds import Choice, RichText, Surface

_EVERY = ("eyebrow", "title", "lead", "link", "show", "hours", "note")
_MOTION = Slots(entrance=("rise", "fade"), stagger=("items",))

SECTION = SectionType(
    id="contact", version=1, name=label("بيانات التواصل", "Contact details"), group="content",
    content={
        **heading(),
        "show": reach(),
        "hours": hours(),
        "note": RichText(400, optional=True, label=label("ملاحظة تحت البيانات", "Note below the details")),
    },
    settings={
        "columns": Choice(2, 3, 4, default=3, label=label("الأعمدة على الكمبيوتر", "Columns on a computer")),
        "surface": Surface(label=label("الخلفية", "Background")),
        "spacing": spacing(),
    },
    variants=[
        Variant("info-tiles", name=label("مربعات", "Tiles"), renders=_EVERY, motion=_MOTION),
        Variant("help-panel", name=label("لوحة مساعدة", "Help panel"), renders=_EVERY, motion=Slots(entrance=("rise", "fade"))),
        Variant("quick-cards", name=label("كروت سريعة", "Quick cards"), renders=_EVERY, motion=_MOTION),
    ],
    headings={"title": "h2"},
)
