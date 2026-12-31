"""The expenses among the files of the workspace's data (platform/exports), and in the page's own download."""
from app.platform.exports.files import File

EXPENSES = """
    SELECT e.date, e.description, e.amount, v.name as vendor, e.status, e.payment_method, e.is_recurring
    FROM expenses e LEFT JOIN expense_vendors v ON v.id = e.vendor_id
    WHERE e.tenant_id = :tid"""

FILES = (
    File("expenses", "المصروفات", "Expenses", icon="Wallet", order=80, sql=EXPENSES, by="e.date DESC, e.created_at DESC, e.id"),
)
