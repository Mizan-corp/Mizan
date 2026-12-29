"""What branch operations records in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import Action

AUDITED = {
    "dispatch.create": Action("صرف بضاعة لفرع", "Sent goods to a branch"),
    "dispatch.cancel": Action("لغى إذن صرف", "Cancelled a dispatch"),
    "stock_request.create": Action("طلب بضاعة من فرع", "Asked a branch for goods"),
    "stock_request.approve": Action("وافق على طلب بضاعة", "Approved a request for goods"),
    "stock_request.fulfil": Action("صرف طلب بضاعة", "Sent the goods requested"),
    "stock_request.cancel": Action("لغى طلب بضاعة", "Cancelled a request for goods"),
}
