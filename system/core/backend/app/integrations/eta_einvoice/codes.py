"""The tax authority's code of each product, and of each unit it is sold in (ETA slice R2).

A receipt's line needs one of these (ETA's e-receipt guide, p. 14-19, and its FAQ of 31 Jan 2024):

- **GS1**: the product's factory barcode, 13 digits. It needs no approval.
- **EGS**: the shop's own code, `EG-<tax number>-<its code>`, once the authority approved it (15 days).
- **Until then**, the product group's code (8 digits starting with 1000), sent as GS1.

So a product's own code is used when it is ready, else its category's. A product with neither is listed as
lacking one: a guessed code would be refused, and one refused receipt refuses the whole batch it is in.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.eta_einvoice.messages import EtaError
from app.platform.imports.values import to_ascii_digits

PAGE = 50
SHOW = ("without", "waiting", "own", "all")

# The authority's unit codes a shop sells by, of its published list: code -> (Arabic, English).
UNITS = {
    "EA": ("قطعة / عدد", "Each"), "BOX": ("صندوق / علبة", "Box"), "PK": ("عبوة / باكيت", "Pack"), "CT": ("كرتونة", "Carton"),
    "CS": ("شنطة / حقيبة", "Case"), "BG": ("شيكارة", "Bag"), "SK": ("كيس", "Sack"), "BO": ("زجاجة", "Bottle"), "CA": ("علبة صفيح", "Canister"),
    "DRM": ("برميل / أسطوانة", "Drum"), "PF": ("بالتة", "Pallet"), "KGM": ("كيلوجرام", "Kilogram"), "GRM": ("جرام", "Gram"),
    "TNE": ("طن", "Tonne"), "LB": ("رطل", "Pound"), "ONZ": ("أوقية", "Ounce"), "LTR": ("لتر", "Litre"), "M": ("متر", "Metre"),
    "CMT": ("سنتيمتر", "Centimetre"), "INH": ("بوصة", "Inch"), "FOT": ("قدم", "Foot"), "YRD": ("ياردة", "Yard"),
    "MTK": ("متر مربع", "Square metre"), "MTQ": ("متر مكعب", "Cubic metre"), "HUR": ("ساعة", "Hour"), "DAY": ("يوم", "Day"),
    "WEE": ("أسبوع", "Week"), "MON": ("شهر", "Month"), "ANN": ("سنة", "Year"), "JOB": ("شغلانة / خدمة", "Job"),
}
# Units with one meaning only. «علبة», «كيس» and the like can be several of the codes: the shop says which.
_USUAL = {
    "EA": ("عدد", "قطعة", "قطعه", "حبة", "حبه", "وحدة", "وحده", "piece", "pieces", "pcs", "pc", "each", "unit"),
    "KGM": ("كجم", "كج", "كيلو", "كيلوجرام", "كيلو جرام", "kg", "kilo", "kilogram"), "GRM": ("جرام", "جم", "gram", "g"), "TNE": ("طن", "ton", "tonne"),
    "LTR": ("لتر", "liter", "litre", "l"), "M": ("متر", "meter", "metre", "m"), "CMT": ("سم", "سنتيمتر", "cm"),
    "MTK": ("متر مربع", "م2", "م²", "m2", "m²", "sqm"), "MTQ": ("متر مكعب", "م3", "م³", "m3", "m³"),
    "CT": ("كرتونة", "كرتونه", "كرتون", "carton"), "HUR": ("ساعة", "ساعه", "hour"), "DAY": ("يوم", "day"), "MON": ("شهر", "month"), "ANN": ("سنة", "سنه", "year"),
}
_BY_NAME = {name: code for code, names in _USUAL.items() for name in names}


@dataclass(frozen=True)
class LineCode:
    """What a receipt says of a product: None where the shop still has to say."""
    code_type: str | None
    code: str | None
    unit: str | None


def read(given: str | None) -> tuple[str, str] | None:
    """(type, code) of what was typed, by its form; None when it is no code of the authority's."""
    v = to_ascii_digits(str(given or "")).strip()
    if own := re.fullmatch(r"(?i:EG)-([0-9]{9})-(\S(?:.*\S)?)", v):
        code = f"EG-{own[1]}-{own[2]}"
        return ("EGS", code) if len(code) <= 100 else None
    v = re.sub(r"[\s-]", "", v)
    if re.fullmatch(r"1000[0-9]{4}", v):
        return "GS1", v
    if re.fullmatch(r"[0-9]{12,13}", v):
        v = v.zfill(13)
        check = -sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(v[:12])) % 10
        # 02, 04 and 2 are for a shop's own labels, 05 and 98-99 for coupons: no product's anywhere else.
        if check == int(v[12]) and not re.match(r"2|0[245]|9[89]", v):
            return "GS1", v
    return None


def _checked(given: str, lang: str) -> tuple[str, str]:
    found = read(given)
    if found is None:
        raise EtaError("item_code", lang)
    return found


def unit_name(unit: str | None) -> str:
    return " ".join(str(unit or "").split())


def usual_unit(unit: str | None) -> str | None:
    return _BY_NAME.get(unit_name(unit).lower())


# ── one code for each product ────────────────────────────────────────────────────────────────

# A product's own code (o), its category's (g) and what a receipt uses (`uses`, NULL: nothing yet). A product is
# filed under a category, with a subcategory of it or without.
_FROM = """
      FROM products p
      LEFT JOIN subcategories sc ON sc.id = p.subcategory_id AND sc.tenant_id = p.tenant_id
      LEFT JOIN eta_item_codes o ON o.product_id = p.id AND o.tenant_id = p.tenant_id
      LEFT JOIN eta_item_codes g ON g.category_id = COALESCE(p.category_id, sc.category_id) AND g.tenant_id = p.tenant_id
     WHERE p.tenant_id = :t"""
_USES = "CASE WHEN o.approved THEN o.code ELSE g.code END"


async def _units(db: AsyncSession, tenant_id: uuid.UUID) -> dict[str, str]:
    return {r.unit: r.code for r in (await db.execute(text("SELECT unit, code FROM eta_units WHERE tenant_id = :t"), {"t": tenant_id})).all()}


async def for_products(db: AsyncSession, tenant_id: uuid.UUID, ids: list[uuid.UUID]) -> dict[uuid.UUID, LineCode]:
    units = await _units(db, tenant_id)
    rows = (await db.execute(text(f"SELECT p.id, p.unit, {_USES} AS code, CASE WHEN o.approved THEN o.code_type ELSE g.code_type END AS code_type"
                                  f"{_FROM} AND p.id = ANY(:ids)"), {"t": tenant_id, "ids": ids})).all()
    return {r.id: LineCode(r.code_type, r.code, units.get(unit_name(r.unit)) or usual_unit(r.unit)) for r in rows}


async def _barcodes(db: AsyncSession, tenant_id: uuid.UUID) -> dict[uuid.UUID, str]:
    """The factory barcode of each active product with no code of its own."""
    rows = (await db.execute(text("""
        SELECT p.id, p.barcode, ARRAY(SELECT b.barcode FROM product_barcodes b WHERE b.product_id = p.id AND b.tenant_id = p.tenant_id
                                       ORDER BY b.is_primary DESC, b.created_at) AS others
          FROM products p
         WHERE p.tenant_id = :t AND p.is_active
           AND NOT EXISTS (SELECT 1 FROM eta_item_codes o WHERE o.product_id = p.id AND o.tenant_id = p.tenant_id)
    """), {"t": tenant_id})).all()
    out = {}
    for r in rows:
        found = next((c for b in (r.barcode, *r.others) if (c := read(b)) and len(c[1]) == 13), None)
        if found:
            out[r.id] = found[1]
    return out


async def _in_use(db: AsyncSession, tenant_id: uuid.UUID) -> list[dict]:
    """The units active products are sold in, the most used first."""
    said = await _units(db, tenant_id)
    count: dict[str, int] = {}
    for r in (await db.execute(text("SELECT unit, count(*) AS n FROM products WHERE tenant_id = :t AND is_active GROUP BY unit"), {"t": tenant_id})).all():
        count[unit_name(r.unit)] = count.get(unit_name(r.unit), 0) + r.n
    return [{"unit": u, "products": n, "code": said.get(u) or usual_unit(u)} for u, n in sorted(count.items(), key=lambda x: (-x[1], x[0]))]


# Delivery is a line of its own on a receipt, with a code of its own: the row that is of no product or category.
_OF_DELIVERY = "category_id IS NULL AND product_id IS NULL"


async def delivery(db: AsyncSession, tenant_id: uuid.UUID) -> dict:
    """`needed` once a sale had a delivery fee."""
    code = await db.scalar(text(f"SELECT code FROM eta_item_codes WHERE tenant_id = :t AND {_OF_DELIVERY}"), {"t": tenant_id})
    return {"code": code, "needed": bool(await db.scalar(text("SELECT EXISTS (SELECT 1 FROM sales WHERE tenant_id = :t AND delivery_fee > 0)"), {"t": tenant_id}))}


async def missing(db: AsyncSession, tenant_id: uuid.UUID) -> dict:
    """For the checklist: active products, those with no code to use, units not matched, and delivery without a code."""
    r = (await db.execute(text(f"SELECT count(*) AS n, count(*) FILTER (WHERE {_USES} IS NULL) AS without{_FROM} AND p.is_active"), {"t": tenant_id})).one()
    sent = await delivery(db, tenant_id)
    return {"products": r.n, "without": r.without, "units": sum(u["code"] is None for u in await _in_use(db, tenant_id)),
            "delivery": sent["needed"] and not sent["code"]}


async def overview(db: AsyncSession, tenant_id: uuid.UUID) -> dict:
    n = (await db.execute(text(f"""
        SELECT count(*) AS "all", count(*) FILTER (WHERE o.approved) AS own, count(*) FILTER (WHERE NOT o.approved) AS waiting,
               count(*) FILTER (WHERE o.approved IS NOT TRUE AND g.code IS NOT NULL) AS category, count(*) FILTER (WHERE {_USES} IS NULL) AS without
        {_FROM} AND p.is_active"""), {"t": tenant_id})).one()
    categories = (await db.execute(text("""
        SELECT c.id, c.name, c.name_en, e.code, count(p.id) AS products,
               count(p.id) FILTER (WHERE e.code IS NULL AND o.approved IS NOT TRUE) AS without
          FROM categories c
          LEFT JOIN (products p LEFT JOIN subcategories sc ON sc.id = p.subcategory_id AND sc.tenant_id = p.tenant_id)
            ON COALESCE(p.category_id, sc.category_id) = c.id AND p.tenant_id = c.tenant_id AND p.is_active
          LEFT JOIN eta_item_codes e ON e.category_id = c.id AND e.tenant_id = c.tenant_id
          LEFT JOIN eta_item_codes o ON o.product_id = p.id AND o.tenant_id = c.tenant_id
         WHERE c.tenant_id = :t GROUP BY c.id, c.name, c.name_en, e.code ORDER BY count(p.id) DESC, c.name
    """), {"t": tenant_id})).all()
    return {"products": {**n._mapping, "barcodes": len(await _barcodes(db, tenant_id))},
            "categories": [{"id": str(c.id), "name": c.name, "name_en": c.name_en, "code": c.code, "products": c.products, "without": c.without} for c in categories],
            "delivery": await delivery(db, tenant_id), "units": await _in_use(db, tenant_id), "unit_choices": [{"code": c, "ar": ar, "en": en} for c, (ar, en) in UNITS.items()]}


async def products(db: AsyncSession, tenant_id: uuid.UUID, show: str, q: str, page: int, size: int = PAGE, lacking_first: bool = False) -> dict:
    where = {"without": f" AND {_USES} IS NULL", "waiting": " AND NOT o.approved", "own": " AND o.approved", "all": ""}[show]
    given: dict = {"t": tenant_id}
    if q.strip():
        where += " AND (p.name ILIKE :q OR p.name_en ILIKE :q OR p.barcode ILIKE :q OR p.code ILIKE :q OR o.code ILIKE :q)"
        given["q"] = "%" + re.sub(r"([\\%_])", r"\\\1", q.strip()) + "%"
    first = f"({_USES} IS NULL) DESC, " if lacking_first else ""
    total = await db.scalar(text(f"SELECT count(*){_FROM} AND p.is_active{where}"), given)
    rows = (await db.execute(text(f"SELECT p.id, p.name, p.name_en, p.barcode, o.code, o.approved, {_USES} AS uses"
                                  f"{_FROM} AND p.is_active{where} ORDER BY {first}p.name, p.id LIMIT :n OFFSET :skip"),
                             {**given, "n": size, "skip": (page - 1) * size})).all()
    return {"total": total, "page": page, "size": size,
            "items": [{"id": str(r.id), "name": r.name, "name_en": r.name_en, "barcode": r.barcode, "code": r.code,
                       "approved": r.approved, "uses": r.uses} for r in rows]}


# ── what the shop says ───────────────────────────────────────────────────────────────────────

async def write(db: AsyncSession, tenant_id: uuid.UUID, owner: str, owner_id: uuid.UUID, code_type: str, code: str, approved: bool) -> None:
    """`owner`: "product" or "category", one of this workspace's (the callers check)."""
    await db.execute(text(f"""
        INSERT INTO eta_item_codes (tenant_id, {owner}_id, code_type, code, approved) VALUES (:t, :o, :k, :c, :a)
        ON CONFLICT ({owner}_id) DO UPDATE SET code_type = EXCLUDED.code_type, code = EXCLUDED.code, approved = EXCLUDED.approved, updated_at = now()
    """), {"t": tenant_id, "o": owner_id, "k": code_type, "c": code, "a": approved or code_type == "GS1"})


async def save(db: AsyncSession, tenant_id: uuid.UUID, owner: str, owner_id: uuid.UUID, given: str | None, approved: bool, lang: str) -> None:
    """An empty code clears it."""
    table = {"product": "products", "category": "categories"}[owner]
    if not await db.scalar(text(f"SELECT 1 FROM {table} WHERE id = :o AND tenant_id = :t"), {"o": owner_id, "t": tenant_id}):
        raise EtaError(owner, lang, status=404)
    if not (given or "").strip():
        await db.execute(text(f"DELETE FROM eta_item_codes WHERE {owner}_id = :o AND tenant_id = :t"), {"o": owner_id, "t": tenant_id})
        return
    await write(db, tenant_id, owner, owner_id, *_checked(given, lang), approved or owner == "category")


async def save_delivery(db: AsyncSession, tenant_id: uuid.UUID, given: str | None, lang: str) -> None:
    found = _checked(given, lang) if (given or "").strip() else None
    await db.execute(text(f"DELETE FROM eta_item_codes WHERE tenant_id = :t AND {_OF_DELIVERY}"), {"t": tenant_id})
    if found:
        await db.execute(text("INSERT INTO eta_item_codes (tenant_id, code_type, code, approved) VALUES (:t, :k, :c, true)"),
                         {"t": tenant_id, "k": found[0], "c": found[1]})


async def use_barcodes(db: AsyncSession, tenant_id: uuid.UUID) -> None:
    for product_id, code in (await _barcodes(db, tenant_id)).items():
        await write(db, tenant_id, "product", product_id, "GS1", code, True)


async def save_unit(db: AsyncSession, tenant_id: uuid.UUID, unit: str, code: str, lang: str) -> None:
    unit = unit_name(unit)
    if not unit or len(unit) > 32 or code not in UNITS:
        raise EtaError("unit", lang)
    await db.execute(text("INSERT INTO eta_units (tenant_id, unit, code) VALUES (:t, :u, :c)"
                          " ON CONFLICT (tenant_id, unit) DO UPDATE SET code = EXCLUDED.code"), {"t": tenant_id, "u": unit, "c": code})
