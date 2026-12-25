"""Money is never a float (SYSTEM-REVIEW R8, docs/MODULE_STANDARD.md): a column whose name says
money (a price, an amount, a total, a fee, a cost, a balance, …) is `Numeric`, never `Float`.

Checked twice: on the models every service registers (no database), and on the migrated database
(tables that only migrations create, such as site_carts, are covered there). The activity
prototypes that still keep money in floats are listed in FLOAT_MONEY_TODAY; the list only shrinks:
a column that is fixed must leave it (the stale-entry test fails until it does), and nothing new may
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

# Float money as on master at d4422aeb once E1-01 fixed the website orders: activity prototypes and
# platform billing (tenant_billing_invoices). Only shrinks.
FLOAT_MONEY_TODAY = frozenset({
    "agency_translation_orders.total_amount",
    "bnk_accounts.available_balance_egp",
    "bnk_accounts.hold_amount_egp",
    "bnk_accounts.ledger_balance_egp",
    "bnk_compliance_alerts.transaction_amount_egp",
    "bnk_loan_applications.monthly_installment_egp",
    "bnk_loan_applications.principal_amount_egp",
    "bnk_transactions.amount_egp",
    "bnk_transactions.balance_after_egp",
    "clinic_appointments.consultation_fee",
    "clinic_insurance_claims.approved_amount",
    "clinic_insurance_claims.claimed_amount",
    "clinic_invoices.insurance_amount",
    "clinic_invoices.paid_amount",
    "clinic_invoices.patient_amount",
    "clinic_invoices.total",
    "clinic_lab_orders.test_fee",
    "consulting_engagements.retainer_balance",
    "cst_boq_items.total_budget_egp",
    "cst_change_orders.approved_amount_egp",
    "cst_change_orders.requested_amount_egp",
    "cst_ipc_certificates.advance_recovery_egp",
    "cst_ipc_certificates.gross_amount_egp",
    "cst_ipc_certificates.net_payable_egp",
    "cst_ipc_certificates.retention_deduction_egp",
    "cst_letters_of_guarantee.amount_egp",
    "cst_projects.contract_value_egp",
    "cst_projects.total_billed_egp",
    "cst_projects.total_collected_egp",
    "ecom_abandoned_carts.cart_total",
    "ecom_abandoned_carts.recovered_amount",
    "ecom_cod_reconciliations.courier_delivery_fees",
    "ecom_cod_reconciliations.net_remitted_amount",
    "ecom_cod_reconciliations.total_collected_cash",
    "ecom_order_fulfillments.total_amount",
    "ecom_return_requests.refund_amount",
    "eng_ppa_billings.curtailment_compensation_egp",
    "eng_ppa_billings.off_peak_tariff_egp_per_mwh",
    "eng_ppa_billings.peak_tariff_egp_per_mwh",
    "eng_ppa_billings.total_billed_egp",
    "ent_concession_orders.total_amount_egp",
    "ent_gaming_cards.credits_balance_egp",
    "ent_tickets.price_egp",
    "fsm_van_inventory.unit_price",
    "gov_beneficiary_aids.aid_value_egp",
    "gov_budget_commitments.encumbered_amount_egp",
    "gov_budget_commitments.requisition_amount_egp",
    "gov_funds.allocated_budget_egp",
    "gov_funds.remaining_budget_egp",
    "gov_funds.spent_amount_egp",
    "gov_public_tenders.bid_bond_amount_egp",
    "gov_public_tenders.estimated_budget_egp",
    "gym_memberships.paid_amount",
    "gym_memberships.price",
    "gym_pt_packages.price_per_session",
    "gym_pt_packages.total_price",
    "hotel_banquet_events.deposit_amount",
    "hotel_banquet_events.total_amount",
    "hotel_folio_items.net_amount",
    "hotel_folio_items.tax_amount",
    "hotel_folio_items.total_amount",
    "hotel_night_audits.fnb_revenue",
    "hotel_night_audits.room_revenue",
    "hotel_night_audits.total_revenue",
    "hotel_reservations.paid_amount",
    "hotel_reservations.total_charges",
    "ins_claims.approved_amount_egp",
    "ins_claims.estimated_loss_egp",
    "ins_policies.annual_premium_egp",
    "ins_policies.deductible_egp",
    "ins_policies.sum_insured_egp",
    "ins_reinsurance_treaties.retention_limit_egp",
    "ins_surveys.estimated_repair_egp",
    "law_cases.claim_amount",
    "law_time_entries.total_amount",
    "law_trust_transactions.amount",
    "law_trust_transactions.running_balance",
    "logistics_cargo_claims.claimed_amount",
    "logistics_cargo_claims.settled_amount",
    "logistics_consignments.accessorial_charges",
    "logistics_consignments.cod_amount",
    "logistics_consignments.freight_charges",
    "logistics_consignments.total_charges",
    "logistics_fuel_logs.cost_total",
    "logistics_route_trips.total_distance_km",
    "mfg_bom_items.unit_cost",
    "mfg_boms.total_standard_cost",
    "mfg_production_orders.actual_wip_cost",
    "oil_drilling_reports.daily_rig_cost_egp",
    "oil_jv_cash_calls.capital_expenditure_egp",
    "oil_jv_cash_calls.operating_expenditure_egp",
    "oil_jv_cash_calls.total_due_egp",
    "pharmacy_batches.purchase_cost",
    "pharmacy_drugs.unit_price",
    "pharmacy_prescriptions.patient_paid",
    "pharmacy_prescriptions.total_amount",
    "prn_job_dockets.total_cost_egp",
    "rec_lease_contracts.annual_rent_egp",
    "rec_lease_contracts.security_deposit_egp",
    "rec_maintenance_tickets.cost_egp",
    "rec_pdc_cheques.amount_egp",
    "rec_units.service_charge_sqm_egp",
    "restaurant_recipe_items.unit_cost",
    "restaurant_recipes.sale_price",
    "restaurant_tables.order_total",
    "restaurant_waste_logs.estimated_cost",
    "salon_appointments.price",
    "salon_services.base_price",
    "salon_services.consumable_cost",
    "salon_stylists.gross_revenue_generated",
    "school_payments.amount",
    "school_students.balance_due",
    "school_students.paid_tuition",
    "school_students.total_tuition",
    "tenant_billing_invoices.amount_egp",
    "travel_bookings.paid_amount",
    "travel_bookings.total_amount",
    "travel_packages.base_cost",
    "travel_packages.selling_price",
    "wholesale_distributor_rebates.achieved_sales_amount",
    "wholesale_distributor_rebates.rebate_amount",
    "wholesale_distributor_rebates.target_sales_amount",
    "wholesale_landed_costs.freight_charges",
    "wholesale_landed_costs.port_clearance_fees",
    "wholesale_landed_costs.total_landed_cost",
    "wholesale_tiered_prices.unit_price",
    "wms_billing_invoices.handling_in_charges",
    "wms_billing_invoices.handling_out_charges",
    "wms_billing_invoices.picking_charges",
    "wms_billing_invoices.storage_charges",
    "wms_billing_invoices.total_amount",
    "wms_client_accounts.pick_per_line_fee",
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

    from app.db.base import AsyncSessionLocal, engine

    async with AsyncSessionLocal() as s:
        rows = (await s.execute(text(
            "SELECT table_name || '.' || column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND data_type IN ('double precision', 'real')"))).scalars().all()
    await engine.dispose()
    new = sorted(c for c in rows if money_named(c.split(".", 1)[1]) and c not in FLOAT_MONEY_TODAY)
    assert not new, f"money in a float column (migrate it to numeric): {new}"
