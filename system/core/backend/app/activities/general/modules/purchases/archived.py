"""Where the branch of a document purchases files in the archive is written (framework/archived.py)."""
_ORDER = "SELECT po.warehouse_id FROM purchase_orders po WHERE po.tenant_id = {doc}.tenant_id AND po.id = {doc}.ref_id"
BRANCHES = {"purchase_order": _ORDER, "purchase_invoice": _ORDER}
