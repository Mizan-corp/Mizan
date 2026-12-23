"""Contacts: importing customers from Excel or CSV (ADR-019): /customers/import/{template,preview,run}."""
from app.activities.general.modules.contacts.importing import CustomerImporter
from app.platform.imports.routes import import_router

router = import_router("/customers/import", CustomerImporter, "customers", "parties")
