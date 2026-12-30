"""The customers among the files of the workspace's data (platform/exports), and in the page's own download."""
from app.platform.exports.files import File

CUSTOMERS = """
    SELECT c.name, c.phone, c.balance,
           CASE WHEN c.credit_limit > 0 AND c.balance > c.credit_limit THEN 'over_limit' WHEN c.balance > 0 THEN 'owes'
                WHEN c.balance < 0 THEN 'in_credit' ELSE 'settled' END AS account_state,
           c.credit_limit, c.is_active, c.extra FROM customers c
    WHERE c.tenant_id = :tid"""

FILES = (
    File("customers", "العملاء", "Customers", icon="Users", order=10, sql=CUSTOMERS, by="c.name, c.id", record="customer"),
)
