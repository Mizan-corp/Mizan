"""What the payroll engine writes beside a day, in the paper's language: the same words as the screens' (`dayNote` in the
module's strings.ts and ATTENDANCE_STATUS in its lib.ts). Anything else is somebody's own words, as they typed them."""
import re

from app.activities.general.modules.hr.services.slip import hours_of

# How the engine writes it, in Arabic when it is said otherwise, and in English.
_WORDS = tuple((re.compile(kept), ar, en) for kept, ar, en in (
    (r"قبل تاريخ التعيين", None, "Before the start date"),
    (r"بعد آخر يوم شغل", None, "After the last day"),
    (r"عطلة أسبوعية", None, "Weekly day off"),
    (r"غياب", None, "Absent"),
    (r"لم يتم تسجيل حضور اليوم", None, "No attendance yet today"),
    (r"شيفت مؤقت: (.*)", None, "Shift for the day: {0}"),
    (r"إجازة مدفوعة", None, "Paid leave"),
    (r"إجازة \(تجاوز الحد (\d+) أيام\)", None, "Unpaid leave (over {0} days)"),
    (r"مأمورية عمل", None, "Work errand"),
    (r"لم يسجل دخول", "ماسجّلش حضور، اتحسب من أول الوردية", "No check-in, counted from the shift's start"),
    (r"لم يسجل خروج", "ماسجّلش انصراف، اتحسب لآخر الوردية", "No check-out, counted to the shift's end"),
    (r"افتراض دخول وخصم ([\d.]+) ساعة", "ماسجّلش حضور، اتحسب من أول الوردية واتخصم {hours}", "No check-in, counted from the shift's start, {hours} deducted"),
    (r"افتراض خروج وخصم ([\d.]+) ساعة", "ماسجّلش انصراف، اتحسب لآخر الوردية واتخصم {hours}", "No check-out, counted to the shift's end, {hours} deducted"),
    (r"افتراض خروج مبكر (\d+) ساعة", "ماسجّلش انصراف، واتخصم {hours} مرتين", "No check-out, {hours} deducted twice"),  # months approved before it was taken once
    (r"عذر \(إلغاء التأخير\)", None, "Excused lateness"),
    (r"عذر \(إلغاء الانصراف المبكر\)", None, "Excused early leave"),
    (r"عذر", None, "Excused"),
    (r"قيد العمل", None, "Still at work"),
    (r"إلغاء الإضافي", None, "Overtime cancelled"),
))
_NO_SHIFT = {"لم يسجل دخول": ("ماسجّلش حضور، اتحسب يوم كامل", "No check-in, counted as a whole day"),
             "لم يسجل خروج": ("ماسجّلش انصراف، اتحسب يوم كامل", "No check-out, counted as a whole day")}
_NOT_COUNTED = (("ماسجّلش حضور", "No check-in"), ("ماسجّلش انصراف", "No check-out"))
NO_REASON = "تعديل يدوي"  # written on a day changed by hand when no reason was given
_STATUS = {"present": ("حاضر", "Present"), "absent": ("غائب", "Absent"), "leave": ("إجازة", "Leave"), "mission": ("مأمورية", "Work errand"),
           "excuse": ("عذر", "Excused"), "weekend": ("عطلة أسبوعية", "Weekly day off"), "pre-hire": ("قبل التعيين", "Before the start date"),
           "left": ("بعد آخر يوم شغل", "After the last day")}


def _say(part: str, lang: str, no_shift: bool) -> str:
    if no_shift and part in _NO_SHIFT:
        return _NO_SHIFT[part][lang == "en"]
    for kept, ar, en in _WORDS:
        if found := kept.fullmatch(part):
            words = en if lang == "en" else ar or part
            return words.format(*found.groups(), hours=hours_of(found[1], lang) if "{hours}" in words else "")
    return part


def day_note(note: str, lang: str, *, no_shift: bool = False, typed: bool = True) -> str:
    """The engine puts what the manager wrote between brackets, before its own words; not `typed` leaves it out. `no_shift`:
    a day of someone with none, counted whole."""
    said, out = re.fullmatch(r"\[(.*?)\](?: / (.*))?", note), []
    if said:
        out, note = [said[1]] if typed and said[1] != NO_REASON else [], said[2] or ""
    return "\u00a0· ".join([*out, *(_say(part, lang, no_shift) for part in (note.split(" / ") if note else ()))])


def missed_punch(check_in, check_out, lang: str) -> str:
    """The punch a day is missing, when it has the other."""
    return _NOT_COUNTED[bool(check_in)][lang == "en"] if bool(check_in) != bool(check_out) else ""


def note_of(day: dict, lang: str, *, typed: bool = True) -> str:
    """What is said beside a day of a salary's `daily_breakdown`: the same on every paper."""
    kept = day.get("note") or ""
    said = day_note(kept, lang, no_shift=bool(day.get("no_shift")), typed=typed)
    if not re.search("لم يسجل|افتراض|قيد العمل", kept):  # changed by hand: its missing punch was counted for nothing
        said = "\u00a0· ".join(x for x in (said, missed_punch(day.get("check_in"), day.get("check_out"), lang)) if x)
    return said or ("" if day.get("status") in (None, "present", "regular") else status_word(day["status"], lang))


def status_word(status: str, lang: str) -> str:
    return _STATUS[status][lang == "en"] if status in _STATUS else status
