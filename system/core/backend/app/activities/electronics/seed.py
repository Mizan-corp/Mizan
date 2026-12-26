"""electronics: demo data for a new workspace (ERP-GAPS §3.1, «محل صيانة وإلكترونيات»).

CATALOG (category -> (item name, retail price in EGP)) becomes products through
modules/general/inventory/seed.py; seed() then gives each product the fields the inventory
variant declares: whether it is new, used or refurbished, and its warranty in months.
"""
CATALOG: list[tuple[str, list]] = [
    ('لابتوبات', [('لابتوب HP 15 كور i5 رام 8 جيجا SSD 512', 24500), ('لابتوب Lenovo IdeaPad 3 رايزن 5', 22900),
                  ('لابتوب Dell Latitude 5490 مستعمل', 11500)]),
    ('موبايلات', [('موبايل Samsung Galaxy A15 128 جيجا', 8200), ('موبايل Xiaomi Redmi 13C 256 جيجا', 6900),
                  ('موبايل iPhone 11 64 جيجا مجدد', 15500)]),
    ('مكونات وقطع غيار', [('رامة DDR4 8 جيجا 3200', 1150), ('هارد SSD 512 جيجا NVMe', 2100), ('بطارية لابتوب HP أصلي', 1450),
                          ('شاشة موبايل Samsung A15 أصلي', 1650)]),
    ('إكسسوارات', [('شاحن لابتوب Type-C 65 وات', 650), ('ماوس لاسلكي Logitech M190', 420), ('شنطة لابتوب 15.6 بوصة', 380),
                   ('سماعة بلوتوث JBL Tune 520', 1950)]),
]

# The condition and warranty each demo product carries (the inventory variant's fields).
USED = ("مستعمل",)
REFURBISHED = ("مجدد",)


async def seed(db, ctx) -> None:
    """Units, condition and warranty for the demo products."""
    for product in ctx.products:
        product.unit = "عدد"
        condition = ("used" if any(w in product.name for w in USED)
                     else "refurbished" if any(w in product.name for w in REFURBISHED) else "new")
        product.extra = {**(product.extra or {}), "condition": condition,
                         "warranty_months": 3 if condition != "new" else 12}
    await db.flush()
