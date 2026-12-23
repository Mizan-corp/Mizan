"""Inventory: importing products from Excel or CSV (ADR-019): /products/import/{template,preview,run}."""
from app.activities.general.modules.inventory.services.importing import ProductImporter
from app.platform.imports.routes import import_router

router = import_router("/products/import", ProductImporter, "inventory", "products")
