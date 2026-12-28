"""The top of an inner page (CATALOGUE `page-header`): the way to it, its title and a line about it. allwirya.live's
bands (large, compact, narrow for reading, with a photo, with buttons) and a plain one without a band. An empty
title is the page's own."""
from app.platform.site.sections.common import label
from app.platform.site.sections.declare import SectionType, Slots, Variant
from app.platform.site.sections.kinds import Bool, Icon, Link, List, Media, RichText, Surface, Text

_WORDS = ("eyebrow", "title", "lead")
_MOTION = Slots(entrance=("rise", "fade"))

SECTION = SectionType(
    id="page-header", version=1, name=label("رأس الصفحة", "Page header"), group="intro",
    content={
        "eyebrow": Text(60, optional=True, label=label("سطر صغير فوق العنوان", "Small line above the title")),
        "title": Text(120, optional=True, label=label("العنوان", "Title")),
        "lead": RichText(400, optional=True, label=label("السطر الشارح", "Lead line")),
        "photo": Media(optional=True, label=label("الصورة", "Photo")),
        "chips": List(max=4, label=label("معلومات سريعة", "Quick facts"), item={
            "icon": Icon(optional=True, label=label("أيقونة", "Icon")), "text": Text(60, label=label("الكلام", "Text"))}),
        "actions": List(max=3, label=label("زراير", "Buttons"), item={
            "link": Link(30, label=label("الزرار", "Button")), "icon": Icon(optional=True, label=label("أيقونة", "Icon"))}),
    },
    settings={
        "surface": Surface(default="ink", label=label("الخلفية", "Background")),
        "breadcrumbs": Bool(default=True, label=label("طريق الصفحة", "Breadcrumbs")),
    },
    variants=[
        Variant("band", name=label("شريط كبير", "Large band"), renders=_WORDS, motion=_MOTION, above_fold=True),
        Variant("band-compact", name=label("شريط صغير", "Compact band"), renders=_WORDS, motion=_MOTION, above_fold=True),
        Variant("band-narrow", name=label("شريط للقراءة", "Reading band"), renders=(*_WORDS, "chips"), motion=_MOTION, above_fold=True),
        Variant("band-photo", name=label("شريط وصورة", "Band with a photo"), renders=(*_WORDS, "photo", "chips"), motion=_MOTION, above_fold=True),
        Variant("band-actions", name=label("شريط وزراير", "Band with buttons"), renders=(*_WORDS, "actions"), motion=_MOTION, above_fold=True),
        Variant("simple", name=label("من غير شريط", "Without a band"), renders=_WORDS, motion=_MOTION, above_fold=True),
    ],
    headings={"title": "h2"},
    title_from_page=True,
)
