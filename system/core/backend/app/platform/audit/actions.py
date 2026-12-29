"""What the audit trail's actions are called, in both languages.

Each owner declares the actions it records, in an `audited.py` beside its code:
    AUDITED = {"expense.approve": Action("اعتمد مصروف", "Approved an expense"), …}
named "<entity type>.<action>", the way it passes them to service.log; "<entity type>.*" names the actions
of a type that have no name of their own. They are found here the way framework/tracking.py finds
trackers, so nothing central names a module."""
from __future__ import annotations

import importlib
from dataclasses import dataclass
from functools import lru_cache

# The platform's own packages that record actions and have no manifest to be found by.
PLATFORM = ("auth", "imports", "permissions", "settings")


@dataclass(frozen=True)
class Action:
    ar: str
    en: str


@lru_cache(maxsize=1)
def by_owner() -> dict[str, dict[str, Action]]:
    """{module id, or "platform/<package>": its actions}."""
    from app.framework.loader import APP_DIR, code_in, module_dirs

    folders = {**{f"platform/{name}": APP_DIR / "platform" / name for name in PLATFORM}, **module_dirs()}
    return {owner: importlib.import_module(dotted).AUDITED
            for owner, folder in sorted(folders.items()) if (dotted := code_in(folder, "audited"))}


@lru_cache(maxsize=1)
def _all() -> dict[str, Action]:
    return {name: action for actions in by_owner().values() for name, action in actions.items()}


def action_of(entity_type: str, action: str) -> Action | None:
    return _all().get(f"{entity_type}.{action}") or _all().get(f"{entity_type}.*")
