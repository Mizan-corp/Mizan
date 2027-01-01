"""Activity copy for the "store from data" kit (ADR-017 D2.1).

Each activity may ship `app/activities/<activity>/site_kit.json`: the banner line, three
"why us" items, the four policy templates, what the activity sells by default and a few
labels. Activities without the file use `general`. The file is first-party data, read
once per process; nothing here comes from the request.
"""
from __future__ import annotations

import json
import re
from copy import deepcopy
from functools import lru_cache
from pathlib import Path

from app.catalog import canonical_activity

SCHEMA = "mizan.site-kit.experimental.v0"
FALLBACK = "general"
ACTIVITIES_DIR = Path(__file__).resolve().parents[3] / "activities"
POLICY_KEYS = ("returns", "shipping", "warranty", "privacy")
SELLS_KEYS = ("products", "services", "track", "accounts")
_ACTIVITY = re.compile(r"^[a-z][a-z0-9_]{0,31}$")

# The validator bounds each text lands in (manifest.PAGE_BLOCKS, service.check_settings).
LIMITS = {
    "banner_line": 300,   # a text block, and a footer line together with the shop name (120 in all)
    "why_title": 120,     # a heading
    "why_item": 120,      # icon_list item text
    "services_label": 40,  # header link label (check_settings, 40) and page title (120)
    "ask_label": 120,     # a heading: «اطلب أي جهاز أو قطعة»
    "policy_title": 120,  # heading and page title bound
    "policy_body": 2000,  # one text block
}


def site_kit_problems(value) -> list[str]:
    """Shape and bounds of one site_kit.json; [] when it is fine."""
    from app.framework.manifest import PAGE_ICONS
    problems: list[str] = []
    if not isinstance(value, dict):
        return ["site kit must be an object"]
    expected = {"schema", "activity", "banner_line", "why_title", "why", "sells", "labels", "policies"}
    if set(value) != expected:
        problems.append("site kit keys must be exactly " + ", ".join(sorted(expected)))
        return problems
    if value["schema"] != SCHEMA:
        problems.append("unknown site kit schema")

    def pair(where, raw, limit):
        if not isinstance(raw, dict) or set(raw) != {"ar", "en"}:
            problems.append(f"{where} needs ar and en")
            return
        for lang, text in raw.items():
            if not isinstance(text, str) or not text.strip() or text != text.strip() or len(text) > limit:
                problems.append(f"{where}.{lang} must be trimmed text of 1..{limit} characters")
            elif any(c in text for c in "<>"):
                problems.append(f"{where}.{lang} must be plain text")

    pair("banner_line", value["banner_line"], LIMITS["banner_line"])
    pair("why_title", value["why_title"], LIMITS["why_title"])
    why = value["why"]
    if not isinstance(why, list) or len(why) != 3:
        problems.append("why needs exactly three items")
    else:
        for i, item in enumerate(why):
            if not isinstance(item, dict) or set(item) != {"icon", "ar", "en"}:
                problems.append(f"why[{i}] needs icon, ar and en")
                continue
            if item["icon"] not in PAGE_ICONS:
                problems.append(f"why[{i}].icon must be one of PAGE_ICONS")
            pair(f"why[{i}]", {"ar": item["ar"], "en": item["en"]}, LIMITS["why_item"])
    sells = value["sells"]
    if not isinstance(sells, dict) or set(sells) != set(SELLS_KEYS) or any(type(v) is not bool for v in sells.values()):
        problems.append("sells needs products, services, track and accounts as true/false")
    labels = value["labels"]
    if not isinstance(labels, dict) or set(labels) != {"services", "ask"}:
        problems.append("labels needs exactly services and ask")
    else:
        pair("labels.services", labels["services"], LIMITS["services_label"])
        pair("labels.ask", labels["ask"], LIMITS["ask_label"])
    policies = value["policies"]
    if not isinstance(policies, dict) or set(policies) != set(POLICY_KEYS):
        problems.append("policies needs exactly " + ", ".join(POLICY_KEYS))
    else:
        for key in POLICY_KEYS:
            entry = policies[key]
            if not isinstance(entry, dict) or set(entry) != {"title", "body"}:
                problems.append(f"policies.{key} needs title and body")
                continue
            pair(f"policies.{key}.title", entry["title"], LIMITS["policy_title"])
            pair(f"policies.{key}.body", entry["body"], LIMITS["policy_body"])
    return problems


def kit_files() -> dict[str, Path]:
    return {p.parent.name: p for p in sorted(ACTIVITIES_DIR.glob("*/site_kit.json"))}


@lru_cache(maxsize=64)
def _load(activity: str) -> dict:
    path = ACTIVITIES_DIR / activity / "site_kit.json"
    value = json.loads(path.read_text(encoding="utf-8"))
    problems = site_kit_problems(value)
    if problems:
        raise ValueError(f"{path}: {problems[0]}")
    return value


def site_kit(activity: str | None) -> dict:
    """The activity's copy (a removed activity's: that of the one it became), or `general`'s when
    the activity ships none."""
    if isinstance(activity, str):
        activity = canonical_activity(activity)
    if isinstance(activity, str) and _ACTIVITY.fullmatch(activity) and (ACTIVITIES_DIR / activity / "site_kit.json").is_file():
        return deepcopy(_load(activity))
    return deepcopy(_load(FALLBACK))
