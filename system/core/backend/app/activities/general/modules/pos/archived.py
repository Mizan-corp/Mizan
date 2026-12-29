"""Where the branch of a document the till files in the archive is written (framework/archived.py)."""
_SHIFT = "SELECT sh.warehouse_id FROM shifts sh WHERE sh.tenant_id = {doc}.tenant_id AND sh.id = {doc}.ref_id"
BRANCHES = {"shift_handover": _SHIFT, "shift_report": _SHIFT}
