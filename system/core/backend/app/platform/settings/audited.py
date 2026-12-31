"""What the settings pages record in the audit trail (app/platform/audit/actions.py)."""
from functools import lru_cache

from app.framework.features import declared
from app.framework.loader import manifest_index
from app.framework.shape import called
from app.platform.audit.actions import SETTINGS, Action, Detail

KIND = SETTINGS
_ON_OR_OFF = {value: words for on, words in ((True, ("شغال", "On")), (False, ("مقفول", "Off"))) for value in (str(on), str(on).lower())}


@lru_cache(maxsize=1)
def _declared() -> dict[str, dict]:
    from app.framework.settings import owners

    found = [(o.id, s) for o in owners() for section in o.declared.get("sections", []) for s in section.get("settings", [])]
    return {name: s for owner, s in found for name in (s["key"], f"{owner}.{s['key']}")}


def detail_of(key: str) -> Detail | None:
    """A setting by the name its page gives it, and its choices by theirs. One kept for each role is `<name>@<role's
    code>` (framework/settings.py): whose it is, the page says itself."""
    if feature := declared().features.get(key):  # a part of a module's work, turned on or off (framework/features.py)
        return Detail(feature.label, feature.label_en, words=_ON_OR_OFF)
    if key in manifest_index():
        return Detail(*called(key), words=_ON_OR_OFF)
    if not (setting := _declared().get(key.partition("@")[0])) or not setting.get("label"):
        return None
    choices = {str(o["value"]): (str(o["label"]), str(o.get("label_en") or o["label"])) for o in setting.get("options", [])}
    if setting["type"] == "boolean":
        choices = _ON_OR_OFF
    unit = " %" if setting.get("unit") == "%" else ""
    return Detail(setting["label"] + unit, (setting.get("label_en") or setting["label"]) + unit, words=choices or None,
                  number=setting["type"] == "number")


AUDITED = {"settings.change": Action("تغيير في الإعدادات", "Changed settings", changes=True)}
