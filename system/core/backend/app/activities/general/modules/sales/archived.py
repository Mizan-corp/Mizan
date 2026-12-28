"""Where the branch of a document sales files in the archive is written (framework/archived.py)."""
_SALE = "SELECT s.warehouse_id FROM sales s WHERE s.tenant_id = {doc}.tenant_id AND s.id = {doc}.ref_id"
BRANCHES = {"sale_invoice": _SALE, "quotation": _SALE}
