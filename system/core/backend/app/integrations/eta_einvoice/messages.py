"""What the e-receipt's set-up answers when it can't keep something, in Arabic and English."""
from __future__ import annotations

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
    "item_code": ("ده مش كود من أكواد مصلحة الضرائب. اكتب باركود المصنع (13 رقم)، أو كودك المسجل اللي أوله EG-\u200e، أو كود المجموعة (8 أرقام أولها 1000)",
                  "That isn't one of the tax authority's codes. Write the factory barcode (13 digits), your registered code starting with EG-, or a group code (8 digits starting with 1000)"),
    "unit": ("اختار وحدة من القايمة", "Pick a unit from the list"),
    "product": ("الصنف مش موجود", "The product wasn't found"),
    "category": ("التصنيف مش موجود", "The category wasn't found"),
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
