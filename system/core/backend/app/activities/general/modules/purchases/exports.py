"""The suppliers and the purchase orders among the files of the workspace's data (platform/exports), and in the
pages' own downloads."""
from app.activities.general.modules.purchases.service import TOTAL_SQL
from app.platform.exports.files import File
from app.platform.tenancy.clock import TZ_NAME

SUPPLIERS = """
    SELECT name, phone, balance, is_active, extra FROM suppliers
    WHERE tenant_id = :tid"""
PURCHASES = f"""
    SELECT po.po_number, (po.created_at AT TIME ZONE '{TZ_NAME}')::date AS date, s.name as supplier,
           {TOTAL_SQL} as total_cost, CAST(po.status AS text) AS status, w.name as warehouse
    FROM purchase_orders po
    LEFT JOIN suppliers s ON s.id = po.supplier_id
    LEFT JOIN warehouses w ON w.id = po.warehouse_id
    WHERE po.tenant_id = :tid"""
LINES = f"""
    SELECT po.po_number, (po.created_at AT TIME ZONE '{TZ_NAME}')::date AS date, p.name AS product, p.code,
           i.qty_ordered, i.qty_received, i.unit_cost
    FROM purchase_order_items i
    JOIN purchase_orders po ON po.id = i.po_id
    LEFT JOIN products p ON p.id = i.product_id
    WHERE i.tenant_id = :tid"""

FILES = (
    File("suppliers", "الموردين", "Suppliers", icon="Truck", order=50, sql=SUPPLIERS, by="name, id", record="supplier"),
    File("purchases", "المشتريات", "Purchases", icon="ShoppingCart", order=60, sql=PURCHASES, by="po.created_at DESC, po.id DESC"),
    File("purchase-items", "أصناف المشتريات", "Items purchased", icon="ShoppingCart", order=70, sql=LINES,
         by="po.created_at DESC, po.id DESC, i.line_no, i.id"),
)
