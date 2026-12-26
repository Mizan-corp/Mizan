"""fashion: demo data for a new workspace (ERP-GAPS §3.3, «محل ملابس»).

CATALOG (category -> (item name, retail price in EGP)) becomes products through
modules/general/inventory/seed.py; seed() then sells each piece by the piece and gives it the fields
the inventory variant declares: who it is for, its fabric, how to care for it and, for some, what
the model in the photos wears. Sizes and colours wait for option sets (G9).
"""
CATALOG: list[tuple[str, list]] = [
    ('رجالي', [('تيشيرت قطن رجالي بياقة دائرية', 350), ('قميص كتان رجالي', 750), ('بنطلون جينز رجالي سليم', 950),
               ('هودي قطن رجالي', 890)]),
    ('حريمي', [('بلوزة فيسكوز حريمي', 520), ('فستان كتان صيفي', 1100), ('بنطلون جينز حريمي واسع', 980),
               ('كارديجان تريكو حريمي', 850)]),
    ('أطفال', [('تيشيرت قطن أطفال', 220), ('بيجامة قطن أطفال', 380), ('جاكيت جينز أطفال', 650)]),
    ('إكسسوارات', [('حزام جلد طبيعي', 300), ('شنطة كتف قماش', 420), ('كاب قطن', 180)]),
]

GENDER = {'رجالي': 'men', 'حريمي': 'women', 'أطفال': 'kids', 'إكسسوارات': 'unisex'}
# fabric -> how to care for it
CARE = {
    "قطن 100%": "غسيل على 30 درجة بالمقلوب، ومكوة متوسطة.",
    "كتان": "غسيل على 30 درجة، يتنشر في الظل، ومكوة عالية وهو رطب.",
    "دنيم قطن": "غسيل بالمقلوب على 30 درجة لوحده أول مرة، ومن غير مبيض.",
    "فيسكوز": "غسيل يدوي بمية فاترة، ومن غير عصر.",
    "تريكو أكريليك": "غسيل يدوي، ويتنشر مفرود عشان ما يتمطّش.",
    "جلد طبيعي": "يتمسح بقماشة ناشفة، وبعيد عن المية والشمس.",
    "قماش كانفاس": "يتمسح بقماشة مبلولة، ومن غير غسالة.",
}
FABRIC = {
    'تيشيرت قطن رجالي بياقة دائرية': "قطن 100%", 'قميص كتان رجالي': "كتان", 'بنطلون جينز رجالي سليم': "دنيم قطن",
    'هودي قطن رجالي': "قطن 100%", 'بلوزة فيسكوز حريمي': "فيسكوز", 'فستان كتان صيفي': "كتان",
    'بنطلون جينز حريمي واسع': "دنيم قطن", 'كارديجان تريكو حريمي': "تريكو أكريليك", 'تيشيرت قطن أطفال': "قطن 100%",
    'بيجامة قطن أطفال': "قطن 100%", 'جاكيت جينز أطفال': "دنيم قطن", 'حزام جلد طبيعي': "جلد طبيعي",
    'شنطة كتف قماش': "قماش كانفاس", 'كاب قطن': "قطن 100%",
}
MODEL = {
    'تيشيرت قطن رجالي بياقة دائرية': "طول الموديل 182 سم، وزنه 78 كجم، ولابس L",
    'قميص كتان رجالي': "طول الموديل 182 سم، وزنه 78 كجم، ولابس L",
    'فستان كتان صيفي': "طول الموديل 168 سم، وزنها 58 كجم، ولابسة S",
    'بنطلون جينز حريمي واسع': "طول الموديل 168 سم، وزنها 58 كجم، ولابسة 28",
}


async def seed(db, ctx) -> None:
    """Sold by the piece; who each is for, its fabric, its care and the model's size."""
    category = {name: cat for cat, items in CATALOG for name, _ in items}
    for product in ctx.products:
        product.unit = "قطعة"
        base = next((n for n in category if product.name.startswith(n)), None)
        if base is None:
            continue
        extra = {"gender": GENDER[category[base]], "fabric": FABRIC[base], "care": CARE[FABRIC[base]]}
        if base in MODEL:
            extra["model_info"] = MODEL[base]
        product.extra = {**(product.extra or {}), **extra}
    await db.flush()
