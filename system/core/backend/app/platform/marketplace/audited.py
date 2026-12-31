"""What the parts of the work record in the audit trail (app/platform/audit/actions.py). Turning them on and off on «شكل الشغل» is
a change of settings (platform/settings/audited.py)."""
from app.platform.audit.actions import SETTINGS, Action, Detail


def _parts() -> dict[str, tuple[str, str]]:
    from app.framework.loader import manifest_index
    from app.framework.shape import called

    return {module: called(module) for module in manifest_index()}


def detail_of(key: str) -> Detail | None:
    """How many of a kind of records went with a part's data, as its module calls them (`RECORDS` in its switching.py)."""
    from app.framework.shape import kind_named

    return Detail(*name, number=True) if (name := kind_named(key)) else None


KIND = SETTINGS
DETAILS = {
    "module": Detail("الجزء", "Part", words=_parts),
    "added": Detail("اتضاف", "Added", words=_parts),
    "removed": Detail("اتشال", "Removed", words=_parts),
}
AUDITED = {
    "module.data_deleted": Action("مسح بيانات جزء مقفول", "Deleted the data of a part that is off", shows="module"),
    # Recorded until «شكل الشغل».
    "module.install": Action("إضافة جزء للنظام", "Added a part of the system", shows="added"),
    "module.uninstall": Action("شيل جزء من النظام", "Removed a part of the system", shows="removed"),
}
