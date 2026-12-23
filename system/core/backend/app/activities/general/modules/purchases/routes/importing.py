"""Purchases: importing suppliers from Excel or CSV (ADR-019): /suppliers/import/{template,preview,run}."""
from app.activities.general.modules.purchases.importing import SupplierImporter
from app.platform.imports.routes import import_router

router = import_router("/suppliers/import", SupplierImporter, "purchases", "suppliers")
