"""Importing products from Excel or CSV (ADR-019), on the shared engine (app/platform/imports).

A row is one product: its names, barcode, unit, prices, category and subcategory by name, VAT code,
website address, description, the workspace's own product fields, and an opening stock quantity
for each warehouse the user works in. An existing active product is found by its barcode (main or
extra) or by its name, as the person chooses, and is updated (only the cells that are filled) or
left alone. Opening stock goes through the same path as «رصيد افتتاحي» by hand
(stock.record_movement, permission inventory:opening, an open month): it moves the balances,
the average cost and, once the ledger has its opening entry, the books. A product that already
is counted in a warehouse gets no opening stock there (importing the same file twice never
doubles the stock).
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.models.product import (
    AttributeDef,
    Brand,
    Category,
    Product,
    ProductAttribute,
    ProductBarcode,
    Subcategory,
)
from app.activities.general.modules.inventory.models.stock import MovementType
from app.activities.general.modules.inventory.models.warehouse import Warehouse
from app.activities.general.modules.inventory.schemas.product import LEAD_DAYS_MAX, PRICE_MAX, QTY_MAX
from app.activities.general.modules.inventory.schemas.stock import StockMovementCreate
from app.activities.general.modules.inventory.services import stock as stock_service
from app.activities.general.modules.inventory.services.products import (
    FILED_IN,
    ensure_slug_free,
    previous_addresses,
    typed_slug,
)
from app.activities.general.modules.inventory.services.service_items import FOLLOWS
from app.platform.audit.service import changed, log as audit_log, with_names
from app.platform.imports import progress
from app.platform.imports.engine import Row, summary_of
from app.platform.imports.spec import Column, Msg, Option
from app.platform.imports.values import clean_text, normalize_name, to_ascii_digits
from app.platform.permissions.access import can
from app.platform.tenancy.context import bound_tenant_id

OPENING_NOTE = "رصيد افتتاحي — استيراد من ملف"
DEFAULT_UNIT = "قطعة"

TAX_CHOICES = {
    **dict.fromkeys(("standard", "خاضع", "خاضع للضريبه", "قياسي", "عادي", "14", "vat"), "standard"),
    **dict.fromkeys(("zero", "zero rated", "صفر", "صفري", "نسبه صفر", "0"), "zero"),
    **dict.fromkeys(("exempt", "exempted", "معفي", "معفاه", "معفي من الضريبه"), "exempt"),
}
OPENING_ALIASES = ("الرصيد الافتتاحي", "رصيد افتتاحي", "الرصيد", "الكمية", "الكميه", "كمية", "opening stock",
                   "opening", "opening qty", "qty", "quantity", "stock")


def _norm_choices(mapping: dict[str, str]) -> dict[str, str]:
    from app.platform.imports.values import normalize_header

    return {normalize_header(k): v for k, v in mapping.items()}


def base_columns() -> list[Column]:
    return [
        Column("name", "الاسم", "Name", required=True, max_length=256, example="شاي العروسة 250 جم",
               aliases=("اسم الصنف", "الصنف", "اسم المنتج", "المنتج", "الاسم بالعربي", "product", "product name",
                        "item", "item name", "name ar", "arabic name"),
               help="اسم الصنف زي ما هيظهر في الفاتورة والكاشير.", help_en="The product's name as it shows on invoices and at the till."),
        Column("name_en", "الاسم بالإنجليزي", "English name", max_length=256, example="El Arousa Tea 250 g",
               aliases=("اسم انجليزي", "name en", "english"),
               help="اختياري: اسم الصنف للموقع والفواتير بالإنجليزي.", help_en="Optional: the name for the English site and invoices."),
        Column("barcode", "الباركود", "Barcode", max_length=64, example="6221000012345",
               aliases=("باركود", "sku", "ean", "upc", "gtin", "barcode number"),
               help="اختياري. لو الصنف موجود بنفس الباركود بيتحدّث بدل ما يتكرر. من غير باركود بنعرفه باسمه ووحدته.",
               help_en="Optional. A product that already has this barcode is updated instead of duplicated. Without one it is found by its name and unit."),
        Column("unit", "الوحدة", "Unit", max_length=32, example=DEFAULT_UNIT,
               aliases=("وحده", "وحدة القياس", "uom", "unit of measure"),
               help=f"مثل قطعة، كيلو، علبة. فاضي: «{DEFAULT_UNIT}».", help_en=f"e.g. piece, kg, box. Empty: «{DEFAULT_UNIT}»."),
        Column("retail_price", "سعر التجزئة", "Retail price", kind="money", maximum=PRICE_MAX, example=45,
               aliases=("سعر البيع", "السعر", "سعر", "price", "sale price", "selling price", "retail"),
               help="سعر البيع للعميل. رقم، والعلامة العشرية نقطة.", help_en="The selling price. A number."),
        Column("wholesale_price", "سعر الجملة", "Wholesale price", kind="money", maximum=PRICE_MAX, example=40,
               aliases=("الجملة", "سعر جملة", "wholesale"),
               help="اختياري.", help_en="Optional."),
        Column("cost_price", "التكلفة", "Cost", kind="money", maximum=PRICE_MAX, example=35,
               aliases=("سعر التكلفة", "سعر الشراء", "cost", "cost price", "purchase price"),
               help="تكلفة الوحدة. الرصيد الافتتاحي بيتسجل بيها في المخزون والحسابات.",
               help_en="The unit cost. Opening stock is valued at it in stock and in the books."),
        Column("category", "التصنيف", "Category", max_length=128, example="مشروبات",
               aliases=("تصنيف", "القسم", "الفئة", "الفئه", "المجموعة", "category name", "group"),
               help="اسم تصنيف موجود. تصنيف مش موجود بيتعمل بس لو علّمت «أنشئ التصنيفات الناقصة».",
               help_en="The name of an existing category. A missing one is created only if you tick «Create missing categories»."),
        Column("subcategory", "التصنيف الفرعي", "Subcategory", max_length=128, example="شاي",
               aliases=("تصنيف فرعي", "قسم فرعي", "الفئة الفرعية", "sub category", "subcategory name"),
               help="اختياري: تحت التصنيف اللي في نفس السطر.", help_en="Optional: under the category on the same row."),
        Column("tax_code", "ضريبة القيمة المضافة", "VAT", kind="choice", example="خاضع",
               aliases=("الضريبة", "ضريبة", "vat code", "tax", "tax code"),
               choices=_norm_choices(TAX_CHOICES), choices_help="خاضع، صفر، معفى",
               help="خاضع (النسبة العادية)، صفر، أو معفى. فاضي: خاضع.", help_en="standard, zero or exempt. Empty: standard."),
        Column("slug", "عنوان الصفحة في الموقع", "Website address", max_length=120, example="el-arousa-tea-250g",
               aliases=("عنوان الصفحة", "الرابط", "slug", "url", "web address"),
               help="اختياري: آخر جزء في رابط صفحة الصنف. فاضي: من الاسم.", help_en="Optional: the last part of the product page's link. Empty: from the name."),
        Column("description", "الوصف", "Description", max_length=5000,
               aliases=("وصف", "details", "notes"),
               help="اختياري.", help_en="Optional."),
        # For selling online (ADR-020 P2-D1).
        Column("brand", "الماركة", "Brand", max_length=128, example="Lenovo",
               aliases=("ماركه", "البراند", "براند", "العلامة التجارية", "brand name", "make"),
               help="اختياري. ماركة مش موجودة بتتعمل، وبتتشال تاني لو رجعت في الاستيراد.",
               help_en="Optional. A brand that does not exist is made, and removed again if you undo the import."),
        Column("compare_at_price", "السعر قبل الخصم", "Previous price", kind="money", maximum=PRICE_MAX, example=None,
               aliases=("السعر القديم", "سعر قبل الخصم", "compare at price", "compare at", "was price", "old price"),
               help="اختياري: سعرك انت قبل الخصم. بيظهر في الموقع مشطوب لو أعلى من سعر البيع.",
               help_en="Optional: your own price before the discount. The site shows it struck through when it is above the price."),
        Column("lead_days", "مدة التجهيز لو مش متوفر", "Preparation time when out of stock", max_length=24,
               example="2 لـ 4", aliases=("مدة التجهيز", "مدة التوريد", "lead time", "lead days", "preparation time", "backorder days"),
               help="اختياري: كام يوم الصنف بياخد عشان يجهز لو اتباع وهو مش في المخزن، زي «3» أو «2 لـ 4». "
                    "الموقع بيضيفها على أيام التوصيل. فاضي: الموقع ما بيوعدش بميعاد ليه.",
               help_en="Optional: how many days the product takes to get ready when it is sold without stock, like "
                       "«3» or «2 to 4». The site adds it to the delivery days. Empty: the site promises no day for it."),
    ]


_DAYS = re.compile(r"^(?:من\s*)?(\d{1,2})(?:\s*(?:-|\u2013|\u2014|لـ|ل|إلى|الى|to)\s*(\d{1,2}))?"
                   r"(?:\s*(?:يوم|أيام|ايام|days?))?$", re.IGNORECASE)
LEAD_DAYS_BAD = Msg("«مدة التجهيز لو مش متوفر» لازم تكون عدد أيام زي «3» أو «2 لـ 4» (لحد 90 يوم)",
                         "«Preparation time when out of stock» must be days, like «3» or «2 to 4» (up to 90 days)")


def parse_lead_days(value: str) -> tuple[int, int]:
    """«3» → (3, 3), «2 لـ 4» / "2-4" / "2 to 4 days" → (2, 4); ValueError otherwise."""
    m = _DAYS.match(to_ascii_digits(str(value)).strip())
    if m is None:
        raise ValueError(value)
    lo = int(m.group(1))
    hi = int(m.group(2)) if m.group(2) is not None else lo
    if hi < lo or hi > LEAD_DAYS_MAX:
        raise ValueError(value)
    return lo, hi


LINES_NAMED = 5  # of the lines a name is repeated on


def _same(value) -> str:
    """How two products' names, or units, are compared where no barcode says they are one: spaces and letter case are
    evened out and nothing else (`normalize_name` also takes «أ» for «ا»)."""
    return (clean_text(value) or "").lower()


@dataclass
class _Ctx:
    user: object
    options: dict
    warehouses: dict[str, Warehouse]  # column key → warehouse
    fields: dict[str, dict]  # column key → custom field
    by_barcode: dict[str, tuple[uuid.UUID, str, str | None]]  # barcode → (id, name, main barcode)
    by_name: dict[str, list[uuid.UUID]]
    products: dict[uuid.UUID, dict]
    categories: dict[str, uuid.UUID]
    subcategories: dict[tuple[uuid.UUID, str], uuid.UUID]
    sub_by_name: dict[str, list[tuple[uuid.UUID, uuid.UUID]]]
    counted: set[tuple[uuid.UUID, uuid.UUID]]        # (product, warehouse) whose balance is known
    recorded: dict[tuple[uuid.UUID, uuid.UUID], Decimal]  # what came in where it isn't
    can_opening: bool
    no_barcode: dict[str, list[tuple[uuid.UUID, str]]]  # name → (id, unit) of the products without a barcode
    named: dict[str, list[tuple[int, str]]]  # name → (line, unit) of the file's rows without one
    as_new: dict[int, int]  # line → how many products had its name when the person said it is a new one
    seen_barcodes: dict[str, int] = field(default_factory=dict)
    seen_names: dict[str, int] = field(default_factory=dict)
    seen_slugs: dict[str, int] = field(default_factory=dict)
    new_categories: dict[str, str] = field(default_factory=dict)  # normalized → as written
    new_subcategories: dict[tuple[str, str], str] = field(default_factory=dict)  # (category norm, sub norm) → name
    hooks: list = field(default_factory=list)
    movements: int = 0
    file_name: str = ""
    tracked_on: list[str] = field(default_factory=list)
    created_categories: list[str] = field(default_factory=list)  # what undo removes again
    created_subcategories: list[str] = field(default_factory=list)  # products the opening stock turned tracking on for
    brands: dict[str, uuid.UUID] = field(default_factory=dict)  # normalized name → id
    new_brands: dict[str, str] = field(default_factory=dict)  # normalized → as written
    created_brands: list[str] = field(default_factory=list)  # what undo removes again
    specs: dict[str, uuid.UUID] = field(default_factory=dict)  # column key → spec id


class ProductImporter:
    entity = "products"
    label = "الأصناف"
    label_en = "Products"
    fills = ("products", "stock_balances", "warehouse_product_status", "stock_movements")
    notes = (
        ("عمود «الرصيد الافتتاحي» واحد لكل مخزن: الكمية اللي في المخزن ده يوم البداية. محتاج صلاحية «الرصيد الافتتاحي للمخزون».",
         "One «Opening stock» column per warehouse: the quantity in that warehouse on the first day. Needs the «Opening stock» permission."),
        ("صنف اتجرد في مخزن قبل كده مش بياخد رصيد افتتاحي فيه تاني (عشان الرصيد ما يتضاعفش لو رفعت الملف مرتين).",
         "A product already counted in a warehouse gets no opening stock there (uploading the same file twice never doubles the stock)."),
    )

    def __init__(self) -> None:
        self._warehouses: dict[str, Warehouse] = {}
        self._fields: dict[str, dict] = {}
        self.as_new: dict[int, int] = {}

    def options(self) -> list[Option]:
        return [
            Option("match_by", "نتعرف على الصنف الموجود بـ", "Find existing products by", "barcode",
                   [{"value": "barcode", "label": "الباركود، أو الاسم لو مفيش", "label_en": "Barcode, else name"},
                    {"value": "name", "label": "الاسم", "label_en": "Name"}]),
            Option("existing", "لو الصنف موجود", "When the product exists", "update",
                   [{"value": "update", "label": "حدّث بياناته", "label_en": "Update it"},
                    {"value": "skip", "label": "سيبه زي ما هو", "label_en": "Leave it as it is"}]),
            Option("create_categories", "أنشئ التصنيفات الناقصة", "Create missing categories", False,
                   help="من غيرها، تصنيف مش موجود بيبقى خطأ في السطر.", help_en="Without it, a category that does not exist is an error on its row."),
        ]

    async def columns(self, db: AsyncSession, user) -> list[Column]:
        from app.dependencies import verify_warehouse_access
        from app.framework.fields import fields_for
        from app.framework.hooks import workspace_activity

        cols = base_columns()
        warehouses = (await db.execute(select(Warehouse).where(Warehouse.is_active)
                                       .order_by(Warehouse.created_at, Warehouse.code))).scalars().all()
        mine = []
        for w in warehouses:
            try:
                await verify_warehouse_access(db, user, w.id)
            except HTTPException:
                continue
            mine.append(w)
        # The oldest branch (the one a workspace starts with) also answers to a bare «الرصيد الافتتاحي».
        self._warehouses = {}
        for i, w in enumerate(mine):
            key = f"opening:{w.id}"
            self._warehouses[key] = w
            cols.append(Column(key, f"الرصيد الافتتاحي — {w.name}", f"Opening stock — {w.name}", kind="qty",
                               maximum=QTY_MAX, example=24 if i == 0 else None,
                               aliases=OPENING_ALIASES if i == 0 else (),
                               help=f"الكمية الموجودة في «{w.name}» يوم البداية. فاضي أو صفر: مفيش.",
                               help_en=f"The quantity in «{w.name}» on the first day. Empty or zero: none."))
        # One column per spec the shop describes its products by (ADR-020 P2-D1).
        self._specs = {}
        for spec in (await db.execute(select(AttributeDef).order_by(AttributeDef.position, AttributeDef.created_at))).scalars():
            key = f"attr:{spec.key}"
            self._specs[key] = spec.id
            label = spec.name + (f" ({spec.unit})" if spec.unit else "")
            cols.append(Column(key, label, spec.name_en or spec.name, max_length=120,
                               aliases=(spec.key, spec.name),
                               help="مواصفة للموقع. فاضي: بتفضل زي ما هي.", help_en="A spec for the site. Empty: left as it is."))
        self._fields = {}
        for f in await fields_for(db, "product", await workspace_activity(db)):
            if f.get("readonly"):
                continue
            key = f"field:{f['key']}"
            self._fields[key] = f
            label = f.get("label") or f["key"]
            cols.append(Column(key, label, f.get("label_en") or label, kind="field", definition=f,
                               aliases=(f["key"],),
                               help="حقل من حقول المنشأة" + (" (مطلوب للأصناف الجديدة)" if f.get("required") else ""),
                               help_en="A field of this workspace" + (" (required for new products)" if f.get("required") else "")))
        return cols

    async def prepare(self, db: AsyncSession, user, options: dict, rows: list[Row]) -> _Ctx:
        products = (await db.execute(text(
            "SELECT id, name, name_en, barcode, unit, slug, cost_price, avg_cost, stock_status, offering_id, retail_price, per_unit "
            "FROM products WHERE tenant_id = :tid AND is_active"), {"tid": bound_tenant_id()})).mappings().all()
        by_barcode: dict[str, tuple] = {}
        by_name: dict[str, list] = {}
        info: dict[uuid.UUID, dict] = {}
        for p in products:
            info[p["id"]] = dict(p)
            if p["barcode"]:
                by_barcode.setdefault(p["barcode"], (p["id"], p["name"], p["barcode"]))
            by_name.setdefault(normalize_name(p["name"]), []).append(p["id"])
        extra = (await db.execute(select(ProductBarcode.barcode, ProductBarcode.product_id)
                                  .join(Product, Product.id == ProductBarcode.product_id).where(Product.is_active))).all()
        for code, pid in extra:
            if code not in by_barcode and pid in info:
                by_barcode[code] = (pid, info[pid]["name"], info[pid]["barcode"])
        coded = {pid for _, pid in extra}
        no_barcode: dict[str, list] = {}
        for p in products:
            if not p["barcode"] and p["id"] not in coded:
                no_barcode.setdefault(_same(p["name"]), []).append((p["id"], _same(p["unit"])))
        named: dict[str, list] = {}
        for r in rows:
            if r.values.get("name") and not r.values.get("barcode"):
                named.setdefault(_same(r.values["name"]), []).append((r.line, _same(r.values.get("unit"))))
        cats = (await db.execute(select(Category.id, Category.name))).all()
        subs = (await db.execute(select(Subcategory.id, Subcategory.category_id, Subcategory.name))).all()
        sub_by_name: dict[str, list] = {}
        for sid, cid, name in subs:
            sub_by_name.setdefault(normalize_name(name), []).append((sid, cid))
        counted = {(r[0], r[1]) for r in (await db.execute(text(
            "SELECT product_id, warehouse_id FROM warehouse_product_status WHERE tenant_id = :tid AND status = 'tracked'"),
            {"tid": bound_tenant_id()})).all()}
        recorded = {(r[0], r[1]): Decimal(r[2]) for r in (await db.execute(text(
            "SELECT product_id, warehouse_id, qty FROM stock_balances WHERE tenant_id = :tid AND qty > 0"),
            {"tid": bound_tenant_id()})).all() if (r[0], r[1]) not in counted}
        brands = {normalize_name(n): i for i, n in (await db.execute(select(Brand.id, Brand.name))).all()}
        return _Ctx(user=user, options=options, file_name=getattr(self, "file_name", ""), warehouses=self._warehouses, fields=self._fields,
                    brands=brands, specs=getattr(self, "_specs", {}),
                    by_barcode=by_barcode, by_name=by_name, products=info,
                    categories={normalize_name(n): i for i, n in cats},
                    subcategories={(cid, normalize_name(n)): sid for sid, cid, n in subs},
                    sub_by_name=sub_by_name, counted=counted, recorded=recorded, can_opening=can(user, "inventory:opening"),
                    no_barcode=no_barcode, named=named, as_new=self.as_new)

    async def check(self, db: AsyncSession, ctx: _Ctx, row: Row) -> None:
        v = row.values
        name = v.get("name")
        barcode = v.get("barcode")
        if name is None:
            return
        # Which existing product the row is.
        if ctx.options["match_by"] == "barcode":
            if barcode and barcode in ctx.by_barcode:
                row.target = ctx.by_barcode[barcode][0]
            elif not barcode and not self._find_by_name(ctx, row):
                return
        else:
            ids = ctx.by_name.get(normalize_name(name), [])
            if len(ids) > 1:
                row.errors.append(Msg(f"فيه أكتر من صنف نشط بالاسم «{name}» — اختار «نتعرف على الصنف بالباركود»",
                                      f"More than one active product is named «{name}»: find products by barcode instead"))
                return
            if ids:
                row.target = ids[0]
        # The same product twice in the file.
        if barcode:
            if barcode in ctx.seen_barcodes:
                row.errors.append(Msg(f"الباركود «{barcode}» متكرر في الملف (السطر {ctx.seen_barcodes[barcode]})",
                                      f"The barcode «{barcode}» is repeated in the file (line {ctx.seen_barcodes[barcode]})"))
            else:
                ctx.seen_barcodes[barcode] = row.line
        if ctx.options["match_by"] == "name":
            key = normalize_name(name)
            if key in ctx.seen_names:
                row.errors.append(Msg(f"الاسم «{name}» متكرر في الملف (السطر {ctx.seen_names[key]})",
                                      f"The name «{name}» is repeated in the file (line {ctx.seen_names[key]})"))
            else:
                ctx.seen_names[key] = row.line
        if row.target is not None:
            row.action = "update" if ctx.options["existing"] == "update" else "skip"
            if row.action == "skip":
                return
        # A barcode belongs to one active product.
        if barcode and barcode in ctx.by_barcode and ctx.by_barcode[barcode][0] != row.target:
            row.errors.append(Msg(f"الباركود «{barcode}» مستخدم للصنف «{ctx.by_barcode[barcode][1]}»",
                                  f"The barcode «{barcode}» is used by the product «{ctx.by_barcode[barcode][1]}»"))
        if "slug" in v:
            await self._check_slug(db, ctx, row)
        self._check_filing(ctx, row)
        brand = row.values.get("brand")
        if brand:
            key = normalize_name(brand)
            if key not in ctx.brands:
                ctx.new_brands.setdefault(key, brand)
            row.data["brand"] = key
        if v.get("lead_days"):
            try:
                row.data["lead_days"] = parse_lead_days(v["lead_days"])
            except ValueError:
                row.errors.append(LEAD_DAYS_BAD)
        self._check_fields(ctx, row)
        self._check_opening(ctx, row)
        kept = ctx.products.get(row.target, {})
        if kept.get("offering_id") and any(k in v and v[k] != kept[k] for k in FOLLOWS if k in kept):
            row.warnings.append(Msg(f"«{kept['name']}» خدمة، فاسمها وسعرها مش هيتغيّروا من الملف. غيّرهم من صفحة «الخدمات»",
                                    f"«{kept['name']}» is a service, so the file doesn't change its name or price: change them in Services"))

    def _find_by_name(self, ctx: _Ctx, row: Row) -> bool:
        """A row without a barcode is the product without one that has its name, and its unit if the file gives it.
        False: it can't be told which product the row is, and the person hasn't said that it is a new one."""
        name, unit = _same(row.values["name"]), _same(row.values.get("unit"))
        found = [pid for pid, u in ctx.no_barcode.get(name, []) if not unit or u == unit]
        lines = [line for line, u in ctx.named[name] if not unit or not u or u == unit]
        if not found and len(lines) == 1:
            return True
        unclear, as_new = len(found) > 1 or len(lines) > 1, ctx.as_new.get(row.line) == len(found)
        shown = row.values["name"]
        row.data["same_name"] = {"line": row.line, "name": shown, "seen": len(found), "unclear": unclear, "as_new": as_new}
        if as_new:
            return True
        if not unclear:
            row.target = found[0]
            return True
        if len(lines) > 1:
            some = [str(n) for n in lines[:LINES_NAMED]] + ["…"] * (len(lines) > LINES_NAMED)
            row.errors.append(Msg(f"الاسم «{shown}» متكرر في الملف من غير باركود (السطور {'، '.join(some)})",
                                  f"The name «{shown}» is repeated in the file without a barcode (lines {', '.join(some)})"))
        else:
            row.errors.append(Msg(f"فيه أكتر من صنف من غير باركود اسمه «{shown}»، فمش واضح السطر ده أنهي واحد",
                                  f"More than one product without a barcode is named «{shown}», so it isn't clear which one this row is"))
        return False

    def same_names(self, rows: list[Row]) -> list[dict]:
        """What the preview asks about: the rows whose product was found, or couldn't be told, by its name."""
        return [r.data["same_name"] for r in rows if "same_name" in r.data]

    async def _check_slug(self, db: AsyncSession, ctx: _Ctx, row: Row) -> None:
        try:
            slug = typed_slug(row.values["slug"])
        except HTTPException as exc:
            row.errors.append(Msg(f"«عنوان الصفحة»: {exc.detail}", f"«Website address»: {exc.detail}"))
            return
        if slug in ctx.seen_slugs:
            row.errors.append(Msg(f"عنوان الصفحة «{slug}» متكرر في الملف (السطر {ctx.seen_slugs[slug]})",
                                  f"The website address «{slug}» is repeated in the file (line {ctx.seen_slugs[slug]})"))
            return
        ctx.seen_slugs[slug] = row.line
        current = ctx.products.get(row.target, {}).get("slug") if row.target else None
        if slug != current:
            try:
                await ensure_slug_free(db, slug, row.target)
            except HTTPException as exc:
                row.errors.append(Msg(str(exc.detail), str(exc.detail)))
                return
        row.data["slug"] = slug

    def _check_filing(self, ctx: _Ctx, row: Row) -> None:
        cat_name, sub_name = row.values.get("category"), row.values.get("subcategory")
        create = bool(ctx.options["create_categories"])
        cat_key = normalize_name(cat_name) if cat_name else None
        cat_id = ctx.categories.get(cat_key) if cat_key else None
        if cat_name and cat_id is None:
            if not create:
                row.errors.append(Msg(f"التصنيف «{cat_name}» مش موجود — صحّح الاسم أو علّم «أنشئ التصنيفات الناقصة»",
                                      f"The category «{cat_name}» does not exist: fix the name or tick «Create missing categories»"))
                return
            ctx.new_categories.setdefault(cat_key, cat_name)
            row.data["new_category"] = cat_key
        if cat_id:
            row.data["category_id"] = cat_id
        if not sub_name:
            return
        sub_key = normalize_name(sub_name)
        if cat_name:
            sub_id = ctx.subcategories.get((cat_id, sub_key)) if cat_id else None
            if sub_id:
                row.data["subcategory_id"] = sub_id
            elif create:
                ctx.new_subcategories.setdefault((cat_key, sub_key), sub_name)
                row.data["new_subcategory"] = (cat_key, sub_key)
            else:
                row.errors.append(Msg(f"التصنيف الفرعي «{sub_name}» مش موجود تحت «{cat_name}» — صحّح الاسم أو علّم «أنشئ التصنيفات الناقصة»",
                                      f"The subcategory «{sub_name}» does not exist under «{cat_name}»: fix the name or tick «Create missing categories»"))
            return
        found = ctx.sub_by_name.get(sub_key, [])
        if len(found) == 1:
            row.data["subcategory_id"], row.data["category_id"] = found[0]
        elif len(found) > 1:
            row.errors.append(Msg(f"التصنيف الفرعي «{sub_name}» موجود تحت أكتر من تصنيف — اكتب التصنيف في نفس السطر",
                                  f"The subcategory «{sub_name}» exists under several categories: write the category on the same row"))
        else:
            row.errors.append(Msg(f"التصنيف الفرعي «{sub_name}» مش موجود — اكتب التصنيف الرئيسي في نفس السطر",
                                  f"The subcategory «{sub_name}» does not exist: write its category on the same row"))

    def _check_fields(self, ctx: _Ctx, row: Row) -> None:
        from app.framework.fields import _coerce

        extra = {}
        for key, f in ctx.fields.items():
            if key in row.values:
                try:
                    extra[f["key"]] = _coerce(f, row.values[key])
                except HTTPException as exc:
                    row.errors.append(Msg(str(exc.detail), str(exc.detail)))
            elif row.action == "create" and f.get("required") and not f.get("hidden"):
                label = f.get("label") or f["key"]
                row.errors.append(Msg(f"«{label}» مطلوب للصنف الجديد", f"«{f.get('label_en') or label}» is required for a new product"))
        row.data["extra"] = extra

    def _check_opening(self, ctx: _Ctx, row: Row) -> None:
        opening = []
        for key, w in ctx.warehouses.items():
            qty = row.values.get(key)
            if not qty:
                continue
            if row.target is not None and ctx.products[row.target]["per_unit"]:
                row.warnings.append(Msg("الصنف بيتباع بوحدة أصغر كمان، فالرصيد الافتتاحي ليه اتجاهل — سجّله بالجرد",
                                        "The product is also sold in a smaller unit, so its opening stock is ignored: record it with a count"))
                break
            if row.target is not None and ((row.target, w.id) in ctx.counted or qty <= ctx.recorded.get((row.target, w.id), 0)):
                row.warnings.append(Msg(f"الصنف ليه رصيد مسجل في «{w.name}» قبل كده، فالرصيد الافتتاحي ليه اتجاهل — صحّحه بالجرد",
                                        f"The product already has recorded stock in «{w.name}», so its opening stock there is ignored: correct it with a count"))
                continue
            opening.append((w.id, qty))
        if opening and row.action == "create" and "cost_price" not in row.values:
            row.warnings.append(Msg("مفيش تكلفة للصنف، فالرصيد الافتتاحي هيتسجل بتكلفة صفر",
                                    "The product has no cost, so its opening stock is valued at zero"))
        row.data["opening"] = opening
        if opening and (row.action == "create" or ctx.products.get(row.target, {}).get("stock_status") == "untracked"):
            row.data["turns_tracking_on"] = True

    async def problems(self, db: AsyncSession, ctx: _Ctx, rows: list[Row]) -> list[Msg]:
        if not any(r.data.get("opening") for r in rows if not r.errors):
            return []
        if not ctx.can_opening:
            return [Msg("الملف فيه رصيد افتتاحي، وتسجيله محتاج صلاحية «الرصيد الافتتاحي للمخزون» — امسح أعمدة الرصيد أو اطلبها من المدير",
                        "The file has opening stock, which needs the «Opening stock» permission: remove the stock columns or ask your manager")]
        from app.dependencies import require_open_period

        try:
            await require_open_period(db, ctx.user)
        except HTTPException as exc:
            return [Msg(f"الرصيد الافتتاحي مش هيتسجل: {exc.detail}", f"Opening stock can't be recorded: {exc.detail}")]
        return []

    async def before_apply(self, db: AsyncSession, ctx: _Ctx, rows: list[Row]) -> None:
        """The categories and subcategories the rows need, made once, before any row (a row that is
        refused later must not take a category another row relies on with it)."""
        wanted_cats = {r.data["new_category"] for r in rows if r.data.get("new_category")}
        wanted_cats |= {r.data["new_subcategory"][0] for r in rows if r.data.get("new_subcategory")}
        for key in sorted(k for k in wanted_cats if k not in ctx.categories):
            cat = Category(name=ctx.new_categories[key])
            db.add(cat)
            await db.flush()
            ctx.categories[key] = cat.id
            ctx.created_categories.append(str(cat.id))
        for cat_key, sub_key in sorted({r.data["new_subcategory"] for r in rows if r.data.get("new_subcategory")}):
            cat_id = ctx.categories[cat_key]
            if (cat_id, sub_key) in ctx.subcategories:
                continue
            sub = Subcategory(category_id=cat_id, name=ctx.new_subcategories[(cat_key, sub_key)])
            db.add(sub)
            await db.flush()
            ctx.subcategories[(cat_id, sub_key)] = sub.id
            ctx.created_subcategories.append(str(sub.id))
        ctx.options["categories_created"] = len(wanted_cats)
        for key in sorted({r.data["brand"] for r in rows if r.data.get("brand") and not r.errors}):
            if key in ctx.brands:
                continue
            brand = Brand(name=ctx.new_brands[key])
            db.add(brand)
            await db.flush()
            ctx.brands[key] = brand.id
            ctx.created_brands.append(str(brand.id))

    def _filing(self, ctx: _Ctx, row: Row) -> tuple[uuid.UUID | None, uuid.UUID | None]:
        cat_id = row.data.get("category_id")
        if row.data.get("new_category"):
            cat_id = ctx.categories[row.data["new_category"]]
        sub_id = row.data.get("subcategory_id")
        if row.data.get("new_subcategory"):
            cat_key, sub_key = row.data["new_subcategory"]
            cat_id = ctx.categories[cat_key]
            sub_id = ctx.subcategories[(cat_id, sub_key)]
        return cat_id, sub_id

    async def apply(self, db: AsyncSession, ctx: _Ctx, row: Row) -> None:
        v = row.values
        cat_id, sub_id = self._filing(ctx, row)
        user = ctx.user
        if row.action == "create":
            from app.activities.general.modules.inventory.services.products import _clean_extra

            p = Product(name=v["name"], name_en=v.get("name_en"), barcode=v.get("barcode"),
                        unit=v.get("unit") or DEFAULT_UNIT, retail_price=v.get("retail_price") or Decimal("0"),
                        wholesale_price=v.get("wholesale_price") or Decimal("0"), cost_price=v.get("cost_price") or Decimal("0"),
                        category_id=cat_id, subcategory_id=sub_id, tax_code=v.get("tax_code") or "standard",
                        slug=row.data.get("slug"), description=v.get("description"),
                        brand_id=ctx.brands.get(row.data.get("brand")) if row.data.get("brand") else None,
                        compare_at_price=v.get("compare_at_price") or None,
                        lead_days_min=(row.data.get("lead_days") or (None, None))[0],
                        lead_days_max=(row.data.get("lead_days") or (None, None))[1],
                        extra=await _clean_extra(db, row.data.get("extra") or {}))
            db.add(p)
            await db.flush()
            row.target = p.id
            effects: dict = {"created": str(p.id)}
        else:
            p = (await db.execute(select(Product).where(Product.id == row.target))).scalar_one()
            changes: dict = {}
            for key in ("name", "name_en", "barcode", "unit", "retail_price", "wholesale_price", "cost_price",
                        "tax_code", "description"):
                if key in v and v[key] != getattr(p, key):
                    changes[key] = v[key]
            if "slug" in row.data and row.data["slug"] != p.slug:
                changes["slug"] = row.data["slug"]
            if cat_id is not None and cat_id != p.category_id:
                changes["category_id"] = cat_id
                if sub_id is None and p.subcategory_id is not None:
                    changes["subcategory_id"] = None  # the old refinement belongs to the old category
            if sub_id is not None and sub_id != p.subcategory_id:
                changes["subcategory_id"] = sub_id
            if row.data.get("brand") and ctx.brands.get(row.data["brand"]) != p.brand_id:
                changes["brand_id"] = ctx.brands[row.data["brand"]]
            if v.get("compare_at_price") and v["compare_at_price"] != p.compare_at_price:
                changes["compare_at_price"] = v["compare_at_price"]
            if row.data.get("lead_days"):
                lo, hi = row.data["lead_days"]
                if (lo, hi) != (p.lead_days_min, p.lead_days_max):
                    changes["lead_days_min"], changes["lead_days_max"] = lo, hi
            if row.data.get("extra"):
                from app.framework.fields import clean_extra
                from app.framework.hooks import workspace_activity

                changes["extra"] = await clean_extra(db, "product", row.data["extra"], await workspace_activity(db),
                                                     partial=True, current=p.extra)
            if p.offering_id is not None:  # its name and price are its service's (services/service_items.py)
                changes = {k: v for k, v in changes.items() if k not in FOLLOWS}
            previous = previous_addresses(p.slug, p.name, getattr(p, "previous_slugs", None),
                                          changes.get("slug", p.slug), changes.get("name", p.name))
            if previous is not None:
                changes["previous_slugs"] = previous
            effects = {"product": str(p.id), "changes": {k: [_j(getattr(p, k)), _j(val)] for k, val in changes.items()}}
            if not p.avg_cost and p.cost_price:
                effects["valued_at_typed"] = True  # until the file's opening stock gives it an average
            logged = changed({k: getattr(p, k) for k in changes}, {k: v for k, v in changes.items() if k != "previous_slugs"})
            named = p.name
            for key, value in changes.items():
                if key != "cost_price":
                    setattr(p, key, value)
            if changes:
                await db.flush()
                if "cost_price" in changes:
                    await stock_service.type_costs(db, {p.id: changes["cost_price"]}, user.id)
                    await db.refresh(p, ["cost_price", "avg_cost"])
                await audit_log(db, "product", "update", user.id, user.full_name, p.id,
                                {"product": named, **await with_names(db, logged, FILED_IN)}, "تعديل المنتج (استيراد من ملف)")
                from app.platform.community.events import publish

                ctx.hooks += await publish(db, "product.updated", {"id": str(p.id), "code": p.code, "name": p.name,
                                                                   "retail_price": str(p.retail_price), "is_active": p.is_active})
            else:
                row.data["unchanged"] = True
        # Specs: each filled cell is the product's value of that spec (its old value kept for undo).
        spec_changes = {}
        for key, spec_id in ctx.specs.items():
            value = (v.get(key) or "").strip() if isinstance(v.get(key), str) else v.get(key)
            if not value:
                continue
            value = str(value)[:120]
            current = await db.get(ProductAttribute, (p.id, spec_id))
            old = current.value if current is not None else None
            if old == value:
                continue
            if current is None:
                db.add(ProductAttribute(product_id=p.id, attribute_id=spec_id, value=value))
            else:
                current.value = value
            spec_changes[str(spec_id)] = [old, value]
        if spec_changes:
            await db.flush()
            effects["specs"] = spec_changes
            row.data.pop("unchanged", None)
        note = f"{OPENING_NOTE} «{ctx.file_name}»"[:1000] if ctx.file_name else OPENING_NOTE
        effects["tracking_was_off"] = p.stock_status == "untracked"
        effects["movements"] = []
        for warehouse_id, qty in row.data.get("opening") or []:
            cost = v.get("cost_price") or None  # a 0 in a file is a cost nobody wrote
            qty -= ctx.recorded.get((p.id, warehouse_id), 0)  # bought since, where it wasn't counted
            data = StockMovementCreate(product_id=p.id, warehouse_id=warehouse_id, movement_type=MovementType.opening_stock,
                                       qty=qty, unit_cost=cost, note=note)
            mv = await stock_service.record_movement(db, data, user.id)
            effects["movements"].append({"id": str(mv.id), "warehouse": str(warehouse_id), "qty": str(qty)})
            await audit_log(db, "stock", "adjustment", user.id, user.full_name, mv.id,
                            {"product_id": str(p.id), "product": p.name, "warehouse_id": str(warehouse_id), "qty": str(qty),
                             "type": "opening_stock"}, note, branch_id=warehouse_id)
            ctx.movements += 1
        if row.data.get("opening") and row.data.get("turns_tracking_on"):
            ctx.tracked_on.append(p.name)  # apply_movement turned «يتتبع المخزون» on with the stock
        row.data["effects"] = effects

    def preview_columns(self) -> list[dict]:
        return [{"key": "name", "label": "الاسم", "label_en": "Name"},
                {"key": "retail_price", "label": "السعر", "label_en": "Price"},
                {"key": "category", "label": "التصنيف", "label_en": "Category"},
                {"key": "stock", "label": "الرصيد الافتتاحي", "label_en": "Opening stock"}]

    def preview_values(self, ctx: _Ctx, row: Row) -> dict:
        v = row.values
        filing = " / ".join(x for x in (v.get("category"), v.get("subcategory")) if x)
        stock = sum((qty for _, qty in row.data.get("opening") or []), Decimal("0"))
        return {"name": v.get("name"), "retail_price": v.get("retail_price"), "category": filing or None,
                "stock": f"{stock.normalize():f}" if stock else None}  # 100, not 1E+2

    def notes_for(self, ctx: _Ctx, rows: list[Row], done: bool) -> list[Msg]:
        """Opening stock turns «يتتبع المخزون» on for a product that did not track its stock (every
        new product): said before the import and after it, with the products' names."""
        if done:
            names = ctx.tracked_on
        else:
            names = [r.values.get("name") for r in rows if not r.errors and r.data.get("turns_tracking_on")]
        if not names:
            return []
        shown = "، ".join(names[:8]) + (f" و{len(names) - 8} غيرهم" if len(names) > 8 else "")
        shown_en = ", ".join(names[:8]) + (f" and {len(names) - 8} more" if len(names) > 8 else "")
        if done:
            return [Msg(f"اتفعّل تتبع المخزون للمنتجات دي عشان ليها رصيد افتتاحي ({len(names)}): {shown}",
                        f"Stock tracking was turned on for these products because they have opening stock ({len(names)}): {shown_en}")]
        return [Msg(f"هيتفعّل تتبع المخزون في {len(names)} منتج عشان ليهم رصيد افتتاحي: {shown}",
                    f"Stock tracking will be turned on for {len(names)} products because they have opening stock: {shown_en}")]

    # ── Undo («تراجع عن الاستيراد») ──────────────────────────────────────────────────────────

    def undo_record(self, ctx: _Ctx, rows: list[Row]) -> dict:
        """What undoing this import needs: each product made or changed (with the fields' old and
        new values), its opening stock movements, and the categories made for it."""
        return {"products": [r.data["effects"] for r in rows if r.data.get("effects")],
                "categories": ctx.created_categories, "subcategories": ctx.created_subcategories,
                "brands": ctx.created_brands}

    async def undo_blockers(self, db: AsyncSession, user, record: dict, since) -> list[Msg]:
        """Anything that happened to the import's products after it: a stock movement other than its
        own opening stock, an invoice, a purchase order, a receipt, a return or a website order."""
        items = record.get("products") or []
        pids = [uuid.UUID(e.get("created") or e["product"]) for e in items]
        mids = [uuid.UUID(m["id"]) for e in items for m in e.get("movements") or []]
        if not pids:
            return []
        out: list[Msg] = []
        moved = (await db.execute(text(
            "SELECT DISTINCT p.name FROM stock_movements m JOIN products p ON p.id = m.product_id "
            "WHERE m.tenant_id = :tid AND m.product_id = ANY(:pids) AND m.id <> ALL(:mids) AND m.created_at >= :since ORDER BY p.name LIMIT 6"),
            {"tid": bound_tenant_id(), "pids": pids, "mids": mids, "since": since})).scalars().all()
        if moved:
            out.append(Msg(f"أصناف من الاستيراد ليها حركات بعده (بيع أو شراء أو تسوية أو تحويل): {_names(moved)}",
                           f"Products from the import have movements since (a sale, purchase, adjustment or transfer): {_names(moved, ', ')}"))
        used = (await db.execute(text("""
            SELECT DISTINCT p.name FROM products p WHERE p.id = ANY(:pids) AND (
                EXISTS (SELECT 1 FROM sale_items x JOIN sales d ON d.id = x.sale_id
                        WHERE x.product_id = p.id AND d.created_at >= :since)
                OR EXISTS (SELECT 1 FROM purchase_order_items x JOIN purchase_orders d ON d.id = x.po_id
                           WHERE x.product_id = p.id AND d.created_at >= :since)
                OR EXISTS (SELECT 1 FROM purchase_receipt_items x JOIN purchase_receipts d ON d.id = x.receipt_id
                           WHERE x.product_id = p.id AND d.created_at >= :since)
                OR EXISTS (SELECT 1 FROM purchase_return_items x JOIN purchase_returns d ON d.id = x.return_id
                           WHERE x.product_id = p.id AND d.created_at >= :since)
                OR EXISTS (SELECT 1 FROM storefront_order_items x JOIN storefront_orders d ON d.id = x.order_id
                           WHERE x.product_id = p.id AND d.created_at >= :since))
            ORDER BY p.name LIMIT 6"""), {"pids": pids, "since": since})).scalars().all()
        if used:
            out.append(Msg(f"أصناف من الاستيراد اتسجلت في فواتير أو أوامر شراء أو طلبات: {_names(used)}",
                           f"Products from the import are on invoices, purchase orders or orders: {_names(used, ', ')}"))
        if mids and not can(user, "inventory:opening"):
            out.append(Msg("الاستيراد فيه رصيد افتتاحي، وإلغاؤه محتاج صلاحية «الرصيد الافتتاحي للمخزون»",
                           "The import recorded opening stock; undoing it needs the «Opening stock» permission"))
        return out

    async def undo(self, db: AsyncSession, user, record: dict) -> dict:
        from app.framework.events import notify

        items = record.get("products") or []
        kept: list[Msg] = []
        # 1. Opening stock: the ledger reverses what it posted, then the movements go, with the
        #    balances they made, and the average cost is rebuilt from what is left.
        recorded = [m for e in items for m in e.get("movements") or []]
        existing = (await db.execute(text(
            "SELECT id, product_id, warehouse_id, qty, unit_cost, cost_found_at FROM stock_movements WHERE id = ANY(:ids)"),
            {"ids": [uuid.UUID(m["id"]) for m in recorded]})).all() if recorded else []
        progress.expect(len(existing) + len({r.product_id for r in existing}) + len(items))
        if existing:
            posted = [("stock_movement", "adjust"), ("sold_cost", "confirm")]
            await notify("import.undoing", db, entries=[(source, r.id, event) for r in existing for source, event in posted],
                         costed_later=[r for r in existing if r.cost_found_at], file_name=self.file_name, user_id=user.id)
        for r in existing:
            await db.execute(text("DELETE FROM stock_movements WHERE id = :id"), {"id": r.id})
            await db.execute(text("UPDATE stock_balances SET qty = qty - :q WHERE product_id = :p AND warehouse_id = :w"),
                             {"q": r.qty, "p": r.product_id, "w": r.warehouse_id})
            await audit_log(db, "stock", "undo_opening", user.id, user.full_name, r.id,
                            {"product_id": str(r.product_id), "warehouse_id": str(r.warehouse_id), "qty": str(r.qty)},
                            "إلغاء رصيد افتتاحي (تراجع عن استيراد)", branch_id=r.warehouse_id)
            progress.step()
        touched = sorted({r.product_id for r in existing}, key=str)
        if touched:
            await db.execute(text("""
                DELETE FROM warehouse_product_status s WHERE s.tenant_id = :tid
                  AND (s.product_id, s.warehouse_id) IN (SELECT * FROM unnest(CAST(:ps AS uuid[]), CAST(:ws AS uuid[])))
            """), {"tid": bound_tenant_id(), "ps": [r.product_id for r in existing], "ws": [r.warehouse_id for r in existing]})
            await db.execute(text("""
                DELETE FROM stock_balances b WHERE b.tenant_id = :tid AND b.product_id = ANY(:ids) AND b.qty = 0
                  AND NOT EXISTS (SELECT 1 FROM stock_movements m WHERE m.product_id = b.product_id AND m.warehouse_id = b.warehouse_id)
            """), {"tid": bound_tenant_id(), "ids": touched})
            typed = {uuid.UUID(e["product"]) for e in items if e.get("valued_at_typed")} & set(touched)
            for pid in touched:
                progress.step()
                if pid not in typed:
                    await stock_service.recompute_avg_cost(db, pid)
            if typed:
                await stock_service.value_at_typed(db, typed, user.id)
            off = [uuid.UUID(e.get("created") or e["product"]) for e in items if e.get("tracking_was_off")]
            if off:
                await db.execute(text("""
                    UPDATE products SET stock_status = 'untracked' WHERE id = ANY(:ids)
                      AND NOT EXISTS (SELECT 1 FROM warehouse_product_status s WHERE s.product_id = products.id AND s.status = 'tracked')
                """), {"ids": off})
        # 2. Products the import changed: each field back to what it was, unless it was changed again.
        restored = 0
        for e in items:
            if not e.get("product"):
                continue
            progress.step()
            p = (await db.execute(select(Product).where(Product.id == uuid.UUID(e["product"])))).scalar_one_or_none()
            if p is None:
                continue
            back = {}
            for key, (old, new) in (e.get("changes") or {}).items():
                if _j(getattr(p, key)) == new and not (p.offering_id is not None and key in FOLLOWS):
                    back[key] = _from_json(key, old)
                else:
                    kept.append(Msg(f"«{p.name}»: {key} اتعدّل بعد الاستيراد، فسيبناه زي ما هو",
                                    f"«{p.name}»: {key} was changed after the import, so it was left as it is"))
            logged = changed({k: getattr(p, k) for k in back}, {k: v for k, v in back.items() if k != "previous_slugs"})
            named = p.name
            for key, value in back.items():
                if key != "cost_price":
                    setattr(p, key, value)
            if "cost_price" in back:
                await stock_service.type_costs(db, {p.id: back["cost_price"]}, user.id)
                await db.refresh(p, ["cost_price", "avg_cost"])
            for spec_id, (old, new) in (e.get("specs") or {}).items():
                current = await db.get(ProductAttribute, (p.id, uuid.UUID(spec_id)))
                if (current.value if current is not None else None) != new:
                    continue
                if old is None:
                    await db.delete(current)
                else:
                    current.value = old
                back.setdefault("specs", True)
            if back:
                restored += 1
                await db.flush()
                await audit_log(db, "product", "update", user.id, user.full_name, p.id,
                                {"product": named, **await with_names(db, logged, FILED_IN)},
                                "رجوع بيانات الصنف لما كانت عليه (تراجع عن استيراد)")
        # 3. Products the import made: deleted; one used elsewhere since (a collection, the site) is stopped.
        removed = stopped = 0
        for e in items:
            if not e.get("created"):
                continue
            progress.step()
            pid = uuid.UUID(e["created"])
            name = await db.scalar(select(Product.name).where(Product.id == pid))
            if name is None:
                continue
            try:
                async with db.begin_nested():
                    scope = {"tid": bound_tenant_id(), "p": pid}
                    await db.execute(text("DELETE FROM stock_balances WHERE tenant_id = :tid AND product_id = :p"), scope)
                    await db.execute(text("DELETE FROM warehouse_product_status WHERE tenant_id = :tid AND product_id = :p"),
                                     scope)
                    await db.execute(text("DELETE FROM products WHERE id = :p"), {"p": pid})
                removed += 1
            except (IntegrityError, DBAPIError):
                await db.execute(text("UPDATE products SET is_active = false WHERE id = :p"), {"p": pid})
                stopped += 1
                kept.append(Msg(f"«{name}» مستخدم في حتة تانية (مجموعة أو الموقع)، فاتوقف بدل ما يتمسح",
                                f"«{name}» is used elsewhere (a collection or the site), so it was stopped instead of deleted"))
        # 4. Categories the import made, if nothing is filed under them any more.
        for sid in record.get("subcategories") or []:
            async with db.begin_nested():
                await db.execute(text("DELETE FROM subcategories s WHERE s.id = :id AND NOT EXISTS "
                                      "(SELECT 1 FROM products p WHERE p.subcategory_id = s.id)"), {"id": uuid.UUID(sid)})
        for cid in record.get("categories") or []:
            async with db.begin_nested():
                await db.execute(text("DELETE FROM categories c WHERE c.id = :id "
                                      "AND NOT EXISTS (SELECT 1 FROM products p WHERE p.category_id = c.id) "
                                      "AND NOT EXISTS (SELECT 1 FROM subcategories s WHERE s.category_id = c.id)"),
                                 {"id": uuid.UUID(cid)})
        # 5. Brands the import made, if no product carries them any more.
        for bid in record.get("brands") or []:
            async with db.begin_nested():
                await db.execute(text("DELETE FROM brands b WHERE b.id = :id "
                                      "AND NOT EXISTS (SELECT 1 FROM products p WHERE p.brand_id = b.id)"),
                                 {"id": uuid.UUID(bid)})
        return {"removed": removed, "stopped": stopped, "restored": restored, "movements_reversed": len(existing), "kept": kept}

    async def finish(self, db: AsyncSession, ctx: _Ctx, rows: list[Row], file_name: str) -> None:
        user = ctx.user
        await audit_log(db, "import", "products", user.id, user.full_name, None,
                        {**summary_of(rows), "file": file_name[:200], "opening_movements": ctx.movements,
                         "categories_created": ctx.options.get("categories_created", 0),
                         "match_by": ctx.options["match_by"], "existing": ctx.options["existing"],
                         "same_name_added": sum(bool(r.data.get("same_name", {}).get("as_new")) for r in rows if not r.errors)},
                        "استيراد أصناف من ملف")

    def after_commit(self, ctx: _Ctx) -> None:
        from app.platform.community.events import deliver_soon

        deliver_soon(ctx.hooks)


def _j(value):
    """A field's value as the import's record keeps it (JSON)."""
    if value is None or isinstance(value, (bool, int, str, list, dict)):
        return value
    return str(value)


_UUID_FIELDS = ("category_id", "subcategory_id", "brand_id")
_MONEY_FIELDS = ("retail_price", "wholesale_price", "cost_price", "compare_at_price")


def _from_json(key: str, value):
    if value is None:
        return None
    if key in _UUID_FIELDS:
        return uuid.UUID(value)
    if key in _MONEY_FIELDS:
        return Decimal(value)
    return value


def _names(names, sep: str = "، ") -> str:
    shown = list(names)[:5]
    return sep.join(f"«{n}»" for n in shown) + ("…" if len(names) > 5 else "")
