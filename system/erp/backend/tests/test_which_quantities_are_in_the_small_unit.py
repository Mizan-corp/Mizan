"""A product also sold by a smaller unit keeps its stock in that unit: 17 strips. What people write on a paper stays as they
wrote it: 5 boxes and 2 strips (inventory/services/small_unit.py). Turning a product into one of those multiplies every
quantity of the first kind and none of the second, so each column that can hold a quantity is named here, and a new one
fails this test until somebody says which it is."""
from sqlalchemy import text

from app.db.base import AsyncSessionLocal
from tests.test_order_is_a_sale import cleanup_db_connections, pytestmark  # noqa: F401

# In the unit the stock is kept in: multiplied when a product starts being sold by a smaller unit.
SMALL = {
    "stock_balances": {"qty"}, "stock_movements": {"qty", "already_sold"}, "product_cost_changes": {"qty"}, "batches_lots": {"qty"}, "batches_lot_movements": {"qty"},
    "stock_transfer_lines": {"sent", "arrived", "back", "lost", "extra"}, "stock_transfer_events": {"quantities"},
    "stocktake_entries": {"qty", "elsewhere"}, "stocktake_lines": {"counted", "expected", "difference", "on_hand"},
    "stocktake_late_decisions": {"counted", "difference", "by_person"},
}
# As somebody wrote it, in the product's own unit (or, where the row has a mark or a unit of its own, in that one): never touched.
WRITTEN = {
    "sale_items": {"qty", "extra"},  # `small` on the line, and on each batch in its extra
    "pharmacy_controlled_logs": {"quantity"},  # its `unit`
    "pharmacy_controlled_returns": {"quantity"},  # the unit of the line it came back of
    "products": {"reorder_point", "reorder_qty", "reorder_level"}, "collection_items": {"qty"}, "supplier_prices": {"min_qty"},
    "purchase_order_items": {"qty_ordered", "qty_received"}, "purchase_receipt_items": {"qty", "sent_back"}, "purchase_return_items": {"qty"},
    "repair_parts": {"qty"}, "restaurant_order_lines": {"qty"}, "storefront_order_items": {"quantity"}, "clinic_prescriptions": {"quantity"},
}
# Money, places in a list, and what a workspace adds: not quantities.
OTHER = {
    "batches_lots": {"unit_cost"}, "pharmacy_drugs": {"unit_price"}, "product_images": {"position"},
    "scheduling_services": {"minutes"},
    "products": {"retail_price", "wholesale_price", "cost_price", "avg_cost", "compare_at_price", "extra", "previous_slugs", "per_unit", "small_price",
                 "lead_days_min", "lead_days_max"},
    "purchase_order_items": {"line_no", "unit_cost", "extra", "tax_rate", "tax_amount", "net_amount"}, "purchase_price_history": {"old_cost", "new_cost"},
    "purchase_receipt_items": {"unit_cost", "tax_rate", "tax_amount", "net_amount"},
    "purchase_return_items": {"unit_cost", "tax_rate", "tax_amount", "net_amount"},
    "repair_parts": {"list_price", "price"}, "restaurant_dish_options": {"position"}, "restaurant_dishes": {"position"},
    "restaurant_order_lines": {"price", "position"},
    "sale_items": {"unit_price", "unit_cost", "discount", "tax_rate", "tax_amount", "net_amount", "list_price"},
    "stock_movements": {"unit_cost", "unit_price", "sold_cost_change", "cost_rounding"},
    "product_cost_changes": {"cost_before", "cost_after", "value_change", "cost_rounding"}, "stock_transfer_lines": {"lot", "position"}, "stocktake_late_decisions": {"entries"},
    "stocktake_entries": {"round"}, "stocktake_lines": {"unit_cost", "round"}, "storefront_order_items": {"unit_price", "unit_cost", "total_price"}, "supplier_prices": {"price"},
    # Stock of another kind, which no product of the shop's is behind.
    "hlt_medical_items": {"stock_qty", "min_alert_qty"}, "hlt_pharmacy_formulary": {"stock_qty"}, "hlt_prescription_dispense": {"quantity"},
    "pharmacy_batches": {"quantity_on_hand"}, "restaurant_recipe_items": {"qty_per_portion"}, "restaurant_waste_logs": {"qty"},
}


async def test_every_column_that_can_hold_a_quantity_is_named():
    async with AsyncSessionLocal() as s:
        found = {(r.table_name, r.column_name) for r in (await s.execute(text(r"""
            SELECT c.table_name, c.column_name FROM information_schema.columns c JOIN information_schema.tables t USING (table_schema, table_name)
             WHERE c.table_schema = 'public' AND t.table_type = 'BASE TABLE'
               AND c.data_type IN ('numeric', 'integer', 'bigint', 'smallint', 'real', 'double precision', 'json', 'jsonb')
               AND (c.column_name ~ '(^|_)(qty|quantity|quantities)(_|$)' OR c.table_name = 'products' OR EXISTS (
                    SELECT 1 FROM information_schema.columns p
                     WHERE p.table_schema = 'public' AND p.table_name = c.table_name AND p.column_name = 'product_id'))"""))).all()}
    kinds = [{(table, column) for table, columns in kind.items() for column in columns} for kind in (SMALL, WRITTEN, OTHER)]
    named = set().union(*kinds)
    assert found - named == set(), "a new column: is it stock (SMALL), what somebody wrote (WRITTEN), or no quantity (OTHER)?"
    assert named - found == set(), "a column that isn't there any more"
    assert len(named) == sum(map(len, kinds)), "a column named twice"
