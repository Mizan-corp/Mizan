"""The site's own Arabic sentences, in the shop's spoken voice, and one name for the page a device is followed on.

What Mizan writes on a shop's site (a form's intro, a message, an empty list) used to mix written Arabic with spoken. The
presets now have one voice. Pages built before keep the older sentences in their saved content: where a sentence is still
exactly the one Mizan wrote, it is drawn as Mizan writes it today. What the owner typed is never touched, and nothing
saved is rewritten (the rule `render._PRESET_COPY` follows for the presets' English lines).
"""

SPOKEN = {
    "السلة فارغة.": "السلة فاضية.",
    "تم استلام طلبك بنجاح! سنتصل بك لتأكيد الطلب.": "طلبك وصلنا! هنكلمك نأكد الطلب.",
    "تم استلام طلبك بنجاح!": "طلبك وصلنا!",
    "رقم الهاتف": "رقم الموبايل",
    "لم نجد طلبًا بهذا الكود ورقم الهاتف. راجع البيانات وحاول مرة أخرى.":
        "ما لقيناش جهاز بالكود ورقم الموبايل دول. راجعهم وجرّب تاني.",
    "أرسل لي الكود": "ابعتلي الكود",
    "تم تسجيل دخولك.": "دخلت على حسابك.",
    "الكود غير صحيح. حاول مرة أخرى.": "الكود مش مظبوط. جرّب تاني.",
    "أخبرنا بما تحتاجه وسنتصل بك.": "قول لنا محتاج إيه وهنكلمك.",
    "ما الذي تحتاجه؟": "محتاج إيه؟",
    "إرسال الطلب": "ابعت الطلب",
    "شكرًا لك. سنتواصل معك قريبًا.": "شكرًا ليك. هنكلمك قريب.",
    "لا توجد خدمات متاحة للطلب حاليًا.": "مفيش خدمات متاحة للطلب دلوقتي.",
    "لا توجد خدمات متاحة حاليًا.": "مفيش خدمات متاحة دلوقتي.",
    "لم تحفظ أي شيء بعد.": "لسه ما حفظتش حاجة.",
    "سجّل الدخول لترى ما حفظته.": "سجّل دخولك عشان تشوف اللي حفظته.",
    "لم تطلب أي شيء بعد.": "لسه ما طلبتش حاجة.",
    "سجّل الدخول لترى طلباتك.": "سجّل دخولك عشان تشوف طلباتك.",
    "قيد التجهيز": "بيتجهّز",
    "لم تحفظ أي عنوان بعد.": "لسه ما حفظتش عنوان.",
    "اجعله الافتراضي": "خليه الأساسي",
    "افتراضي": "الأساسي",
    "تم الحفظ.": "اتحفظ.",
    "راجع الاسم ورقم الهاتف والعنوان.": "راجع الاسم ورقم الموبايل والعنوان.",
    "يمكنك حفظ عشرة عناوين كحد أقصى.": "تقدر تحفظ لحد عشر عناوين.",
    "سجّل الدخول لترى عناوينك.": "سجّل دخولك عشان تشوف عناوينك.",
    "يسعدنا أن نسمع منك.": "يسعدنا نسمع منك.",
    "البريد الإلكتروني": "الإيميل",
    "برقم التذكرة من الموقع": "بكود التتبع من الموقع",
    # The page a device is followed on had three names on one site: in the menu, in the page and on the button to it.
    "تتبع الصيانة": "تتبع جهازك",
    "Track a repair": "Track your device",
    "Track your repair": "Track your device",
}


def spoken(value):
    """`value`, or what Mizan says today where it is one of its older sentences."""
    return SPOKEN.get(value, value) if isinstance(value, str) else value


def spoken_content(content: dict) -> dict:
    """A block's content in one language with Mizan's older sentences said as they are today."""
    if not any(isinstance(v, str) and v in SPOKEN for v in content.values()):
        return content
    return {k: spoken(v) for k, v in content.items()}
