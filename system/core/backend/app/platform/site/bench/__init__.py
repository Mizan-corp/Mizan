"""Bench workspaces (docs/blocks/PLAN.md, "Bench workspaces"): example workspaces for tests,
browser checks and the benchmark, made by `python manage.py site seed-bench <name>`.

Each bench is a file here (`electronics.json` is `bench-electronics`): its workspace, branch,
business profile, brands, specs, categories with their products, and services. Every row is checked with the schema
the ERP's own screens use before anything is written. Seeding a bench:
- creates its workspace the way the admin panel does (an owner account, then
  `tenancy.service.create_workspace` without demo data), on a plan that does not lapse, and marks
  it as a bench;
- or, when it exists, brings it back to the file: names, prices, specs and services are written
  again, nothing is deleted, and a product's opening stock is only entered while the branch has
  none of it;
- refuses a workspace of that name it did not make, and production.

Stock comes in as opening stock through `apply_movement`, so balances, costs and the ledger agree.
The workspace's site and photos come with the slices that use them.
"""
from __future__ import annotations

import json
import os
import secrets
import sys
import uuid
from decimal import Decimal
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

HERE = Path(__file__).resolve().parent
BENCHES = {"bench-electronics": "electronics.json"}
MARKER = "site.bench"
PASSWORD_ENV = "MIZAN_BENCH_PASSWORD"
CURRENCY = "EGP"
OPENING_NOTE = "الرصيد الافتتاحي للمتجر التجريبي"


class BenchError(Exception):
    """A bench that can't be seeded: unknown, invalid, in production, or a workspace it did not make."""


def load(name: str) -> dict:
    """The bench's file, checked (`check`)."""
    if name not in BENCHES:
        raise BenchError(f"Unknown bench «{name}». Benches: {', '.join(sorted(BENCHES))}")
    bench = json.loads((HERE / BENCHES[name]).read_text(encoding="utf-8"))
    problems = check(bench)
    if problems:
        raise BenchError(f"{BENCHES[name]}: " + "; ".join(problems))
    return bench


def spec_value(value) -> tuple[str, str | None]:
    """A spec's value in the file: one text for both languages, or [Arabic, English]."""
    return (value, None) if isinstance(value, str) else (value[0], value[1])


def _unique(label: str, values: list[str]) -> list[str]:
    seen, twice = set(), []
    for v in values:
        if v.lower() in seen:
            twice.append(v)
        seen.add(v.lower())
    return [f"{label} «{v}» is listed twice" for v in twice]


def check(bench: dict) -> list[str]:
    """What is wrong with a bench file, through the ERP's schemas: brands, specs, categories,
    products (with their specs and stock) and services."""
    from app.activities.general.modules.helpdesk.schemas import OfferingCreate
    from app.activities.general.modules.inventory.schemas.product import (
        AttributeDefIn, BrandIn, CategoryCreate, ProductCreate, SpecValueIn,
    )
    from app.activities.general.modules.inventory.services.catalog import MAX_SPECS, _KEY
    from app.activities.general.modules.inventory.services.products import clean_slug

    problems: list[str] = []

    def valid(schema, label: str, **fields) -> None:
        try:
            schema(**fields)
        except ValidationError as e:
            problems.append(f"{label}: {e.errors()[0]['loc']} {e.errors()[0]['msg']}")

    brands = bench["brands"]
    for b in brands:
        valid(BrandIn, f"brand {b}", name=b)
    specs = {s["key"]: s for s in bench["specs"]}
    for s in bench["specs"]:
        valid(AttributeDefIn, f"spec {s['key']}", **s)
        if not _KEY.fullmatch(s["key"]):
            problems.append(f"spec key «{s['key']}» isn't lowercase letters, digits and dashes")
    products = [p for c in bench["categories"] for p in c["products"]]
    for c in bench["categories"]:
        valid(CategoryCreate, f"category {c['code']}", name=c["name"], name_en=c["name_en"], code=c["code"])
    for p in products:
        valid(ProductCreate, f"product {p['slug']}", name=p["name"], name_en=p["name_en"], code=p["code"],
              slug=p["slug"], retail_price=p["price"], cost_price=p["cost"], compare_at_price=p.get("compare_at"),
              description=p["description"], description_en=p["description_en"])
        if clean_slug(p["slug"]) != p["slug"]:
            problems.append(f"product slug «{p['slug']}» isn't a clean address")
        if p["brand"] not in brands:
            problems.append(f"product {p['slug']}: unknown brand «{p['brand']}»")
        if p.get("compare_at") is not None and p["compare_at"] <= p["price"]:
            problems.append(f"product {p['slug']}: the previous price isn't above the price")
        if not (isinstance(p["stock"], int) and p["stock"] >= 0):
            problems.append(f"product {p['slug']}: stock is a whole number from 0")
        if len(p["specs"]) > MAX_SPECS:
            problems.append(f"product {p['slug']}: more than {MAX_SPECS} specs")
        for key, value in p["specs"].items():
            if key not in specs:
                problems.append(f"product {p['slug']}: unknown spec «{key}»")
            ar, en = spec_value(value)
            valid(SpecValueIn, f"product {p['slug']} spec {key}", attribute_id=uuid.uuid4(), value=ar, value_en=en)
    for s in bench["services"]:
        valid(OfferingCreate, f"service {s['name']}", name=s["name"], name_en=s["name_en"],
              description=s["description"], description_en=s["description_en"],
              starting_amount=s.get("from", 0), currency=CURRENCY, price_kind=s["price_kind"], icon=s["icon"])
    from app.platform.settings import business_profile
    for field, value in bench["profile"].items():
        if business_profile.clean(field, value, "eg") is None:
            problems.append(f"profile {field}: «{value}» can't be saved")
    problems += _unique("brand", brands)
    problems += _unique("spec key", [s["key"] for s in bench["specs"]])
    problems += _unique("spec name", [s["name"] for s in bench["specs"]])
    problems += _unique("category code", [c["code"] for c in bench["categories"]])
    problems += _unique("category name", [c["name"] for c in bench["categories"]])
    problems += _unique("product slug", [p["slug"] for p in products])
    problems += _unique("product code", [p["code"] for p in products])
    problems += _unique("service name", [s["name"] for s in bench["services"]])
    return problems


async def seed(db: AsyncSession, name: str, *, password: str | None = None, slug: str | None = None) -> dict:
    """Create or refresh bench `name` as workspace `slug` (the bench's name unless a test gives
    another). `password` sets the admin's password; without it a new workspace gets a generated
    one (returned as `generated`) and an existing one keeps its own."""
    from app.core.config import settings
    from app.framework.loader import registry

    if settings.is_production:
        raise BenchError("Bench workspaces are for development and CI, not production.")
    bench = load(name)
    slug = slug or name
    tenant, admin, created, generated = await _workspace(db, bench, name, slug, password)
    await _catalogue(db, bench, admin)
    await db.commit()
    for module, values in bench["settings"].items():
        await registry.save_settings(db, module, values)
    # Its whole business profile shown, for the bench site's footer and WhatsApp links (PLAN E1-07).
    from app.platform.settings import business_profile
    await business_profile.save(db, bench["profile"])
    await business_profile.show(db, {d: True for d, fields in business_profile.DETAILS.items() if bench["profile"].keys() & set(fields)})
    await db.commit()
    products = sum(len(c["products"]) for c in bench["categories"])
    return {"bench": name, "workspace": tenant.slug, "username": admin.username, "created": created,
            "generated": generated, "password_set": bool(password),
            "categories": len(bench["categories"]), "products": products, "specs": len(bench["specs"]),
            "brands": len(bench["brands"]), "services": len(bench["services"])}


async def _workspace(db: AsyncSession, bench: dict, name: str, slug: str, password: str | None):
    from app.platform.auth.models.owner import OwnerAccount
    from app.platform.auth.models.user import User
    from app.platform.auth.security import hash_password
    from app.platform.settings.models import StoreSetting
    from app.platform.tenancy.context import bind_tenant
    from app.platform.tenancy.models import Tenant
    from app.platform.tenancy.service import create_workspace

    ws = bench["workspace"]
    await db.execute(text("SELECT set_config('app.bypass', 'on', true)"))
    tenant = await db.scalar(select(Tenant).where(Tenant.slug == slug))
    if tenant is None:
        generated = None if password else secrets.token_urlsafe(12)
        password = password or generated
        account = await db.scalar(select(OwnerAccount).where(OwnerAccount.login == slug))
        if account is None:
            account = OwnerAccount(id=uuid.uuid4(), login=slug, full_name=ws["admin"], password_hash="")
            db.add(account)
        elif await db.scalar(select(func.count()).select_from(Tenant).where(Tenant.owner_account_id == account.id)):
            raise BenchError(f"The owner account «{slug}» has workspaces of its own; nothing was changed.")
        account.password_hash = hash_password(password)
        await db.flush()
        tenant, admin = await create_workspace(
            db, name=ws["name"], sector=ws["activity"], scale="small", slug=slug, plan=ws["plan"],
            features=ws["modules"], demo_data=False, owner=account, admin_username=slug,
            admin_full_name=ws["admin"], admin_password_hash=account.password_hash)
        db.add(StoreSetting(tenant_id=tenant.id, key=MARKER, value=json.dumps({"bench": name})))
        return tenant, admin, True, generated

    # Read and set the sign-in before binding the workspace: platform rows (the owner account)
    # are written as the login role, as the admin panel does.
    marker = await db.scalar(select(StoreSetting.value).where(StoreSetting.tenant_id == tenant.id, StoreSetting.key == MARKER))
    if marker is None or json.loads(marker).get("bench") != name:
        raise BenchError(f"The workspace «{slug}» exists and isn't bench {name}; nothing was changed.")
    admin = await db.scalar(select(User).where(User.tenant_id == tenant.id, User.username == slug))
    if admin is None:
        raise BenchError(f"The bench workspace «{slug}» has no user «{slug}»; nothing was changed.")
    if password:
        admin.password_hash = hash_password(password)
        account = await db.scalar(select(OwnerAccount).where(OwnerAccount.id == admin.owner_account_id))
        if account is not None:
            account.password_hash = admin.password_hash
        await db.flush()
    await bind_tenant(db, tenant.id)
    return tenant, admin, False, None


async def _catalogue(db: AsyncSession, bench: dict, admin) -> None:
    """Brands, specs, the branch, categories, products with their specs and opening stock, and
    services: found by their stable key (name, spec key, code, slug) and written as the file says."""
    from app.activities.general.modules.helpdesk.models import HelpdeskOffering
    from app.activities.general.modules.inventory.models.product import (
        AttributeDef, Brand, Category, Product, ProductAttribute,
    )
    from app.activities.general.modules.inventory.models.stock import MovementType
    from app.activities.general.modules.inventory.models.stock_balance import StockBalance
    from app.activities.general.modules.inventory.models.warehouse import Warehouse
    from app.activities.general.modules.inventory.models.warehouse_product_status import WarehouseProductStatus
    from app.activities.general.modules.inventory.services.stock import apply_movement

    brands = {}
    for b in bench["brands"]:
        row = await db.scalar(select(Brand).where(func.lower(Brand.name) == b.lower()))
        if row is None:
            row = Brand(name=b)
            db.add(row)
        brands[b] = row
    specs = {}
    for position, s in enumerate(bench["specs"], start=1):
        row = await db.scalar(select(AttributeDef).where(AttributeDef.key == s["key"]))
        if row is None:
            row = AttributeDef(key=s["key"])
            db.add(row)
        row.name, row.name_en, row.unit, row.on_card, row.position = (
            s["name"], s["name_en"], s.get("unit"), s["on_card"], position)
        specs[s["key"]] = row
    branch = bench["branch"]
    warehouse = await db.scalar(select(Warehouse).where(Warehouse.code == branch["code"]))
    if warehouse is None:
        warehouse = Warehouse(code=branch["code"], name=branch["name"], warehouse_type="showroom")
        db.add(warehouse)
    await db.flush()

    for c in bench["categories"]:
        category = await db.scalar(select(Category).where(Category.code == c["code"]))
        if category is None:
            category = Category(code=c["code"], name=c["name"])
            db.add(category)
        category.name, category.name_en = c["name"], c["name_en"]
        await db.flush()
        for p in c["products"]:
            product = await db.scalar(select(Product).where(func.lower(Product.slug) == p["slug"]))
            if product is None:
                product = Product(slug=p["slug"], name=p["name"])
                db.add(product)
            product.category_id, product.subcategory_id = category.id, None
            product.name, product.name_en, product.code = p["name"], p["name_en"], p["code"]
            product.brand_id = brands[p["brand"]].id
            product.retail_price, product.cost_price = Decimal(p["price"]), Decimal(p["cost"])
            product.compare_at_price = Decimal(p["compare_at"]) if p.get("compare_at") is not None else None
            product.description, product.description_en = p["description"], p["description_en"]
            product.is_active = True
            await db.flush()
            await db.execute(delete(ProductAttribute).where(ProductAttribute.product_id == product.id))
            for key, value in p["specs"].items():
                ar, en = spec_value(value)
                db.add(ProductAttribute(product_id=product.id, attribute_id=specs[key].id, value=ar, value_en=en))
            opened = await db.scalar(select(StockBalance.qty).where(
                StockBalance.product_id == product.id, StockBalance.warehouse_id == warehouse.id))
            if opened is not None:
                continue
            if p["stock"]:
                await apply_movement(db, product_id=product.id, warehouse_id=warehouse.id,
                                     movement_type=MovementType.opening_stock, qty=Decimal(p["stock"]),
                                     unit_cost=product.cost_price, created_by=admin.id, note=OPENING_NOTE)
            else:
                # Sold out: tracked at zero, so the shop shows it as unavailable.
                product.stock_status = "tracked"
                db.add(StockBalance(product_id=product.id, warehouse_id=warehouse.id, qty=Decimal(0)))
                db.add(WarehouseProductStatus(warehouse_id=warehouse.id, product_id=product.id, status="tracked"))
            await db.flush()

    for s in bench["services"]:
        row = await db.scalar(select(HelpdeskOffering).where(HelpdeskOffering.name == s["name"]))
        if row is None:
            row = HelpdeskOffering(name=s["name"], starting_amount=Decimal(0), currency=CURRENCY)
            db.add(row)
        row.name_en, row.description, row.description_en = s["name_en"], s["description"], s["description_en"]
        row.starting_amount, row.currency, row.is_active = Decimal(s.get("from", 0)), CURRENCY, True
        row.price_kind, row.icon = s["price_kind"], s["icon"]
    await db.flush()


async def run(name: str) -> int:
    """`manage.py site seed-bench <name>`: seed, then print how to sign in. The password is
    $MIZAN_BENCH_PASSWORD when set; otherwise a new workspace gets one, printed once."""
    from app.db.base import AsyncSessionLocal, engine

    try:
        async with AsyncSessionLocal() as db:
            done = await seed(db, name, password=os.environ.get(PASSWORD_ENV) or None)
    except BenchError as e:
        print(f"seed-bench: {e}", file=sys.stderr)
        return 1
    finally:
        await engine.dispose()
    print(f"{'Created' if done['created'] else 'Refreshed'} bench workspace {done['workspace']}: "
          f"{done['categories']} categories, {done['products']} products, {done['specs']} specs, "
          f"{done['brands']} brands, {done['services']} services.")
    password = (f"password {done['generated']} (shown once)" if done["generated"]
                else f"the password in ${PASSWORD_ENV}" if done["password_set"] else "its password unchanged")
    print(f"Sign in to the ERP: workspace {done['workspace']}, user {done['username']}, {password}.")
    return 0
