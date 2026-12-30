"""The invoices and what is on them among the files of the workspace's data (platform/exports), and in the page's
own download."""
from app.framework.sheets import WALK_IN
from app.platform.exports.files import File
from app.platform.tenancy.clock import TZ_NAME

# A document's state in the words of the screen's list (`statusLabel`, the sales module's lib.ts).
_STATUS = """CASE WHEN s.status::text = 'cancelled' THEN 'ملغاة' WHEN s.status::text = 'quotation' THEN 'عرض سعر'
                    WHEN s.status::text = 'draft' THEN 'مسودة' WHEN s.status::text = 'returned' THEN 'مستند مرتجع'
                    WHEN COALESCE(s.returns_total, 0) > 0 AND s.returns_total >= COALESCE(s.net_total, 0) THEN 'مرتجعة بالكامل'
                    WHEN COALESCE(s.returns_total, 0) > 0 THEN 'مرتجعة جزئياً'
                    WHEN s.is_credit AND s.net_total - COALESCE(s.paid_amount, 0) > 0 THEN 'متبقي'
                    WHEN s.payment_method = 'cod' THEN 'مكتملة' ELSE 'مدفوع' END"""
SALES = f"""
    SELECT s.invoice_number, (s.created_at AT TIME ZONE '{TZ_NAME}')::date AS date, COALESCE(c.name, o.customer_name, s.buyer_name, '{WALK_IN}') as customer,
           s.total, s.discount_amount, s.net_total, COALESCE(s.tax_amount, 0) AS tax_amount, s.delivery_fee,
           s.source, o.order_number, s.paid_amount, s.is_credit,
           s.payment_method, u.full_name as cashier, {_STATUS} AS status, w.name as warehouse, s.extra
    FROM sales s
    LEFT JOIN customers c ON c.id = s.customer_id
    LEFT JOIN users u ON u.id = s.cashier_id
    LEFT JOIN warehouses w ON w.id = s.warehouse_id
    LEFT JOIN storefront_orders o ON o.id = s.order_id
    WHERE s.tenant_id = :tid"""
LINES = f"""
    SELECT s.invoice_number, (s.created_at AT TIME ZONE '{TZ_NAME}')::date AS date, p.name AS product, p.code,
           i.qty, i.unit_price, i.discount, i.tax_amount
    FROM sale_items i
    JOIN sales s ON s.id = i.sale_id
    LEFT JOIN products p ON p.id = i.product_id
    WHERE i.tenant_id = :tid"""

FILES = (
    File("invoices", "الفواتير", "Invoices", icon="Receipt", order=30, sql=SALES, by="s.created_at DESC, s.id", record="sale"),
    File("invoice-items", "أصناف الفواتير", "Items on invoices", icon="Receipt", order=40, sql=LINES,
         by="s.created_at DESC, s.id, i.id"),
)
