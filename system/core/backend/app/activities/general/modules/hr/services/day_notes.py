"""What the payroll engine writes beside a day, in the paper's language: the same words as the screens' (`dayNote` in the
module's strings.ts and ATTENDANCE_STATUS in its lib.ts). Anything else is somebody's own words, as they typed them."""
import re

_IN_ENGLISH = tuple((re.compile(ar), en) for ar, en in (
    (r"قبل تاريخ التعيين", "before the start date"),
    (r"بعد آخر يوم شغل", "after the last day"),
    (r"عطلة أسبوعية", "weekly day off"),
    (r"غياب", "absent"),
    (r"لم يتم تسجيل حضور اليوم", "no attendance yet today"),
    (r"شيفت مؤقت: (.*)", r"shift for the day: \1"),
    (r"إجازة مدفوعة", "paid leave"),
    (r"إجازة \(تجاوز الحد (\d+) أيام\)", r"unpaid leave (over \1 days)"),
    (r"مأمورية عمل", "work errand"),
    (r"افتراض دخول وخصم ([\d.]+) ساعة", r"no check-in: \1 h deducted"),
    (r"افتراض خروج وخصم ([\d.]+) ساعة", r"no check-out: \1 h deducted"),
    (r"افتراض خروج مبكر (\d+) ساعة", r"no check-out: \1 h deducted twice"),  # months approved before it was taken once
    (r"لم يسجل دخول", "no check-in"),
    (r"لم يسجل خروج", "no check-out"),
    (r"عذر \(إلغاء التأخير\)", "excused lateness"),
    (r"عذر \(إلغاء الانصراف المبكر\)", "excused early leave"),
    (r"عذر", "excused"),
    (r"قيد العمل", "still at work"),
    (r"إلغاء الإضافي", "overtime cancelled"),
))
NO_REASON = "تعديل يدوي"  # written on a day changed by hand when no reason was given
_STATUS = {"present": ("حاضر", "Present"), "absent": ("غائب", "Absent"), "leave": ("إجازة", "Leave"), "mission": ("مأمورية", "Work errand"),
           "excuse": ("عذر", "Excused"), "weekend": ("عطلة أسبوعية", "Weekly day off"), "pre-hire": ("قبل التعيين", "Before the start date"),
           "left": ("بعد آخر يوم شغل", "After the last day")}


def day_note(note: str, lang: str) -> str:
    """The engine puts what the manager wrote between brackets, before its own words."""
    said, out = re.fullmatch(r"\[(.*?)\](?: / (.*))?", note), []
    if said:
        out, note = [said[1]] if said[1] != NO_REASON else [], said[2] or ""
    for part in note.split(" / ") if note else ():
        out.append(next((found.expand(en) for ar, en in _IN_ENGLISH if (found := ar.fullmatch(part))), part) if lang == "en" else part)
    return "\u00a0· ".join(out)


def status_word(status: str, lang: str) -> str:
    return _STATUS[status][lang == "en"] if status in _STATUS else status
