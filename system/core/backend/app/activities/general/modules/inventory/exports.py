"""The items and their stock among the files of the workspace's data (platform/exports). Costs are in them: they are
for whoever runs the workspace."""
from app.platform.exports.files import File

PRODUCTS = """
    SELECT p.name, p.code, p.barcode, p.company, p.unit, p.retail_price, p.wholesale_price, NULLIF(p.cost_price, 0) AS cost_price,
           c.name as category, s.name as subcategory,
           CASE WHEN p.kind = 'service' THEN 'service' WHEN p.never_count THEN 'never_count' ELSE p.stock_status END AS stock_status,
           p.is_active, p.extra
    FROM products p
    LEFT JOIN subcategories s ON s.id = p.subcategory_id
    LEFT JOIN categories c ON c.id = COALESCE(p.category_id, s.category_id)
    WHERE p.tenant_id = :tid"""
# Each item in each branch that has counted it. Empty where no cost is known: a 0 would read as one.
STOCK = """
    SELECT p.name, p.code, w.name AS warehouse, COALESCE(b.qty, 0) AS qty, p.unit, p.retail_price,
           ROUND(COALESCE(NULLIF(p.avg_cost, 0), NULLIF(p.cost_price, 0)), 4) AS cost_price,
           ROUND(COALESCE(b.qty, 0) * COALESCE(NULLIF(p.avg_cost, 0), NULLIF(p.cost_price, 0)), 4) AS stock_value
    FROM warehouse_product_status st
    JOIN products p ON p.id = st.product_id
    JOIN warehouses w ON w.id = st.warehouse_id
    LEFT JOIN stock_balances b ON b.product_id = st.product_id AND b.warehouse_id = st.warehouse_id
    WHERE st.tenant_id = :tid AND st.status = 'tracked'"""

FILES = (
    File("products", "الأصناف والأسعار", "Items and prices", icon="Package", order=15, sql=PRODUCTS,
         by="NULLIF(p.code, '') NULLS LAST, p.name, p.id", record="product"),
    File("stock", "الأرصدة", "Stock", icon="Boxes", order=20, sql=STOCK, by="p.name, w.name, p.id"),
)
