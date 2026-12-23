"""Contacts: API routes. Each area is in routes/; URLs are unchanged from before ADR-006."""
from fastapi import APIRouter

from app.activities.general.modules.contacts.routes import importing, parties

router = APIRouter()
# Before parties: /customers/import/... must not be read as /customers/{cid}/...
router.include_router(importing.router)
router.include_router(parties.router)
