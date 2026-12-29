"""Where the branches of a document operations files in the archive are written (framework/archived.py):
both ends of a transfer read its paper, from the day it is sent."""
# Moved goods say where they left and arrived; a request moved nothing yet, and keeps the two ids itself.
_MOVED = "SELECT DISTINCT m.warehouse_id FROM stock_movements m WHERE m.tenant_id = {doc}.tenant_id AND m.ref_id = {doc}.ref_id"
_ASKED = "SELECT {doc}.metadata->>k FROM unnest(ARRAY['from_id', 'to_id']) k"
# Goods on the way have left one end and not arrived at the other (inventory/transfers): their transfer names both.
_SENT = _MOVED + (" UNION SELECT unnest(ARRAY[t.from_warehouse_id, t.to_warehouse_id]) FROM stock_transfers t"
                  " WHERE t.tenant_id = {doc}.tenant_id AND t.id = {doc}.ref_id")
BRANCHES = {"dispatch_order": _SENT, "goods_receipt": _MOVED, "stock_request": _ASKED}
