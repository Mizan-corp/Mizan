"""Where the branch of a document finance files in the archive is written (framework/archived.py)."""
BRANCHES = {"safe_deposit": "SELECT d.warehouse_id FROM safe_deposits d WHERE d.tenant_id = {doc}.tenant_id AND d.doc_number = {doc}.doc_number"}
