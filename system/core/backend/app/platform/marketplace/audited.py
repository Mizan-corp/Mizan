"""What the module centre records in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import SETTINGS, Action, Detail


def _modules() -> dict[str, tuple[str, str]]:
    from app.framework.loader import manifest_index

    return {m["id"]: (m["name"], m.get("name_en") or m["name"]) for m in manifest_index().values()}


KIND = SETTINGS
DETAILS = {
    "added": Detail("اتضاف", "Added", sign="+", words=_modules),
    "removed": Detail("اتشال", "Removed", sign="−", words=_modules),
}
AUDITED = {
    "module.install": Action("إضافة جزء للنظام", "Added a part of the system", shows="added"),
    "module.uninstall": Action("شيل جزء من النظام", "Removed a part of the system", shows="removed"),
}
