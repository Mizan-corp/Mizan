"""Inventory: demo data for a new workspace (rows marked is_demo, removable by the owner).

Called by app/framework/demo.py in a fixed order with one random generator, so the same
workspace size gives the same data."""
from decimal import Decimal

from sqlalchemy import select

from app.activities.general.modules.inventory.models.product import Category, Product, Subcategory
from app.activities.general.modules.inventory.models.stock_balance import StockBalance
from app.activities.general.modules.inventory.models.warehouse import Warehouse
from app.activities.general.modules.inventory.models.warehouse_product_status import WarehouseProductStatus
from app.activities.general.modules.inventory.services.warehouses import MAIN_BRANCH, ensure_main_branch

BRANCH_NAMES = [MAIN_BRANCH, "فرع المعادي", "فرع مدينة نصر", "فرع 6 أكتوبر", "فرع مدينة نصر الجديدة"]
# What a sample's name adds to the item's, in English too, and its price against the item's: an offer is the cheapest.
VARIANTS = [("", "", "1"), (" — جودة أولى", " — first grade", "1.05"), (" (عرض خاص)", " (special offer)", "0.9"),
            (" — سوق محلي", " — local market", "1.15"), (" — استيراد", " — imported", "1.2")]


async def seed_warehouses(db, ctx) -> None:
    """The main branch is the shop's own; only the branches beyond it are samples."""
    await ensure_main_branch(db)
    own = (await db.scalars(select(Warehouse).where(Warehouse.tenant_id == ctx.tenant_id)
                            .order_by(Warehouse.created_at).limit(1))).one()
    extra = [
        Warehouse(id=ctx.new_id(), code=f"WH{i+1}", name=BRANCH_NAMES[i % len(BRANCH_NAMES)],
                  warehouse_type="warehouse", is_demo=True)
        for i in range(1, ctx.n_branches)
    ]
    db.add_all(extra)
    ctx.warehouses = [own, *extra]
    await db.flush()  # FK targets exist before any referencing row


async def seed_catalog(db, ctx) -> None:
    """The activity's catalogue (category -> item names) as products with prices."""
    rng, categories, products = ctx.rng, [], []
    prices: dict[str, Decimal] = {}  # an item's own price, the same for all its variants
    for cat_seq, (cat_name, items) in enumerate(ctx.catalog, start=1):
        cat_en = ctx.names_en.get(cat_name)
        cat = Category(id=ctx.new_id(), name=cat_name, name_en=cat_en, code=f"C{cat_seq:02d}", is_demo=True)
        sub = Subcategory(id=ctx.new_id(), category=cat, name=cat_name, name_en=cat_en, code=f"S{cat_seq:02d}", is_demo=True)
        categories.append(cat)
        for j in range(ctx.n_products // len(ctx.catalog) + 1):
            if len(products) >= ctx.n_products:
                break
            item = items[j % len(items)]
            # An item is a name; (name, retail price) when the activity knows realistic prices; and
            # (name, retail price or None, unit) when it isn't sold by the piece.
            base_name, price, unit = (*((item,) if isinstance(item, str) else item), None, None)[:3]
            variant, variant_en, times = VARIANTS[len(products) % len(VARIANTS)]
            if base_name not in prices:
                prices[base_name] = Decimal(str(price)) if price is not None else rng.randrange(15, 900) * Decimal("1.35")
            base_en = ctx.names_en.get(base_name)
            retail = (prices[base_name] * Decimal(times)).quantize(Decimal("0.25"))
            cost = (retail / Decimal("1.35" if price is None else "1.25")).quantize(Decimal("0.25"))
            products.append(Product(
                id=ctx.new_id(), subcategory_id=sub.id, category_id=cat.id, name=base_name + variant,
                name_en=base_en + variant_en if base_en else None,
                code=f"P{len(products)+1:04d}", barcode=f"62{rng.randrange(10**11, 10**12)}",
                unit=unit or "عدد",
                retail_price=retail, wholesale_price=(retail * Decimal("0.88")).quantize(Decimal("0.25")),
                cost_price=cost, reorder_point=Decimal(rng.randrange(5, 25)),
                stock_status="tracked",  # seed_stock stocks every one, as a receipt would mark it
                is_active=True, is_demo=True,
            ))
    db.add_all(categories)
    db.add_all(products)
    ctx.products = products


async def seed_stock(db, ctx) -> None:
    """Opening stock per branch, counted there, with a few low-stock items for the dashboard."""
    rng, balances, counted = ctx.rng, [], []
    for w in ctx.warehouses:
        for p in ctx.products:
            qty = Decimal(rng.randrange(0, 220))
            if rng.random() < 0.12:
                qty = Decimal(rng.randrange(0, 4))
            balances.append(StockBalance(product_id=p.id, warehouse_id=w.id, qty=qty, is_demo=True))
            counted.append(WarehouseProductStatus(product_id=p.id, warehouse_id=w.id, status="tracked"))
    db.add_all(balances)
    db.add_all(counted)
