"""Joining the tax authority's (ETA) e-receipt system: what the shop registered there, and what is missing.

Set-up only (slice R1 of the ETA plan): nothing here makes a receipt or talks to the authority, and
`setup` says so (`sending`). It is on for the workspaces in ETA_WORKSPACES and doesn't exist for the others.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import date

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.framework import tenant_secrets
from app.platform.audit.service import log as audit
from app.platform.settings import vat
from app.platform.tenancy.clock import today

# The longest text the authority takes in each field (its receipt v1.2 document).
LONGEST = {"trade_name": 200, "code": 50, "governate": 100, "region_city": 100, "street": 200, "building_number": 100,
           "name": 64, "serial": 100, "client_id": 200, "client_secret": 500}
BRANCH_FIELDS = ("code", "governate", "region_city", "street", "building_number")
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")

FIELDS = {
    "trade_name": ("الاسم التجاري", "the trade name"), "activity_code": ("كود النشاط", "the activity code"),
    "code": ("كود الفرع", "the branch code"), "governate": ("المحافظة", "the governorate"),
    "region_city": ("المدينة أو الحي", "the city or district"), "street": ("الشارع", "the street"),
    "building_number": ("رقم المبنى", "the building number"), "name": ("اسم نقطة البيع", "the till's name"),
    "serial": ("الرقم المسلسل", "the serial number"), "client_id": ("Client ID", "the client ID"),
    "client_secret": ("Client Secret", "the client secret"), "expires_on": ("تاريخ الانتهاء", "the end date"),
}
PROBLEMS = {
    "empty": ("اكتب {what}", "Write {what}"),
    "long": ("{what}: {n} حرف كحد أقصى", "{what}: at most {n} characters"),
    "activity_code": ("كود النشاط من 4 أرقام، زي المكتوب في بياناتك على موقع الضرائب",
                      "The activity code is 4 digits, as in your details on the tax authority's site"),
    "ended": ("تاريخ انتهاء البيانات دي فات. هات بيانات جديدة من موقع الضرائب",
              "These details have already ended. Get new ones from the tax authority's site"),
    "code_taken": ("الكود ده متسجل لفرع تاني عندك", "Another of your branches already has this code"),
    "serial_taken": ("الرقم المسلسل ده متسجل لنقطة بيع تانية عندك", "Another of your tills already has this serial number"),
    "branch": ("الفرع مش موجود", "The branch wasn't found"),
    "till": ("نقطة البيع مش موجودة", "The till wasn't found"),
    "no_key": ("مش هينفع نحفظ بيانات الربط دلوقتي: سيرفر ميزان لسه مش متجهز لحفظها مشفّرة. كلّم الدعم",
               "The connection can't be saved yet: Mizan's server isn't set up to keep it encrypted. Contact support"),
}


class EtaError(ValueError):
    """What the shop entered can't be kept, in the screen's language, with the HTTP status that says it."""

    def __init__(self, problem: str, lang: str = "ar", *, field: str | None = None, status: int = 422, **words):
        en = lang == "en"
        what = FIELDS[field][en] if field else ""
        said = PROBLEMS[problem][en].format(what=what, **words)
        self.status = status
        super().__init__(said[:1].upper() + said[1:])


def on_for(slug: str | None) -> bool:
    names = {x.strip().lower() for x in settings.ETA_WORKSPACES.split(",") if x.strip()}
    return "*" in names or (slug or "").strip().lower() in names


def _clean(field: str, value: object, lang: str) -> str:
    v = " ".join(str(value or "").split())
    if not v:
        raise EtaError("empty", lang, field=field)
    if len(v) > LONGEST[field]:
        raise EtaError("long", lang, field=field, n=LONGEST[field])
    return v


async def _environment(db: AsyncSession, tenant_id: uuid.UUID) -> str:
    return await db.scalar(text("SELECT environment FROM eta_profile WHERE tenant_id = :t"), {"t": tenant_id}) or "preprod"


# ── what the shop answers ────────────────────────────────────────────────────────────────────

async def save_profile(db: AsyncSession, tenant_id: uuid.UUID, given: dict, lang: str) -> None:
    """The details sent, leaving the others; an empty one is cleared."""
    new: dict = {}
    if "trade_name" in given:
        new["trade_name"] = _clean("trade_name", given["trade_name"], lang) if str(given["trade_name"] or "").strip() else None
    if "activity_code" in given:
        code = str(given["activity_code"] or "").translate(_DIGITS).strip()
        if code and not re.fullmatch(r"[0-9]{4}", code):
            raise EtaError("activity_code", lang)
        new["activity_code"] = code or None
    if "start_date" in given:
        new["start_date"] = given["start_date"]
    await db.execute(text("INSERT INTO eta_profile (tenant_id) VALUES (:t) ON CONFLICT (tenant_id) DO NOTHING"), {"t": tenant_id})
    if new:
        await db.execute(text(f"UPDATE eta_profile SET {', '.join(f'{k} = :{k}' for k in new)}, updated_at = now() WHERE tenant_id = :t"),
                         {"t": tenant_id, **new})


async def _own_branch(db: AsyncSession, tenant_id: uuid.UUID, warehouse_id: uuid.UUID, lang: str) -> None:
    if not await db.scalar(text("SELECT 1 FROM warehouses WHERE id = :w AND tenant_id = :t"), {"w": warehouse_id, "t": tenant_id}):
        raise EtaError("branch", lang, status=404)


async def save_branch(db: AsyncSession, tenant_id: uuid.UUID, warehouse_id: uuid.UUID, given: dict, lang: str) -> None:
    await _own_branch(db, tenant_id, warehouse_id, lang)
    new = {f: _clean(f, given.get(f), lang) for f in BRANCH_FIELDS}
    try:
        await db.execute(text("""
            INSERT INTO eta_branches (warehouse_id, tenant_id, code, governate, region_city, street, building_number)
            VALUES (:w, :t, :code, :governate, :region_city, :street, :building_number)
            ON CONFLICT (warehouse_id) DO UPDATE SET code = EXCLUDED.code, governate = EXCLUDED.governate,
                region_city = EXCLUDED.region_city, street = EXCLUDED.street, building_number = EXCLUDED.building_number
        """), {"w": warehouse_id, "t": tenant_id, **new})
    except IntegrityError:
        raise EtaError("code_taken", lang, status=409) from None


async def add_till(db: AsyncSession, tenant_id: uuid.UUID, warehouse_id: uuid.UUID, name: str, serial: str, lang: str) -> None:
    await _own_branch(db, tenant_id, warehouse_id, lang)
    try:
        await db.execute(text("INSERT INTO eta_tills (tenant_id, warehouse_id, name, serial) VALUES (:t, :w, :n, :s)"),
                         {"t": tenant_id, "w": warehouse_id, "n": _clean("name", name, lang), "s": _clean("serial", serial, lang)})
    except IntegrityError:
        raise EtaError("serial_taken", lang, status=409) from None


async def set_till_active(db: AsyncSession, tenant_id: uuid.UUID, till_id: uuid.UUID, active: bool, lang: str) -> None:
    done = await db.execute(text("UPDATE eta_tills SET active_at = CASE WHEN :a THEN COALESCE(active_at, now()) END"
                                 " WHERE id = :i AND tenant_id = :t"), {"a": active, "i": till_id, "t": tenant_id})
    if not done.rowcount:
        raise EtaError("till", lang, status=404)


async def remove_till(db: AsyncSession, tenant_id: uuid.UUID, till_id: uuid.UUID, lang: str) -> None:
    done = await db.execute(text("DELETE FROM eta_tills WHERE id = :i AND tenant_id = :t"), {"i": till_id, "t": tenant_id})
    if not done.rowcount:
        raise EtaError("till", lang, status=404)


async def save_connection(db: AsyncSession, user, client_id: str, client_secret: str, expires_on: date | None, lang: str) -> None:
    """The ID and secret ETA gave the shop for its accounting system, encrypted together."""
    if not tenant_secrets.available():
        raise EtaError("no_key", lang, status=409)
    client_id, client_secret = _clean("client_id", client_id, lang), _clean("client_secret", client_secret, lang)
    if expires_on is None:
        raise EtaError("empty", lang, field="expires_on")
    if expires_on < today():
        raise EtaError("ended", lang)
    environment = await _environment(db, user.tenant_id)
    await tenant_secrets.save(db, user.tenant_id, f"eta:{environment}",
                              json.dumps({"client_id": client_id, "client_secret": client_secret}),
                              hint=client_id[-4:] if len(client_id) >= 12 else None, expires_on=expires_on)
    await audit(db, "eta_connection", "save", user.id, user.full_name, changes={"environment": environment, "expires_on": str(expires_on)})


async def remove_connection(db: AsyncSession, user) -> None:
    environment = await _environment(db, user.tenant_id)
    if await tenant_secrets.remove(db, user.tenant_id, f"eta:{environment}"):
        await audit(db, "eta_connection", "remove", user.id, user.full_name, changes={"environment": environment})


# ── what is there, and what is missing ───────────────────────────────────────────────────────

async def _branches(db: AsyncSession, tenant_id: uuid.UUID) -> list[dict]:
    """The branches in use. One needs registering when it sells: it is a showroom or has sold; with no
    showroom at all, nothing tells the shop from its store, so all of them do."""
    rows = (await db.execute(text("""
        SELECT w.id, w.name, e.code, e.governate, e.region_city, e.street, e.building_number,
               w.warehouse_type = 'showroom' OR EXISTS (SELECT 1 FROM sales s WHERE s.warehouse_id = w.id AND s.tenant_id = :t)
               OR NOT EXISTS (SELECT 1 FROM warehouses o WHERE o.tenant_id = :t AND o.is_active AND o.warehouse_type = 'showroom') AS sells
          FROM warehouses w LEFT JOIN eta_branches e ON e.warehouse_id = w.id
         WHERE w.tenant_id = :t AND w.is_active ORDER BY w.created_at, w.name
    """), {"t": tenant_id})).all()
    return [{"id": str(r.id), "name": r.name, "sells": r.sells,
             "registered": {f: getattr(r, f) for f in BRANCH_FIELDS} if r.code is not None else None} for r in rows]


async def _connection(db: AsyncSession, tenant_id: uuid.UUID, environment: str) -> dict:
    kept = await tenant_secrets.about(db, tenant_id, f"eta:{environment}")
    if kept is None:
        return {"state": "none", "client_id_end": None, "expires_on": None, "days_left": None, "saved_at": None}
    left = (kept["expires_on"] - today()).days if kept["expires_on"] else None
    return {"state": "unreadable" if not kept["readable"] else "ended" if left is not None and left < 0 else "saved", "client_id_end": kept["hint"],
            "expires_on": kept["expires_on"] and kept["expires_on"].isoformat(), "days_left": left, "saved_at": kept["saved_at"].isoformat()}


async def setup(db: AsyncSession, tenant_id: uuid.UUID) -> dict:
    """Everything the set-up screen shows. `ready`: every step is done. `sending` stays false until
    receipts are made (slices R4 to R6)."""
    p = (await db.execute(text("SELECT environment, trade_name, activity_code, start_date FROM eta_profile WHERE tenant_id = :t"),
                          {"t": tenant_id})).first()
    environment = p.environment if p else "preprod"
    tax_number = (await vat.vat_settings(db)).tax_number
    branches, connection = await _branches(db, tenant_id), await _connection(db, tenant_id, environment)
    tills = [{"id": str(r.id), "warehouse_id": str(r.warehouse_id), "name": r.name, "serial": r.serial, "active": r.active_at is not None}
             for r in (await db.execute(text("SELECT id, warehouse_id, name, serial, active_at FROM eta_tills WHERE tenant_id = :t"
                                             " ORDER BY created_at, name"), {"t": tenant_id})).all()]
    selling = [b for b in branches if b["sells"]]
    unregistered = [b["id"] for b in selling if not b["registered"]]
    with_till = {t["warehouse_id"] for t in tills if t["active"]}
    profile = {"trade_name": p.trade_name if p else None, "activity_code": p.activity_code if p else None,
               "start_date": p.start_date.isoformat() if p and p.start_date else None}
    without_till = [b["id"] for b in selling if b["id"] not in with_till]
    steps = [
        {"id": "tax_number", "done": bool(tax_number), "missing": []},
        {"id": "profile", "done": all(profile.values()), "missing": [k for k, v in profile.items() if not v]},
        {"id": "branches", "done": bool(selling) and not unregistered, "missing": unregistered},
        {"id": "tills", "done": bool(selling) and not without_till, "missing": without_till},
        {"id": "connection", "done": connection["state"] == "saved", "missing": []},
    ]
    return {"environment": environment, "sending": False, "ready": all(s["done"] for s in steps), "steps": steps,
            "tax_number": vat.format_tax_number(tax_number), "profile": profile, "branches": branches, "tills": tills,
            "connection": connection}
