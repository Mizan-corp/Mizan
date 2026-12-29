"""Healthcare: demo data for a new workspace. CATALOG: category -> item names (Arabic trade
names), turned into products by modules/general/inventory/seed.py."""

CATALOG: list[tuple[str, list]] = [
    ('أدوية ومسكنات', [('مسكن باراسيتامول 500 مجم', None, 'علبة'), ('مضاد حيوي كبسولات 1 جم', None, 'علبة'), ('فيتامين C فوار 1000 مجم', None, 'علبة'), ('أقراص استحلاب للحلق', None, 'علبة')]),
    ('عناية ومستلزمات', [('شاش معقم طبي 10×10', None, 'علبة'), ('لاصق جروح طبي علبة', None, 'علبة'), 'كحول طبي معقم 70% 500 مل', 'جهاز قياس ضغط رقمي']),
    ('فيتامينات ومكملات', [('أوميجا 3 بلس كبسولات', None, 'علبة'), ('فيتامين د 5000 وحدة', None, 'علبة'), ('مكمل غذائي كالسيوم وزنك', None, 'علبة')]),
]


async def seed(db, ctx) -> None:
    """After the general demo data: the clinic's own records (patients, appointments, beds…)."""
    from app.activities.healthcare.modules.healthcare_clinic.seed import seed_clinic_records

    await seed_clinic_records(db, str(ctx.tenant_id))
