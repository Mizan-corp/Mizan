"""What an import reads: its columns (with their Arabic and English titles), its options, how a
file's headers are matched to the columns, and how one cell becomes a value or a plain message."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

from app.platform.imports.values import (
    Marks, UnclearNumber, clean_phone, clean_text, header_parts, normalize_header, parse_number,
)


@dataclass(frozen=True)
class Msg:
    """A message for a person, in Arabic and in English."""
    ar: str
    en: str

    def as_dict(self) -> dict:
        return {"message": self.ar, "message_en": self.en}


@dataclass
class Column:
    key: str
    label: str
    label_en: str
    kind: str = "text"  # text | money | signed_money | qty | choice | phone | email | field
    required: bool = False
    max_length: int | None = None
    maximum: Decimal | None = None
    help: str = ""
    help_en: str = ""
    example: object = None
    aliases: tuple[str, ...] = ()
    # choice: the accepted spellings (normalized) → the stored value
    choices: dict[str, str] = field(default_factory=dict)
    choices_help: str = ""
    # field: the custom field's definition (app/framework/fields.py)
    definition: dict | None = None

    def names(self) -> set[str]:
        out = {normalize_header(self.key), normalize_header(self.label), normalize_header(self.label_en)}
        out.update(normalize_header(a) for a in self.aliases)
        out.discard("")
        return out

    def header(self) -> str:
        return f"{self.label} / {self.label_en}"

    def as_dict(self) -> dict:
        return {"key": self.key, "label": self.label, "label_en": self.label_en, "required": self.required,
                "help": self.help, "help_en": self.help_en}


@dataclass
class Option:
    key: str
    label: str
    label_en: str
    default: object
    choices: list[dict] | None = None  # [{"value", "label", "label_en"}]; None: a yes/no option
    help: str = ""
    help_en: str = ""

    def as_dict(self) -> dict:
        return {"key": self.key, "label": self.label, "label_en": self.label_en, "default": self.default,
                "choices": self.choices, "help": self.help, "help_en": self.help_en,
                "type": "choice" if self.choices else "bool"}

    def read(self, value):
        if self.choices:
            allowed = [c["value"] for c in self.choices]
            return value if value in allowed else self.default
        return bool(value) if value is not None else self.default


def auto_map(headers: list[str], columns: list[Column]) -> dict[str, int | None]:
    """Which header (by position) each column reads: a header names a column by its Arabic or English
    title, its key or one of its other names, whole or as one half of «عربي / English». Each header
    and each column is used once; the first match wins."""
    taken: set[int] = set()
    out: dict[str, int | None] = {c.key: None for c in columns}
    parts = [header_parts(h) for h in headers]
    # Exact names first, then the same names without spaces ("E-mail address" is «email address»).
    for squash in (False, True):
        for col in columns:
            if out[col.key] is not None:
                continue
            names = {n.replace(" ", "") for n in col.names()} if squash else col.names()
            for i, ps in enumerate(parts):
                if i not in taken and any((p.replace(" ", "") if squash else p) in names for p in ps):
                    out[col.key] = i
                    taken.add(i)
                    break
    return out


def checked_mapping(given: dict | None, headers: list[str], columns: list[Column]) -> dict[str, int | None]:
    """The mapping a person sent, kept to known columns and real header positions; columns they
    didn't send fall back to the automatic match."""
    auto = auto_map(headers, columns)
    if not isinstance(given, dict):
        return auto
    out: dict[str, int | None] = {}
    for col in columns:
        if col.key not in given:
            out[col.key] = auto[col.key]
            continue
        v = given[col.key]
        out[col.key] = v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v < len(headers) else None
    return out


EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_DECIMALS = {"money": Decimal("0.01"), "signed_money": Decimal("0.01"), "qty": Decimal("0.001")}


def is_number(col: Column) -> bool:
    if col.kind != "field":
        return col.kind in _DECIMALS
    from app.framework.fields import type_of

    return type_of(col.definition or {}) in ("number", "money")


def _not_read(col: Column, text: str, exc: ValueError) -> Msg:
    if isinstance(exc, UnclearNumber):
        return Msg(f"«{col.label}» بيتقري بطريقتين: «{text}»", f"«{col.label_en}» can be read two ways: «{text}»")
    return Msg(f"«{col.label}» مش رقم: «{text}»", f"«{col.label_en}» is not a number: «{text}»")


def read_cell(col: Column, raw, marks: Marks = Marks()) -> tuple[object, Msg | None]:
    """A cell's value for the column, or the message saying what is wrong with it. An empty cell is
    (None, None): whether it is allowed is the importer's call (required columns). `marks`: how the
    column writes its numbers."""
    if col.kind == "phone":
        text = clean_phone(raw)
    else:
        text = clean_text(raw)
    if text is None:
        return None, None
    label, label_en = col.label, col.label_en
    if col.kind in _DECIMALS:
        try:
            number = parse_number(raw, marks)
        except ValueError as exc:
            return None, _not_read(col, text, exc)
        if number < 0 and col.kind != "signed_money":
            return None, Msg(f"«{label}» لازم يكون صفر أو أكتر", f"«{label_en}» must be zero or more")
        limit = col.maximum or Decimal("9999999999")
        if abs(number) > limit:
            return None, Msg(f"«{label}» أكبر من المسموح ({limit:,})", f"«{label_en}» is larger than allowed ({limit:,})")
        return number.quantize(_DECIMALS[col.kind], rounding=ROUND_HALF_UP), None
    if col.kind == "choice":
        value = col.choices.get(normalize_header(text))
        if value is None:
            return None, Msg(f"«{label}» قيمة مش معروفة: «{text}» — المسموح: {col.choices_help}",
                             f"«{label_en}» has an unknown value: «{text}» (allowed: {col.choices_help})")
        return value, None
    if col.kind == "email":
        text = text.replace(" ", "")
        if not EMAIL.match(text) or len(text) > (col.max_length or 254):
            return None, Msg(f"«{label}» مش إيميل صحيح: «{text}»", f"«{label_en}» is not a valid email: «{text}»")
        return text.lower(), None
    if col.kind == "field":
        return _field_value(col, raw, text, marks)
    if col.max_length and len(text) > col.max_length:
        return None, Msg(f"«{label}» أطول من {col.max_length} حرف", f"«{label_en}» is longer than {col.max_length} characters")
    return text, None


_YES = {"1", "true", "yes", "y", "نعم", "اه", "ايوه", "صح"}
_NO = {"0", "false", "no", "n", "لا", "لأ", "خطا"}


def _field_value(col: Column, raw, text: str, marks: Marks):
    """A custom field's cell in the shape fields.clean_extra expects (it checks it again)."""
    from app.framework.fields import LIMITS, option_values, type_of

    kind = type_of(col.definition or {})
    bad = Msg(f"«{col.label}» قيمة مش صالحة: «{text}»", f"«{col.label_en}» has an invalid value: «{text}»")
    if kind in ("number", "money"):
        try:
            n = parse_number(raw, marks)
        except ValueError as exc:
            return None, _not_read(col, text, exc)
        return str(n), None
    if kind == "bool":
        n = normalize_header(text)
        if n in _YES:
            return True, None
        if n in _NO:
            return False, None
        return None, bad
    if kind == "date":
        if isinstance(raw, (datetime, date)):
            return (raw.date() if isinstance(raw, datetime) else raw).isoformat(), None
        from app.platform.imports.values import to_ascii_digits

        t = to_ascii_digits(text).replace("/", "-").replace(".", "-")
        for fmt in ("%Y-%m-%d", "%d-%m-%Y"):
            try:
                return datetime.strptime(t[:10], fmt).date().isoformat(), None
            except ValueError:
                continue
        return None, bad
    if kind in ("choice", "multi_choice"):
        options = option_values(col.definition or {})
        found = []
        for part in ([text] if kind == "choice" else re.split(r"[،,]", text)):
            match = next((o for o in options if normalize_header(str(o)) == normalize_header(part)), None)
            if match is None:
                return None, bad
            found.append(match)
        return (found[0] if kind == "choice" else found), None
    return text[:LIMITS.get(kind, 500)], None
