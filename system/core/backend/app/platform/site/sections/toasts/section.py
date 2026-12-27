"""The short messages after an action (CATALOGUE `toasts`), as allwirya.live's: what each says. The runtime's
`overlay` module shows them; a word the owner leaves empty is the platform's."""
from app.platform.site.sections.common import label
from app.platform.site.sections.declare import SectionType, Variant
from app.platform.site.sections.kinds import Text

SECTION = SectionType(
    id="toasts", version=1, name=label("رسايل سريعة", "Messages"), group="overlays",
    content={
        "added": Text(80, optional=True, label=label("بعد الإضافة للسلة", "Added to the cart")),
        "saved": Text(80, optional=True, label=label("بعد الإضافة للمفضلة", "Saved")),
        "removed": Text(80, optional=True, label=label("بعد الحذف", "Removed")),
        "copied": Text(80, optional=True, label=label("بعد نسخ الرابط", "Link copied")),
        "error": Text(80, optional=True, label=label("لو حصلت مشكلة", "Something went wrong")),
    },
    variants=[Variant("stack", name=label("فوق بعض تحت في النص", "Stacked at the bottom"),
                      renders=("added", "saved", "removed", "copied", "error"), runtime=("overlay",))],
    allowed_in=("group:overlays",),
)
