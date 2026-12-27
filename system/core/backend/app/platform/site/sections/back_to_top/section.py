"""The button back to the top of a long page (CATALOGUE `back-to-top`), as allwirya.live's: on computers and
tablets, once the visitor is a screen and a half down a page three screens long."""
from app.platform.site.sections.common import label
from app.platform.site.sections.declare import SectionType, Variant
from app.platform.site.sections.kinds import Text

SECTION = SectionType(
    id="back-to-top", version=1, name=label("زرار لأول الصفحة", "Back to top"), group="overlays",
    content={"label": Text(40, optional=True, label=label("الكلام", "Label"))},
    variants=[Variant("floating", name=label("زرار عايم", "Floating button"), renders=("label",), runtime=("core",))],
    allowed_in=("group:overlays",),
)
