"""A form that writes to the shop's messages (CATALOGUE `form`): one simple column, a card beside its title, and
allwirya.live's contact page, the form beside how to reach the shop.

What a field accepts, and what the inbox keeps, is `site/form_posts.py`; every message also notifies the people
who handle messages (`site/arrivals.py`)."""
from app.platform.site.form_posts import FIELD_KINDS
from app.platform.site.sections.common import heading, hours, label, reach, spacing
from app.platform.site.sections.declare import SectionType, Slots, Variant
from app.platform.site.sections.kinds import Bool, Choice, List, RichText, Surface, Text

_FORM = ("fields", "submit", "success", "consent_text")
_MOTION = Slots(entrance=("rise", "fade"))

SECTION = SectionType(
    id="form", version=1, name=label("نموذج مراسلة", "Form"), group="content",
    content={
        **heading(),
        "fields": List(min=1, max=12, label=label("الخانات", "Fields"), item={
            "kind": Choice(*FIELD_KINDS, label=label("النوع", "Kind")),
            "label": Text(80, label=label("الاسم", "Label")),
            "required": Bool(default=False, optional=True, label=label("مطلوبة", "Needed")),
            "options": List(max=20, optional=True, label=label("الاختيارات", "Choices"), item={
                "text": Text(80, label=label("الاختيار", "Choice"))}),
        }),
        "submit": Text(40, label=label("كلمة الزرار", "Button")),
        "success": Text(240, label=label("بعد الإرسال", "After it is sent")),
        "consent_text": RichText(400, optional=True, label=label("سطر عن بيانات الزائر", "A line about the visitor's details")),
        "show": reach(),
        "hours": hours(),
    },
    settings={
        "surface": Surface(label=label("الخلفية", "Background")),
        "spacing": spacing(),
    },
    variants=[
        Variant("stacked", name=label("عمود واحد", "One column"), renders=("eyebrow", "title", "lead", *_FORM),
                motion=_MOTION, runtime=("forms",)),
        Variant("side-title-card", name=label("كارت جنب العنوان", "Card beside the title"),
                renders=("eyebrow", "title", "lead", "link", *_FORM), motion=_MOTION, runtime=("forms",)),
        Variant("beside-contact", name=label("جنب بيانات التواصل", "Beside the contact details"),
                renders=("title", "lead", *_FORM, "show", "hours"), motion=_MOTION, runtime=("forms",)),
    ],
    states=("ready", "refused", "sent"),
    headings={"title": "h2"},
)
