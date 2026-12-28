"""What a visitor writes in a `form` section (ADR-021, PLAN M1-23c): how each field is drawn, what is wrong with
what they wrote, and what the shop's inbox keeps.

The page (`view`, drawn by `_partials/form.html`) and the post (`read`, website_api public_forms.py) read the
same declaration, so a field is accepted exactly when it is drawn. The browser runs the same rules first, from
what `view` writes on each control (`system/site-runtime`, module `forms`); this side decides.

- A posted field is named by its item id, so renaming a label never loses a message.
- A form with both a phone and an email, neither of them required, needs one of the two: the shop has to be able
  to answer (the rule today's contact form has).
- A phone follows the country profile's rule (D14, settings/countries/phone.py) and is kept in one shape.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date

from app.platform.settings.countries import phone as country_phone

FIELD_KINDS = ("name", "phone", "email", "text", "long_text", "choice", "date", "consent")
# The most characters each kind takes.
CAPS = {"name": 120, "phone": 40, "email": 254, "text": 200, "long_text": 2000, "choice": 32, "date": 10, "consent": 3}
# The first field of these kinds keeps the inbox's own name; every other field keeps its label (`fields`).
INBOX = {"name": "name", "phone": "phone", "email": "email", "long_text": "message"}
_INPUTS = {
    "name": {"type": "text", "autocomplete": "name"},
    "phone": {"type": "tel", "inputmode": "tel", "autocomplete": "tel", "dir": "ltr"},
    "email": {"type": "email", "inputmode": "email", "autocomplete": "email", "dir": "ltr"},
    "text": {"type": "text"},
    "date": {"type": "date"},
}
_EMAIL = re.compile(r"[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]+")
_SPACE = re.compile(r"\s+")

WORDS = {
    "required": {"ar": "الخانة دي مطلوبة.", "en": "This field is needed."},
    "required_name": {"ar": "اكتب اسمك.", "en": "Enter your name."},
    "required_phone": {"ar": "اكتب رقم موبايلك.", "en": "Enter your mobile number."},
    "required_email": {"ar": "اكتب بريدك الإلكتروني.", "en": "Enter your email address."},
    "required_long_text": {"ar": "اكتب رسالتك.", "en": "Write your message."},
    "required_choice": {"ar": "اختار من القايمة.", "en": "Choose from the list."},
    "required_date": {"ar": "اختار التاريخ.", "en": "Choose a date."},
    "required_consent": {"ar": "علّم على الموافقة الأول.", "en": "Tick the box to agree first."},
    "invalid_email": {"ar": "البريد مش مكتوب صح، زي name@example.com.",
                      "en": "Enter an email address like name@example.com."},
    "invalid_choice": {"ar": "اختار من القايمة.", "en": "Choose from the list."},
    "invalid_date": {"ar": "اكتب تاريخ صحيح.", "en": "Enter a real date."},
    "too_long": {"ar": "الكلام أطول من المسموح، وهو {max} حرف.", "en": "This is longer than {max} characters."},
    "one_of": {"ar": "اكتب موبايلك أو بريدك عشان نقدر نرد عليك.",
               "en": "Enter your mobile number or your email so we can answer you."},
    "one_of_hint": {"ar": "الموبايل أو البريد، واحد منهم يكفي.", "en": "Mobile or email: one of them is enough."},
    "optional": {"ar": "اختياري", "en": "optional"},
    "choose": {"ar": "اختار", "en": "Choose"},
    "summary": {"ar": "راجع الخانات اللي عليها ملاحظة، وابعت تاني.", "en": "Check the marked fields, then send again."},
    "sending": {"ar": "جارٍ الإرسال…", "en": "Sending…"},
    "failed": {"ar": "رسالتك ماتبعتتش. اتأكد من النت وجرّب تاني.",
               "en": "Your message wasn't sent. Check your connection and try again."},
    "wait": {"ar": "فيه محاولات كتير في وقت قصير. استنى دقيقة وجرّب تاني.",
             "en": "There were too many tries in a short time. Wait a minute and try again."},
    "trap": {"ar": "سيب الخانة دي فاضية", "en": "Leave this field empty"},
}


def words(key: str, lang: str, **values) -> str:
    text = WORDS[key].get(lang) or WORDS[key]["en"]
    return text.format(**values) if values else text


@dataclass(frozen=True)
class State:
    """What a page knows of one form it draws: sent, or refused with what the visitor wrote."""
    sent: bool = False
    errors: Mapping[str, str] = field(default_factory=dict)
    values: Mapping[str, str] = field(default_factory=dict)


def fields_of(content) -> list[dict]:
    """The form's fields as they are drawn and accepted. A choice with nothing to choose is neither."""
    out = []
    for item in (content or {}).get("fields") or []:
        if not isinstance(item, dict) or item.get("kind") not in FIELD_KINDS or not isinstance(item.get("id"), str):
            continue
        options = [o for o in item.get("options") or [] if isinstance(o, dict) and _any(o.get("text"))]
        if item["kind"] == "choice" and not options:
            continue
        out.append({**item, "required": bool(item.get("required")), "options": options})
    return out


def _any(copy) -> str:
    return next((v for v in (copy or {}).values() if isinstance(v, str) and v.strip()), "") if isinstance(copy, dict) else ""


def one_of(fields: list[dict]) -> tuple[str, ...]:
    """The phone and the email of which a visitor must give one, or ()."""
    reach = {k: next((f for f in fields if f["kind"] == k), None) for k in ("phone", "email")}
    if None in reach.values() or any(f["required"] for f in reach.values()):
        return ()
    return tuple(f["id"] for f in reach.values())


# ---- The post -----------------------------------------------------------------------------------

def _written(kind: str, value) -> str:
    if not isinstance(value, str):
        return ""
    value = value.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n").strip()
    return value if kind == "long_text" else _SPACE.sub(" ", value)


def _problem(f: dict, value: str, country: str | None) -> str | None:
    kind = f["kind"]
    if not value:
        return "required" if f["required"] else None
    if len(value) > CAPS[kind]:
        return "too_long"
    if kind == "phone":
        ok = country_phone.normalize(value, country) is not None
    elif kind == "email":
        ok = _EMAIL.fullmatch(value) is not None
    elif kind == "choice":
        ok = any(o.get("id") == value for o in f["options"])
    elif kind == "date":
        try:
            ok = date.fromisoformat(value).isoformat() == value
        except ValueError:
            ok = False
    else:
        ok = True
    return None if ok else "invalid"


def read(content, posted: Mapping, *, country: str | None = None) -> tuple[dict, State]:
    """(what the inbox keeps, what goes back to the visitor). The first is {} when something is wrong: the
    state then holds each field's problem and the words as they were written."""
    fields = fields_of(content)
    values = {f["id"]: _written(f["kind"], posted.get(f["id"])) for f in fields}
    errors = {f["id"]: found for f in fields if (found := _problem(f, values[f["id"]], country))}
    either = one_of(fields)
    if either and not any(values[i] for i in either):
        errors[either[0]] = "one_of"
    if errors:
        return {}, State(errors=errors, values=values)
    payload: dict = {}
    more = []
    for f in fields:
        value: object = values[f["id"]]
        kind = f["kind"]
        if kind == "phone" and value:
            value = country_phone.normalize(value, country)
        elif kind == "choice" and value:
            value = next(dict(o["text"]) for o in f["options"] if o.get("id") == value)
        elif kind == "consent":
            value = bool(value)
        name = INBOX.get(kind)
        if name and name not in payload:
            payload[name] = value
        elif value != "":
            more.append({"id": f["id"], "kind": kind, "label": dict(f.get("label") or {}), "value": value})
    if more:
        payload["fields"] = more
    return payload, State(sent=True)


def _said(value, lang: str) -> str:
    if isinstance(value, bool):
        return {"ar": "أيوه" if value else "لأ", "en": "Yes" if value else "No"}["ar" if lang == "ar" else "en"]
    if isinstance(value, dict):
        return value.get(lang) or _any(value)
    return str(value or "")


def message_text(payload, lang: str) -> str:
    """Everything a message says beyond who wrote it: its text, then each other field with its label."""
    payload = payload if isinstance(payload, dict) else {}
    lines = [str(payload.get("message") or "")]
    for f in payload.get("fields") or []:
        if isinstance(f, dict):
            label = (f.get("label") or {}).get(lang) or _any(f.get("label"))
            lines.append(f"{label}: {_said(f.get('value'), lang)}" if label else _said(f.get("value"), lang))
    return "\n".join(line for line in lines if line)


# ---- The page -----------------------------------------------------------------------------------

def _message(code: str, f: dict, lang: str, country: str | None) -> str:
    kind = f["kind"]
    if code == "too_long":
        return words("too_long", lang, max=CAPS[kind])
    if code == "invalid" and kind == "phone":
        return country_phone.invalid_message(lang, country)
    key = f"{code}_{kind}"
    return words(key if key in WORDS else code if code in WORDS else "required", lang)


def view(page, uid: str, sid: str, content, *, country: str | None = None) -> dict:
    """What a template draws the form from: its address, its fields as controls and, after a post, its state."""
    state = page.forms.get(sid) or State()
    fields = fields_of(content)
    either = one_of(fields)
    lang = page.lang

    def copy(value):  # a control always has a name, whatever languages its label is written in
        return page.text(value) or page.text(_any(value))

    drawn = []
    first_wrong = next((f["id"] for f in fields if f["id"] in state.errors), None)
    for n, f in enumerate(fields):
        kind, code = f["kind"], state.errors.get(f["id"])
        example = copy(f.get("example")) or (country_phone.example(country) if kind == "phone" else "")
        beside = {"phone": "email", "email": "phone"}.get(kind)
        drawn.append({
            "id": f"{uid}-{f['id']}", "name": f["id"], "kind": kind, "label": copy(f.get("label")),
            "required": f["required"], "optional": not f["required"] and f["id"] not in either and kind != "consent",
            "input": {**_INPUTS.get(kind, {}), **({"placeholder": example} if example else {})}, "max": CAPS[kind],
            "half": beside is not None and any(fields[m]["kind"] == beside for m in (n - 1, n + 1) if 0 <= m < len(fields)),
            "options": [(o["id"], copy(o["text"])) for o in f["options"]],
            "value": state.values.get(f["id"], ""),
            "error": _message(code, f, lang, country) if code else "", "focus": f["id"] == first_wrong,
            "hint": f"{uid}-reach" if f["id"] in either else None,
            "says": {"required": _message("required", f, lang, country) if f["required"] else None,
                     "invalid": _message("invalid", f, lang, country) if kind in ("phone", "email", "date") else None},
            "phone": country_phone.rules(country) if kind == "phone" else None,
        })
    return {
        "action": page.form_address(sid), "fields": drawn, "sent": state.sent, "refused": bool(state.errors),
        "one_of": " ".join(either), "one_of_last": max((n for n, f in enumerate(fields) if f["id"] in either), default=None),
        "hint_id": f"{uid}-reach", "say": lambda key: words(key, lang),
    }
