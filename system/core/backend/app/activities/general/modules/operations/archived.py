"""Where the branches of a document operations files in the archive are written (framework/archived.py):
both ends of a transfer read its paper."""
# Moved goods say where they left and arrived; a request moved nothing yet, and keeps the two ids itself.
_MOVED = "SELECT DISTINCT m.warehouse_id FROM stock_movements m WHERE m.tenant_id = {doc}.tenant_id AND m.ref_id = {doc}.ref_id"
_ASKED = "SELECT {doc}.metadata->>k FROM unnest(ARRAY['from_id', 'to_id']) k"
BRANCHES = {"dispatch_order": _MOVED, "goods_receipt": _MOVED, "stock_request": _ASKED}
