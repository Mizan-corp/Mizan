"""Pharmacy & Medication Dispensing: request and response schemas (Pydantic). Routes accept and return these, never
models."""
from datetime import datetime

from pydantic import BaseModel


class UsedNumber(BaseModel):
    """The prescription that had a number before. One dispensed in the clinic has no invoice."""
    invoice_number: str | None
    at: datetime
