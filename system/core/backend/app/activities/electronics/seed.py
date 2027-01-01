"""electronics: demo data for a new workspace (ERP-GAPS §3.1, «محل صيانة وإلكترونيات»).

CATALOG (category -> (item name, retail price in EGP)) becomes products through modules/general/inventory/seed.py.
seed() then says which of them are new, used or refurbished, and adds what a repair shop lives on: a ticket at each
point of a repair, the last one with its invoice, and the services it offers on its site.

No item names a maker or a warranty: a shop opens on these, and neither its stock nor its promises are ours to make up.
"""
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select

CATALOG: list[tuple[str, list]] = [
    ('قطع غيار', [('شاشة موبايل 6.5 بوصة', 1650), ('بطارية موبايل', 450), ('سوكت شحن Type-C', 120), ('كيبورد لابتوب', 750),
                  ('بطارية لابتوب', 1450), ('مروحة تبريد لابتوب', 480), ('شاشة لابتوب 15.6 بوصة', 3200), ('هارد SSD 512 جيجا', 2100),
                  ('رامة لابتوب 8 جيجا', 1150), ('كابل شاشة لابتوب', 280), ('معجون حراري', 90), ('شاشة تابلت 10 بوصة', 1300)]),
    ('إكسسوارات', [('شاحن لابتوب Type-C 65 وات', 650), ('كابل شحن Type-C', 120), ('جراب موبايل شفاف', 100), ('واقي شاشة زجاجي', 90),
                   ('ماوس لاسلكي', 280), ('سماعة بلوتوث', 750), ('شنطة لابتوب 15.6 بوصة', 380), ('باور بانك 10000 مللي أمبير', 600)]),
    ('موبايلات', [('موبايل 6.7 بوصة 128 جيجا', 8200), ('موبايل 6.7 بوصة 256 جيجا', 9600), ('موبايل 6.1 بوصة 64 جيجا مجدد', 9500),
                  ('موبايل 6.5 بوصة 128 جيجا مستعمل', 5200)]),
    ('لابتوبات', [('لابتوب 15.6 بوصة رام 8 جيجا', 24500), ('لابتوب 14 بوصة رام 16 جيجا', 29500), ('لابتوب 14 بوصة مستعمل', 11500)]),
]

# The condition each demo product carries (the inventory variant's field).
USED = ("مستعمل",)
REFURBISHED = ("مجدد",)

# One ticket at each point of a repair: (customer, device, its type, fault, stage, days ago, price, what the price covers,
# how the customer said yes). Their numbers start with 019, as no Egyptian mobile does: a sample rings nobody.
TICKETS: list[tuple] = [
    ("منى عبد الله", "لابتوب 15.6 بوصة أسود", "laptop", "مش بيشحن", "received", 0, None, None, None),
    ("كريم سمير", "موبايل 6.5 بوصة أزرق", "phone", "بيسخن والبطارية بتخلص بسرعة", "diagnosis", 1, None, None, None),
    ("هبة محمود", "تابلت 10 بوصة", "tablet", "الشاشة مكسورة", "quote_sent", 2, 1700, "تغيير الشاشة", None),
    ("أحمد فتحي", "لابتوب 14 بوصة فضي", "laptop", "سخن وصوت المروحة عالي", "repairing", 3, 800, "تغيير المروحة وتنظيف", "phone"),
    ("سلمى عادل", "موبايل 6.1 بوصة أبيض", "phone", "مدخل الشحن واسع", "ready", 4, 350, "تغيير سوكت الشحن", "counter"),
]
# The one that was delivered, with the part it took off the shelf's price list and its labour.
DELIVERED = ("محمود حسن", "لابتوب 15.6 بوصة رمادي", "laptop", "فيه زراير مش شغالة", "delivered", 6)
DELIVERED_PART, DELIVERED_LABOUR, DELIVERED_NOTE = "كيبورد لابتوب", Decimal("300"), "تغيير الكيبورد"

# (name, English name, starting price in EGP, what it is, in English)
SERVICES: list[tuple[str, str, int, str, str]] = [
    ("فحص الجهاز وتحديد العطل", "Device check", 150, "بنفتح الجهاز ونقولك فيه إيه قبل أي تصليح.",
     "We open the device and tell you what is wrong before any repair."),
    ("تغيير شاشة موبايل", "Phone screen replacement", 900, "السعر النهائي حسب موديل الموبايل ونوع الشاشة.",
     "The final price depends on the phone and the kind of screen."),
    ("تنظيف لابتوب من الداخل", "Laptop cleaning", 350, "تنظيف المروحة وتغيير المعجون الحراري.", "The fan is cleaned and the thermal paste replaced."),
    ("تنزيل ويندوز ونقل الملفات", "Windows setup and file transfer", 300, "بننقل ملفاتك وننزّل ويندوز وتعريفات الجهاز.",
     "Your files are moved, and Windows and the device's drivers installed."),
]


async def seed(db, ctx) -> None:
    """Units and condition for the demo products, then the tickets and the services."""
    for product in ctx.products:
        product.unit = "عدد"
        condition = ("used" if any(w in product.name for w in USED)
                     else "refurbished" if any(w in product.name for w in REFURBISHED) else "new")
        product.extra = {**(product.extra or {}), "condition": condition}
    await db.flush()
    await _tickets(db, ctx)
    await _services(db, ctx)


async def _tickets(db, ctx) -> None:
    from app.activities.general.modules.repairs.models import RepairPart, RepairPrice, RepairTicket
    from app.activities.general.modules.repairs.service import new_code, step_of
    from app.framework import samples, stages

    ladder = stages.declared("repair_ticket", ctx.activity)
    part = next(p for p in ctx.products if p.name.startswith(DELIVERED_PART))
    total = part.retail_price + DELIVERED_LABOUR
    made = []
    for n, (name, device, kind, fault, stage, days, price, note, yes) in enumerate(
            [*TICKETS, (*DELIVERED, total, DELIVERED_NOTE, "counter")], start=1):
        came = ctx.now - timedelta(days=days, hours=3)
        ticket = RepairTicket(id=ctx.new_id(), tracking_code=new_code(), customer_name=name, customer_phone=f"019000000{n:02d}",
                              device_label=device, fault=fault, stage=stage, step=step_of(ladder, stage),
                              extra={"device_type": kind, "handover": "dropoff"}, created_at=came,
                              updated_at=came + timedelta(hours=min(days * 20, 48)))
        db.add(ticket)
        await db.flush()
        if price:
            asked = came + timedelta(hours=1)
            # Nobody's id on it, which is how a sample's price differs from the shop's own (repairs/samples.py).
            db.add(RepairPrice(ticket_id=ticket.id, number=1, amount=Decimal(price), currency="EGP", note=note, created_at=asked,
                               **({"decision": "approved", "decided_at": asked + timedelta(hours=1), "decided_via": yes} if yes else {})))
        made.append(ticket)
    done = made[-1]
    db.add(RepairPart(id=ctx.new_id(), ticket_id=done.id, product_id=part.id, warehouse_id=ctx.warehouses[0].id, name=part.name,
                      unit=part.unit, qty=Decimal("1"), list_price=part.retail_price, price=part.retail_price, created_at=done.created_at))
    await _invoice(db, ctx, done, part, total)
    await samples.mark(db, ctx.tenant_id, "repair_tickets", [t.id for t in made])


async def _invoice(db, ctx, ticket, part, total) -> None:
    """The delivered ticket's sale, as the other sample sales are: it moves no stock. Its labour is an item of its own,
    a sample too, so that the shop's first real repair makes the real one."""
    from app.activities.general.modules.inventory.models.product import Product
    from app.activities.general.modules.sales.models.sale import Sale, SaleItem, SaleMode, SaleStatus
    from app.activities.general.modules.sales.models.sale_payment import SalePayment

    labour = Product(id=ctx.new_id(), name="مصنعية صيانة (تجريبي)", name_en="Repair labour (sample)", unit="خدمة", kind="service",
                     stock_status="untracked", is_active=False, is_demo=True)
    db.add(labour)
    await db.flush()
    before = await db.scalar(select(func.count()).select_from(Sale).where(Sale.tenant_id == ctx.tenant_id, Sale.return_of.is_(None)))
    sale = Sale(id=ctx.new_id(), invoice_number=f"INV-{100001 + before}", warehouse_id=ctx.warehouses[0].id, cashier_id=ctx.owner_id,
                created_by=ctx.owner_id, sale_mode=SaleMode.retail, status=SaleStatus.confirmed, is_credit=False, payment_method="cash",
                total=total, net_total=total, paid_amount=total, buyer_name=ticket.customer_name, buyer_phone=ticket.customer_phone,
                from_module="repairs", from_record=ticket.id, from_part="sale", created_at=ticket.updated_at, is_demo=True)
    for product, price, cost, note in ((part, part.retail_price, part.cost_price, None),
                                       (labour, DELIVERED_LABOUR, Decimal("0"), DELIVERED_NOTE)):
        sale.items.append(SaleItem(id=ctx.new_id(), product_id=product.id, qty=Decimal("1"), unit_price=price, unit_cost=cost,
                                   discount=Decimal("0"), note=note, is_demo=True))
    db.add(sale)
    await db.flush()
    db.add(SalePayment(id=ctx.new_id(), sale_id=sale.id, method="cash", amount=total, created_at=sale.created_at, is_demo=True))


async def _services(db, ctx) -> None:
    from app.activities.general.modules.helpdesk.models import HelpdeskOffering
    from app.activities.general.modules.inventory.models.product import Product
    from app.framework import samples

    offered = [HelpdeskOffering(id=ctx.new_id(), tenant_id=ctx.tenant_id, name=name, name_en=name_en, description=said,
                                description_en=said_en, starting_amount=Decimal(price), currency="EGP")
               for name, name_en, price, said, said_en in SERVICES]
    db.add_all(offered)
    await samples.mark(db, ctx.tenant_id, "helpdesk_offerings", [o.id for o in offered])
    # What each is sold as, a sample too (inventory/services/service_items.py makes a real one's).
    db.add_all([Product(id=ctx.new_id(), name=o.name, name_en=o.name_en, unit="خدمة", kind="service", offering_id=o.id, price_from=True,
                        retail_price=o.starting_amount, is_demo=True) for o in offered])
    await db.flush()
