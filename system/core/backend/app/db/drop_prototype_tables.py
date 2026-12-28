"""Drop the tables of the removed activity prototypes (ADR-023), never one with a row in it.

The code that wrote them left with v175. Production's 131 tables were empty then (27 Dec 2026), and the
operator takes a backup before this ships. It checks again, with the tables locked:

- in the cloud a row anywhere, or a count row-level security could hide, refuses: nothing is dropped,
  the migration isn't recorded, and the release stops before it moves traffic;
- on site (MIZAN_MODE desktop, lan) it never fails. A migration that raises there makes the updater put
  the old version back, on this update and every later one. It keeps the tables, writes why in the
  update log and counts as done: they are out of the app's reach and cost nothing.

It takes all of them or none. A database that never had one (a new install) passes over it.
"""
from __future__ import annotations

import logging

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger("mizan.migrations")

TABLES = (
    "agency_capacity_members", "agency_projects", "agency_retainers", "agency_translation_orders",
    "agr_chemical_spray_logs", "agr_crop_seasons", "agr_farm_plots", "agr_harvest_batches",
    "agr_livestock_animals", "bnk_accounts", "bnk_compliance_alerts", "bnk_loan_applications",
    "bnk_transactions", "consulting_engagements", "consulting_statutory_deadlines", "consulting_timesheets",
    "cst_boq_items", "cst_change_orders", "cst_heavy_machinery_logs", "cst_ipc_certificates",
    "cst_letters_of_guarantee", "cst_projects", "ecom_abandoned_carts", "ecom_channel_stores",
    "ecom_cod_reconciliations", "ecom_order_fulfillments", "ecom_return_requests", "eng_hse_incidents",
    "eng_permits_to_work", "eng_power_assets", "eng_ppa_billings", "eng_telemetry_logs",
    "ent_concession_orders", "ent_event_sessions", "ent_gaming_cards", "ent_tickets", "fod_batch_orders",
    "fod_haccp_logs", "fod_qa_lab_samples", "fod_recipe_ingredients", "fod_recipes",
    "fod_traceability_recalls", "fsm_equipment_assets", "fsm_technicians", "fsm_van_inventory",
    "fsm_work_orders", "gov_beneficiary_aids", "gov_budget_commitments", "gov_funds", "gov_public_tenders",
    "gym_access_logs", "gym_body_assessments", "gym_group_classes", "gym_memberships", "gym_pt_packages",
    "helpdesk_execution_revisions", "hotel_banquet_events", "hotel_folio_items", "hotel_housekeeping_tasks",
    "hotel_night_audits", "hotel_reservations", "hotel_rooms", "ins_claims", "ins_policies",
    "ins_reinsurance_treaties", "ins_surveys", "law_cases", "law_conflict_checks", "law_hearings",
    "law_time_entries", "law_trust_transactions", "logistics_cargo_claims", "logistics_consignments",
    "logistics_drivers", "logistics_fuel_logs", "logistics_route_trips", "logistics_vehicles",
    "mfg_bom_items", "mfg_boms", "mfg_oee_logs", "mfg_production_orders", "mfg_quality_inspections",
    "mfg_routing_operations", "mfg_work_centers", "oil_daily_productions", "oil_drilling_reports",
    "oil_jv_cash_calls", "oil_tank_farms", "oil_wells", "phm_cip_logs", "phm_deviations_capa",
    "phm_electronic_batch_records", "phm_master_formulas", "phm_qp_releases", "phm_stability_studies",
    "prn_finishing_logs", "prn_imposition_plans", "prn_ink_formulas", "prn_job_dockets",
    "prn_press_machines", "rec_lease_contracts", "rec_maintenance_tickets", "rec_pdc_cheques",
    "rec_properties", "rec_units", "salon_appointments", "salon_beauty_formulas", "salon_services",
    "salon_stylists", "school_academic_terms", "school_attendance", "school_grade_records",
    "school_payments", "school_students", "travel_bookings", "travel_packages", "travel_passengers",
    "travel_visas", "wholesale_credit_exposures", "wholesale_distributor_rebates",
    "wholesale_drop_shipments", "wholesale_landed_costs", "wholesale_packaging_hierarchy",
    "wholesale_price_lists", "wholesale_tiered_prices", "wms_billing_invoices", "wms_bin_locations",
    "wms_client_accounts", "wms_cross_dock_orders", "wms_inbound_receipts", "wms_picking_waves",
)


class Refused(RuntimeError):
    """The tables can't be dropped safely; the message says why."""


async def _drop(db: AsyncSession) -> int:
    present = (await db.execute(text(
        "SELECT t FROM unnest(CAST(:names AS text[])) AS t WHERE to_regclass('public.' || t) IS NOT NULL ORDER BY 1"),
        {"names": list(TABLES)})).scalars().all()
    if not present:
        return 0
    names = ", ".join(f'public."{t}"' for t in present)
    await db.execute(text(f"LOCK TABLE {names} IN ACCESS EXCLUSIVE MODE"))
    hidden = (await db.execute(text(
        "SELECT t FROM unnest(CAST(:names AS text[])) AS t WHERE row_security_active('public.' || t) ORDER BY 1"),
        {"names": present})).scalars().all()
    if hidden:
        raise Refused(f"row-level security applies to this login, so its counts can't be trusted ({', '.join(hidden[:5])}…)")
    counts = (await db.execute(text(
        " UNION ALL ".join(f"SELECT '{t}' AS t, count(*) AS n FROM public.\"{t}\"" for t in present)))).all()
    filled = [f"{t} ({n})" for t, n in counts if n]
    if filled:
        raise Refused(f"these still hold rows: {', '.join(filled)}")
    await db.execute(text(f"DROP TABLE {names}"))  # no CASCADE: something that depends on one refuses too
    await db.execute(text("DROP FUNCTION IF EXISTS helpdesk_actuals_append_only()"))
    return len(present)


async def migrate(db: AsyncSession) -> None:
    from app.core.config import settings

    on_site = settings.MIZAN_MODE in ("desktop", "lan")
    try:
        async with db.begin_nested():
            dropped = await _drop(db)
    except (Refused, DBAPIError) as e:
        why = str(e) if isinstance(e, Refused) else str(e.orig)
        if not on_site:
            raise Refused(f"prototype tables not dropped: {why}. Nothing was changed.") from e
        from app.onprem.state import log_update

        log_update(f"Kept the tables of removed modules (nothing to do, the app doesn't use them): {why}")
        return
    logger.info("prototype tables dropped: %s", dropped)
