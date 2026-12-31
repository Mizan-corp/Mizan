"""What accounting records in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import CANCELLED, MONEY, Action, Detail

KIND = MONEY
DETAILS = {"number": Detail("رقم القيد", "Entry number"), "reversal": Detail("القيد العكسي", "Reversing entry"), "memo": Detail("البيان", "Memo")}
AUDITED = {
    "acc_entry.post": Action("ترحيل القيد[ {number}]", "Posted the journal entry[ {number}]"),
    "acc_entry.reverse": Action("عكس القيد[ {number}]", "Reversed the journal entry[ {number}]", look=CANCELLED),
    "acc_day.post": Action("ترحيل يوم ناقص من الدفاتر", "Posted a day missing from the books"),
    "acc_day.by_hand": Action("تعليم أيام ناقصة إنها متسجلة يدوي", "Marked missing days as entered by hand"),
    "acc_day.back": Action("رجوع أيام ناقصة للقايمة", "Put missing days back on the list"),
}
