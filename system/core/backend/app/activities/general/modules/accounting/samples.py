"""Accounting: when the books were opened on the sample balances, one entry takes them out as the samples
go, against the same equity account, for framework/samples.py. No old entry is touched."""
from __future__ import annotations

import uuid
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.accounting.services import opening, posting
from app.framework.samples import Plan, Samples

MEMO = "مسح البيانات التجريبية"
MONTH_CLOSED = "الشهر الحالي مقفول في المحاسبة، ومسح البيانات التجريبية بيسجّل قيد فيه. افتح الشهر من شاشة المحاسبة وجرّب تاني."
MONTH_CLOSED_EN = ("This month is closed in Accounting, and removing the sample data posts an entry in it. "
                   "Reopen the month in Accounting, then try again.")


async def plan(db: AsyncSession, tid: uuid.UUID, p: Plan) -> bool:
    """Whether the books hold the sample balances."""
    opened = (await posting.active_source(db, tid, opening.SOURCE, "opening", opening.SOURCE))[0] is not None
    if opened and await posting.period_closed(db, tid, posting.today()):
        p.blocked, p.blocked_en = MONTH_CLOSED, MONTH_CLOSED_EN
    return opened


@asynccontextmanager
async def around(db: AsyncSession, tid: uuid.UUID, p: Plan, opened: bool, user):
    if not opened:
        yield
        return
    # What ledger and screens already differ by stays for the owner to see, except where it is about the
    # samples: their stock, and the balances of the sample customers and suppliers.
    parties = p.samples["customers"] | p.samples["suppliers"]
    apart = [i for i in (await opening.plan(db, tid, posting.today()))["lines"]
             if i["section"] not in ("inventory", "equity") and i["party_id"] not in parties]
    yield
    await opening.follow(db, tid, apart, MEMO, user.id)


SAMPLES = Samples(
    passive=("acc_entries", "acc_lines"),  # they repeat the documents and the balances, and those are looked at
    pointers=(("acc_draft_lines", "party_id", ("customers", "suppliers")),),  # an entry written by hand on one
    plan=plan, around=around,
)
