"""An amount in words, as Egyptian invoices write it under the total: «فقط ألف ومائتان وخمسون جنيهًا لا غير».

Egyptian pounds only: another currency has its own nouns, and a document in it prints without the line."""
from __future__ import annotations

from decimal import Decimal

_UNITS = ("", "واحد", "اثنان", "ثلاثة", "أربعة", "خمسة", "ستة", "سبعة", "ثمانية", "تسعة", "عشرة", "أحد عشر", "اثنا عشر",
          "ثلاثة عشر", "أربعة عشر", "خمسة عشر", "ستة عشر", "سبعة عشر", "ثمانية عشر", "تسعة عشر")
_TENS = ("", "", "عشرون", "ثلاثون", "أربعون", "خمسون", "ستون", "سبعون", "ثمانون", "تسعون")
_HUNDREDS = ("", "مائة", "مائتان", "ثلاثمائة", "أربعمائة", "خمسمائة", "ستمائة", "سبعمائة", "ثمانمائة", "تسعمائة")
# One, two, three to ten, eleven to ninety-nine of each.
_SCALES = ((10**9, ("مليار", "ملياران", "مليارات", "مليارًا")), (10**6, ("مليون", "مليونان", "ملايين", "مليونًا")),
           (1000, ("ألف", "ألفان", "آلاف", "ألفًا")))
_POUND, _PIASTRE = ("جنيه", "جنيهان", "جنيهات", "جنيهًا"), ("قرش", "قرشان", "قروش", "قرشًا")

_EN = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
       "eighteen nineteen").split()
_EN_TENS = "- - twenty thirty forty fifty sixty seventy eighty ninety".split()


def _small(n: int) -> str:
    """1 to 999 in Arabic."""
    rest = n % 100
    tail = _UNITS[rest] if rest < 20 else " و".join(x for x in (_UNITS[rest % 10], _TENS[rest // 10]) if x)
    return " و".join(x for x in (_HUNDREDS[n // 100], tail) if x)


def _form(n: int, forms: tuple[str, ...]) -> str:
    """The noun as `n` of it is said, for an `n` already said in words."""
    rest = n % 100
    return forms[2] if 3 <= rest <= 10 else forms[3] if rest >= 11 else forms[0]


def _before(said: str) -> str:
    """The number as it stands right before its noun, where a dual loses its last letter: «مائتا جنيه»."""
    return said[:-1] if said.endswith(("مائتان", "ألفان", "مليونان", "ملياران")) else said


def _counted(n: int, forms: tuple[str, ...]) -> str:
    return forms[0] if n == 1 else forms[1] if n == 2 else f"{_before(_small(n))} {_form(n, forms)}"


def _arabic(pounds: int, piastres: int) -> str:
    # A last one or two is said by the noun itself: «مائة وجنيهان».
    alone = pounds % 100 if pounds % 100 in (1, 2) else 0
    parts, rest = [], pounds - alone
    for scale, forms in _SCALES:
        if rest >= scale:
            parts.append(_counted(rest // scale, forms))
            rest %= scale
    if rest:
        parts.append(_small(rest))
    said = " و".join(parts)
    if alone:
        said = " و".join(x for x in (said, "جنيه واحد" if alone == 1 else "جنيهان") if x)
    elif said:
        said = f"{_before(said)} {_form(pounds, _POUND)}"
    if piastres:
        said = " و".join(x for x in (said, _counted(piastres, _PIASTRE)) if x)
    return f"فقط {said or 'صفر جنيه'} لا غير"


def _english_number(n: int) -> str:
    if n < 20:
        return _EN[n]
    if n < 100:
        return _EN_TENS[n // 10] + (f"-{_EN[n % 10]}" if n % 10 else "")
    for scale, name in ((10**9, "billion"), (10**6, "million"), (1000, "thousand"), (100, "hundred")):
        if n >= scale:
            return f"{_english_number(n // scale)} {name}" + (f" {_english_number(n % scale)}" if n % scale else "")
    return ""


def _english(pounds: int, piastres: int) -> str:
    said = " and ".join(x for x in (
        f"{_english_number(pounds)} Egyptian pound{'' if pounds == 1 else 's'}" if pounds or not piastres else "",
        f"{_english_number(piastres)} piastre{'' if piastres == 1 else 's'}" if piastres else "") if x)
    return f"{said[0].upper()}{said[1:]} only"


def in_words(amount, lang: str = "ar", currency: str | None = None) -> str:
    """"" for an amount it can't say: negative, a trillion or more, or not in Egyptian pounds."""
    cents = int((Decimal(str(amount or 0)) * 100).to_integral_value())
    if (currency or "EGP").upper() != "EGP" or not 0 <= cents < 10**14:
        return ""
    return (_english if lang == "en" else _arabic)(*divmod(cents, 100))
