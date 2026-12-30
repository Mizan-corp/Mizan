"""Which shift a shortage is of, as the slip and the advances tab say it: «عجز وردية السبت 7 نوفمبر، 4:00 م، فرع المعادي»."""
from datetime import date

from app.platform.printing import sheet

AR_WEEKDAYS = ("الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد")
EN_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def shift_of(on: date | str, at: str | None, branch: str | None, lang: str) -> str:
    on = on if isinstance(on, date) else date.fromisoformat(on)
    en, said = lang == "en", []
    said.append(f"{EN_WEEKDAYS[on.weekday()]} {on.day} {sheet.EN_MONTHS[on.month - 1][:3]}" if en
                else f"{AR_WEEKDAYS[on.weekday()]} {on.day} {sheet.AR_MONTHS[on.month - 1]}")
    if at:
        hour = int(at[:2])
        said.append(f"{hour % 12 or 12}:{at[3:5]} {sheet.WORDS[lang]['pm' if hour >= 12 else 'am']}")
    if branch:
        said.append(branch)
    return (", " if en else "، ").join(said)
