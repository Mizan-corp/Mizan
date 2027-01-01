"""One typed field system for records (ADR-006 D1 phase 4; ERP-GAPS G4, SYSTEM-REVIEW R19/R20).

Records that variants extend (a product, a sale, a repair ticket…) keep extra values in an
`extra` JSON column. Which fields exist is data:
1. each active variant declares defaults in variant.json: "fields": {"product": [{...}]};
2. the workspace overrides them (labels, required, hidden, options, more flags) or adds its own
   (workspace_fields), from Settings › Fields (`/settings/fields`).

A field: {"key", "label", "label_en", "type", "required", "hidden", "searchable", "sensitive",
"public", "options" (choice, multi_choice), "ref" (reference: another record), "schema"
(structured: the JSON shape the variant ships)}.

- Types (TYPES): text, long_text, number (exact decimal, stored as a string), money (2 places,
  stored as a string), date, bool, choice, multi_choice, reference (a record's id), structured.
  `boolean` and `select`, the names used before, still read as `bool` and `choice`.
- `sensitive`: shown as MASK in lists to a role without the `privacy` permission, and to everyone in a
  downloaded file. Never printed: a paper that prints a record's fields leaves it out;
  a form that sends MASK back keeps the stored value. A sensitive field is never `public`.
  `opens_with` (a variant's): the permissions that open its value beside `privacy`, for work that can't be
  done without it. `kept_until` "closed" (a variant's): the record's module wipes it when the record closes.
- `public`: may be shown on the site (a ticket's device model), never a sensitive one.
- `on_card` (a variant's product choice): the site says it. The product's page has it among the specs, and the product's
  card shows it when it is one of the listed values ("used", never "new").
- `searchable` (a variant's): the record's table has an expression index on the value, named
  ix_<table>_extra_<key>, added by a migration (tests check every one exists).
"""
from __future__ import annotations

import json
import re
import uuid
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException
from sqlalchemy import Boolean, DateTime, Integer, String, UniqueConstraint, func, select, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.framework import variants
from app.platform.tenancy.context import TenantScoped

# Record -> the table holding its `extra`. An appointment has no table until the appointments
# engine (PLAN M3-13); variants may already declare its fields.
RECORDS: dict[str, str | None] = {
    "product": "products", "sale": "sales", "sale_line": "sale_items", "customer": "customers",
    "supplier": "suppliers", "purchase_line": "purchase_order_items",
    "repair_ticket": "repair_tickets", "service_request": "helpdesk_enquiries",
    "website_order": "storefront_orders", "site_customer": "site_customers", "appointment": None,
}
RECORD_LABELS = {
    "product": ("الأصناف", "Products"), "sale": ("المبيعات", "Sales"), "sale_line": ("بنود المبيعات", "Sale lines"),
    "customer": ("العملاء", "Customers"), "supplier": ("الموردين", "Suppliers"),
    "purchase_line": ("بنود المشتريات", "Purchase lines"), "repair_ticket": ("تذاكر الصيانة", "Repair tickets"),
    "service_request": ("طلبات الخدمة", "Service requests"), "website_order": ("طلبات الموقع", "Website orders"),
    "site_customer": ("عملاء الموقع", "Site customers"), "appointment": ("المواعيد", "Appointments"),
}
TYPES = ("text", "long_text", "number", "money", "date", "bool", "choice", "multi_choice", "reference", "structured")
ALIASES = {"boolean": "bool", "select": "choice"}
OWNER_TYPES = ("text", "long_text", "number", "money", "date", "bool", "choice", "multi_choice")
WITH_OPTIONS = ("choice", "multi_choice")
FLAGS = ("required", "searchable", "sensitive", "public")
KEY = re.compile(r"^[a-z][a-z0-9_]{0,47}$")
MASK = "••••"
PRIVACY = "privacy"
LIMITS = {"text": 500, "long_text": 4000}
STRUCTURED_BYTES = 16_000


class WorkspaceField(TenantScoped, Base):
    """A workspace's own field, or its change to a variant's field (same key)."""
    __tablename__ = "workspace_fields"
    __table_args__ = (UniqueConstraint("tenant_id", "record", "key", name="uq_workspace_fields_key"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    record: Mapped[str] = mapped_column(String(32), nullable=False)
    key: Mapped[str] = mapped_column(String(48), nullable=False)
    definition: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    hidden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def type_of(field: dict) -> str:
    kind = field.get("type") or "text"
    return ALIASES.get(kind, kind)


def option_values(field: dict) -> list:
    """A choice's allowed values: options are values, or {"value", "label", "label_en"}."""
    return [o.get("value") if isinstance(o, dict) else o for o in field.get("options") or []]


def _normalized(field: dict) -> dict:
    out = {**field, "type": type_of(field), "hidden": bool(field.get("hidden"))}
    for flag in FLAGS:
        out[flag] = bool(field.get(flag))
    if out["sensitive"]:
        out["public"] = False
    return out


def variant_fields(record: str, activity_id: str | None) -> list[dict]:
    """The fields the workspace's variants add to a record, in order: a module's own `standard` where the activity has none."""
    out: list[dict] = []
    for module_id in variants.all_variants():
        for f in (variants.variant(module_id, activity_id).get("fields") or {}).get(record, []):
            if isinstance(f, dict) and f.get("key"):
                out.append({**f, "source": f"{module_id}.{variants.variant_of(module_id, activity_id)}"})
    return out


async def fields_for(db: AsyncSession, record: str, activity_id: str | None, include_hidden: bool = False) -> list[dict]:
    """Variant fields with the workspace's changes, then the workspace's own fields."""
    merged = {f["key"]: f for f in variant_fields(record, activity_id)}
    order = list(merged)
    rows = (await db.execute(select(WorkspaceField).where(WorkspaceField.record == record)
                             .order_by(WorkspaceField.position, WorkspaceField.created_at))).scalars().all()
    for row in rows:
        base = merged.get(row.key)
        change = dict(row.definition or {})
        if base is not None:
            change.pop("type", None)  # a variant's field keeps its type (values exist)
            if base.get("sensitive"):
                change.pop("sensitive", None)  # and stays sensitive
        merged[row.key] = {**(base or {"source": "workspace"}), **change, "key": row.key, "hidden": row.hidden}
        if row.key not in order:
            order.append(row.key)
    out = [_normalized(merged[k]) for k in order]
    return out if include_hidden else [f for f in out if not f["hidden"]]


def _number(value, places: int | None = None) -> str:
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ValueError
    d = Decimal(str(value).strip())
    if not d.is_finite() or abs(d) >= Decimal(10) ** 12:
        raise ValueError
    if places is not None:
        if d != d.quantize(Decimal(1).scaleb(-places)):
            raise ValueError
        return str(d.quantize(Decimal(1).scaleb(-places)))
    text_ = format(d.normalize(), "f")
    return "0" if text_ in ("-0", "") else text_


def _shape_ok(value, schema: dict, depth: int = 0) -> bool:
    """A small JSON Schema subset for `structured` fields: type, properties, required,
    additionalProperties (false), items, enum, maxItems, maxLength, minimum, maximum."""
    if depth > 8 or not isinstance(schema, dict):
        return False
    kind = schema.get("type")
    checks = {"object": dict, "array": list, "string": str, "boolean": bool}
    if kind in checks and not isinstance(value, checks[kind]):
        return False
    if kind in ("number", "integer") and (isinstance(value, bool) or not isinstance(value, (int, float))
                                          or kind == "integer" and not isinstance(value, int)):
        return False
    if "enum" in schema and value not in schema["enum"]:
        return False
    if isinstance(value, str) and len(value) > schema.get("maxLength", 2000):
        return False
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"] or "maximum" in schema and value > schema["maximum"]:
            return False
    if isinstance(value, dict):
        props = schema.get("properties") or {}
        if any(k not in value for k in schema.get("required") or []):
            return False
        if schema.get("additionalProperties") is False and any(k not in props for k in value):
            return False
        sub = schema.get("additionalProperties") if isinstance(schema.get("additionalProperties"), dict) else None
        return all(_shape_ok(v, props[k] if k in props else sub, depth + 1) for k, v in value.items()
                   if k in props or sub is not None)
    if isinstance(value, list):
        if len(value) > schema.get("maxItems", 500):
            return False
        return "items" not in schema or all(_shape_ok(v, schema["items"], depth + 1) for v in value)
    return True


def _coerce(field: dict, value):
    kind = type_of(field)
    label = field.get("label") or field["key"]
    try:
        if kind == "number":
            return _number(value)
        if kind == "money":
            return _number(value, 2)
        if kind == "bool":
            if isinstance(value, bool):
                return value
            if str(value).lower() in ("true", "1", "yes"):
                return True
            if str(value).lower() in ("false", "0", "no"):
                return False
            raise ValueError
        if kind == "date":
            return date.fromisoformat(str(value)[:10]).isoformat()
        if kind == "choice":
            if value not in option_values(field):
                raise ValueError
            return value
        if kind == "multi_choice":
            if not isinstance(value, list) or any(v not in option_values(field) for v in value):
                raise ValueError
            return [v for v in option_values(field) if v in value]
        if kind == "reference":
            return str(uuid.UUID(str(value)))
        if kind == "structured":
            if not isinstance(value, (dict, list)) or len(json.dumps(value)) > STRUCTURED_BYTES:
                raise ValueError
            if field.get("schema") and not _shape_ok(value, field["schema"]):
                raise ValueError
            return value
        if not isinstance(value, (str, int, float)) or isinstance(value, bool):
            raise ValueError
        return str(value).strip()[:LIMITS.get(kind, 500)]
    except (TypeError, ValueError, InvalidOperation, AttributeError):
        raise HTTPException(422, f"قيمة غير صالحة للحقل «{label}»") from None


async def _reference_exists(db: AsyncSession, field: dict, value: str) -> bool:
    table = RECORDS.get(field.get("ref") or "")
    if not table:
        return True
    return bool(await db.scalar(text(f"SELECT 1 FROM {table} WHERE id = CAST(:id AS uuid)"), {"id": value}))


async def clean_extra(db: AsyncSession, record: str, extra: dict | None, activity_id: str | None,
                      *, partial: bool = False, current: dict | None = None, system: bool = False) -> dict:
    """Validate a record's extra values against its fields. Unknown keys are refused; read-only
    fields are set by rules only (`system`); a sensitive field sent back as MASK keeps its value;
    required visible fields must be set (unless `partial`, e.g. an update that doesn't touch them)."""
    fields = {f["key"]: f for f in await fields_for(db, record, activity_id, include_hidden=True)}
    out = dict(current or {})
    for key, value in (extra or {}).items():
        field = fields.get(key)
        if field is None:
            raise HTTPException(422, f"حقل غير معروف: {key}")
        if field.get("readonly") and not system:
            continue  # filled by the variant's rules, not by the client
        if field["sensitive"] and value == MASK:
            continue  # the form showed it masked and didn't change it
        if value is None or value == "" or value == []:
            out.pop(key, None)
            continue
        out[key] = _coerce(field, value)
        if field["type"] == "reference" and not await _reference_exists(db, field, out[key]):
            raise HTTPException(422, f"قيمة غير صالحة للحقل «{field.get('label') or key}»")
    if not partial:
        missing = [f.get("label") or k for k, f in fields.items()
                   if f.get("required") and not f.get("hidden") and out.get(k) in (None, "", [])]
        if missing:
            raise HTTPException(422, f"حقول مطلوبة: {'، '.join(missing)}")
    return out


# ── Sensitive and public values ──────────────────────────────────────────────────────────────

def sees_sensitive(user) -> bool:
    from app.platform.permissions.access import can

    return user is not None and can(user, PRIVACY)


def may_open(user, field: dict) -> bool:
    """Whether `user` may open this sensitive field's value, where a record gives it on its own."""
    from app.platform.permissions.access import can

    return user is not None and any(can(user, p) for p in (PRIVACY, *(field.get("opens_with") or ())))


async def masker(db: AsyncSession, record: str, user, activity_id: str | None = None) -> Callable[[dict | None], dict | None]:
    """A function giving a record's `extra` as `user` may see it: sensitive values become MASK
    without the `privacy` permission. It returns a copy; the stored dict is never changed."""
    if sees_sensitive(user):
        return lambda extra: extra
    if activity_id is None:
        from app.framework.hooks import workspace_activity

        activity_id = await workspace_activity(db)
    keys = {f["key"] for f in await fields_for(db, record, activity_id, include_hidden=True) if f["sensitive"]}
    if not keys:
        return lambda extra: extra

    def mask(extra: dict | None) -> dict | None:
        if not isinstance(extra, dict) or not keys & set(extra):
            return extra
        return {k: (MASK if k in keys and v not in (None, "") else v) for k, v in extra.items()}
    return mask


def public_values(fields: list[dict], extra: dict | None) -> dict:
    """The values a public page may show: `public` fields that aren't sensitive or hidden."""
    allowed = {f["key"] for f in fields if f["public"] and not f["sensitive"] and not f["hidden"]}
    return {k: v for k, v in (extra or {}).items() if k in allowed}


# ── The owner's field editor (Settings › Fields) ─────────────────────────────────────────────

def check_definition(definition: dict, base: dict | None = None) -> dict:
    """A workspace field definition, cleaned. With `base` (a variant's field), only what the owner
    may change on it: labels, flags and choices; its type stays and a sensitive field stays so."""
    kind = type_of(base or definition)
    if base is None and kind not in OWNER_TYPES:
        raise HTTPException(422, f"نوع حقل غير معروف: {kind}")
    out: dict = {} if base else {"type": kind}
    for k in ("label", "label_en"):
        value = str(definition.get(k) or "").strip()[:128]
        if value:
            out[k] = value
    for flag in FLAGS:
        out[flag] = bool(definition.get(flag))
    if base and base.get("sensitive"):
        out["sensitive"] = True
    if out["sensitive"] and out["public"]:
        raise HTTPException(422, "الحقل الحساس لا يظهر في الموقع")
    if kind in WITH_OPTIONS:
        options = definition.get("options")
        if options is None and base:
            options = base.get("options")
        if base is None or options != (base.get("options") or []):
            options = [str(o).strip()[:64] for o in options or [] if isinstance(o, (str, int)) and str(o).strip()]
            options = list(dict.fromkeys(options))[:100]
        if not options:
            raise HTTPException(422, "حقل الاختيار يحتاج خيارات")
        out["options"] = options
    return out
