"""What accounting records in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import CANCELLED, MONEY, Action, Detail

KIND = MONEY
DETAILS = {"number": Detail("رقم القيد", "Entry number"), "reversal": Detail("القيد العكسي", "Reversing entry"), "memo": Detail("البيان", "Memo")}
AUDITED = {
    "acc_entry.post": Action("ترحيل القيد[ {number}]", "Posted the journal entry[ {number}]"),
    "acc_entry.reverse": Action("عكس القيد[ {number}]", "Reversed the journal entry[ {number}]", look=CANCELLED),
}
