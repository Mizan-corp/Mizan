"""Contacts: API routes. Each area is in routes/; URLs are unchanged from before ADR-006."""
from fastapi import APIRouter

from app.activities.general.modules.contacts.routes import export, importing, parties

router = APIRouter()
router.include_router(export.router)  # before an address with an id
# Before parties: /customers/import/... must not be read as /customers/{cid}/...
router.include_router(importing.router)
router.include_router(parties.router)
