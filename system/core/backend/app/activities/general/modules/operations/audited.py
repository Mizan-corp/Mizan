"""What moving goods between branches records in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import STOCK, Action, Detail

KIND = STOCK
DETAILS = {
    "from": Detail("من", "From"),
    "to": Detail("إلى", "To"),
    "items_count": Detail("عدد الأصناف", "Products"),
    "dispatch": Detail("إذن الصرف", "Dispatch"),
}
AUDITED = {
    "dispatch.create": Action("صرف بضاعة[ من «{from}»][ لـ «{to}»]", "Sent goods[ from “{from}”][ to “{to}”]"),
    "dispatch.cancel": Action("إلغاء إذن الصرف[ {doc_number}]", "Cancelled the dispatch[ {doc_number}]", reason="reason"),
    "stock_request.create": Action("طلب بضاعة[ من «{from}»][ لـ «{to}»]", "Asked for goods[ from “{from}”][ for “{to}”]", routine=True),
    "stock_request.approve": Action("الموافقة على طلب البضاعة[ {doc_number}]", "Approved the request for goods[ {doc_number}]", reason="note", routine=True),
    "stock_request.fulfil": Action("صرف طلب البضاعة[ {doc_number}]", "Sent the goods requested[ {doc_number}]", routine=True),
    "stock_request.cancel": Action("إلغاء طلب البضاعة[ {doc_number}]", "Cancelled the request for goods[ {doc_number}]", reason="reason"),
}
