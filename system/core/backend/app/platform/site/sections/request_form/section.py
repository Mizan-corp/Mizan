"""What the shop doesn't have on its shelves, asked for in one line (CATALOGUE `request-form`): allwirya.live's «اطلب أي
جهاز أو قطعة». The request lands in the shop's messages, like every form (`site/form_posts.py`); the WhatsApp button beside
it takes along what the visitor typed."""
from app.platform.site.sections.common import heading, label, spacing
from app.platform.site.sections.declare import SectionType, Slots, Variant
from app.platform.site.sections.kinds import Bool, Choice, Link, List, RichText, Surface, Text

SECTION = SectionType(
    id="request-form", version=1, name=label("اطلب حاجة مش موجودة", "Ask for something"), group="content",
    content={
        **heading(),
        "fields": List(min=1, max=4, label=label("الخانات", "Fields"), item={
            "kind": Choice("text", "long_text", "phone", "name", "email", label=label("النوع", "Kind")),
            "label": Text(80, label=label("الاسم", "Label")),
            "example": Text(80, optional=True, label=label("مثال جوه الخانة", "An example inside it")),
            "required": Bool(default=False, optional=True, label=label("مطلوبة", "Needed")),
        }),
        "submit": Text(40, label=label("كلمة الزرار", "Button")),
        "success": Text(240, label=label("بعد الإرسال", "After it is sent")),
        "chat": Link(optional=True, label=label("زرار واتساب", "WhatsApp button")),
        "note": Text(160, optional=True, label=label("سطر صغير تحت", "A small line below")),
        "consent_text": RichText(400, optional=True, label=label("سطر عن بيانات الزائر", "A line about the visitor's details")),
    },
    settings={
        "panel": Choice("ink", "brand", "soft", "paper", default="ink", label=label("لون اللوحة", "The panel's colour")),
        "surface": Surface(label=label("الخلفية", "Background")),
        "spacing": spacing(),
    },
    variants=[Variant("chat-prefill", name=label("سطر واحد في لوحة", "One line in a panel"),
                      renders=("eyebrow", "title", "lead", "fields", "submit", "success", "chat", "note", "consent_text"),
                      motion=Slots(entrance=("rise", "fade")), runtime=("forms",))],
    states=("ready", "refused", "sent"),
    headings={"title": "h2"},
)
