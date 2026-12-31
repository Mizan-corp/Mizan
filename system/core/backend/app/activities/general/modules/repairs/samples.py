"""Repairs: the sample tickets (an electronics shop's), for framework/samples.py. One the team worked on stays: moved
or corrected (its row shows it), priced, answered or given a part (below), or billed (the sale names it)."""
from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.framework.samples import Samples, Table, ids_of


async def _worked_on(db: AsyncSession, tid: uuid.UUID, ids: set) -> set:
    """A price or a part always says who put it there, and an answer who took it or that it came from the site.
    A sample's say nobody."""
    return await ids_of(db, """
        SELECT ticket_id FROM repair_prices WHERE tenant_id = :t AND ticket_id = ANY(:ids)
           AND (user_id IS NOT NULL OR decided_by IS NOT NULL OR decided_via = 'site')
        UNION SELECT ticket_id FROM repair_parts WHERE tenant_id = :t AND ticket_id = ANY(:ids) AND user_id IS NOT NULL""", t=tid, ids=list(ids))


SAMPLES = Samples(
    tables=(Table("repair_tickets", column="ticket_id", headline=True, changed=_worked_on,
                  parts=(("repair_prices", "ticket_id"), ("repair_parts", "ticket_id"))),),
    pointers=(("sales", "from_record", ("repair_tickets",)),),
)
