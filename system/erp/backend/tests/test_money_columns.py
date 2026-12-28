"""Money is never a float (SYSTEM-REVIEW R8, docs/MODULE_STANDARD.md): a column whose name says
money (a price, an amount, a total, a fee, a cost, a balance, …) is `Numeric`, never `Float`.

Checked twice: on the models every service registers (no database), and on the migrated database
(tables that only migrations create, such as site_carts, are covered there). The columns
that still keep money in floats are listed in FLOAT_MONEY_TODAY; the list only shrinks: a column that is fixed must leave it (the stale-entry test fails until it does), and nothing new may
join it. Fix a listed column with a migration like v156_site_orders_exact (round(x::numeric, 2)).
"""
import os
import re

import pytest

# "money-named": one of these words as a whole part of the snake_case name...
MONEY_WORDS = re.compile(
    r"(^|_)(price|prices|amount|subtotal|total|fee|fees|cost|costs|balance|paid|charge|charges|deposit|"
    r"salary|wage|wages|revenue|budget|tuition|egp|money|refund|commission)(_|$)")
# ...unless another part says it is a ratio or a measure, not an amount of money.
NOT_MONEY_WORDS = re.compile(r"(^|_)(percent|pct|rate|ratio|multiplier|weight|tons|kg|qty|quantity|count|hours|days)(_|$)")

# Float money as on master at d4422aeb once E1-01 fixed the website orders: the clinic, the pharmacy,
# the restaurant and platform billing (tenant_billing_invoices). Only shrinks.
FLOAT_MONEY_TODAY = frozenset({
    "clinic_appointments.consultation_fee",
    "clinic_insurance_claims.approved_amount",
    "clinic_insurance_claims.claimed_amount",
    "clinic_invoices.insurance_amount",
    "clinic_invoices.paid_amount",
    "clinic_invoices.patient_amount",
    "clinic_invoices.total",
    "clinic_lab_orders.test_fee",
    "pharmacy_batches.purchase_cost",
    "pharmacy_drugs.unit_price",
    "pharmacy_prescriptions.patient_paid",
    "pharmacy_prescriptions.total_amount",
    "restaurant_recipe_items.unit_cost",
    "restaurant_recipes.sale_price",
    "restaurant_tables.order_total",
    "restaurant_waste_logs.estimated_cost",
    "tenant_billing_invoices.amount_egp",
})


def money_named(column: str) -> bool:
    return bool(MONEY_WORDS.search(column)) and not NOT_MONEY_WORDS.search(column)


def _float_money_in_models() -> set[str]:
    import main  # noqa: F401  (registers every mounted module's models)
    from sqlalchemy import Float

    from app.db.base import Base
    from app.models.registry import load_all_models

    load_all_models()
    return {f"{t.name}.{c.name}" for t in Base.metadata.sorted_tables for c in t.columns
            if isinstance(c.type, Float) and money_named(c.name)}


def test_the_rule_reads_names_as_money_or_not():
    for name in ("subtotal", "total_amount", "unit_price", "delivery_fee", "unit_cost", "balance_due",
                 "amount_egp", "paid_amount", "storage_charges"):
        assert money_named(name), name
    for name in ("discount_percent", "discount_rate", "cost_multiplier", "total_weight_tons", "quantity",
                 "numeric_value", "tax_code", "pricing_mode"):
        assert not money_named(name), name


def test_no_model_keeps_money_in_a_float():
    found = _float_money_in_models()
    new = sorted(found - FLOAT_MONEY_TODAY)
    assert not new, f"money in a Float column (use Numeric(14, 2)): {new}"


def test_the_list_of_float_money_only_shrinks():
    stale = sorted(FLOAT_MONEY_TODAY - _float_money_in_models())
    assert not stale, f"no longer Float: remove from FLOAT_MONEY_TODAY: {stale}"


def test_website_orders_keep_exact_money():
    from sqlalchemy import Numeric

    from app.activities.general.modules.storefront.models import StorefrontOrder, StorefrontOrderItem

    for model, names in ((StorefrontOrder, ("subtotal", "delivery_fee", "discount_amount", "total_amount")),
                         (StorefrontOrderItem, ("unit_price", "unit_cost", "total_price"))):
        for name in names:
            col = model.__table__.c[name]
            assert isinstance(col.type, Numeric) and col.type.asdecimal, f"{model.__tablename__}.{name}"
            assert (col.type.precision, col.type.scale) == (14, 2), f"{model.__tablename__}.{name}"


@pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL not set")
async def test_no_table_in_the_database_keeps_money_in_a_float():
    from sqlalchemy import text

    from app.db.base import AsyncSessionLocal, Base, engine

    async with AsyncSessionLocal() as s:
        rows = (await s.execute(text(
            "SELECT table_name || '.' || column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND data_type IN ('double precision', 'real')"))).scalars().all()
    await engine.dispose()
    # A table no model declares is what a removed module left until its drop (ADR-023): nothing reads it.
    new = sorted(c for c in rows if money_named(c.split(".", 1)[1]) and c not in FLOAT_MONEY_TODAY
                 and c.split(".", 1)[0] in Base.metadata.tables)
    assert not new, f"money in a float column (migrate it to numeric): {new}"
