"""The ledger's side of an Excel import and of undoing it (ADR-019, «تراجع عن الاستيراد»).

- `import.saving`, around either: their entries are made as they go and written together at the end. An import takes
  a minute or two, and every sale of the shop would wait for the entries' numbers until it is over. The accounts of a
  shop that has none yet are copied before it, and saved: the first row that posts would hold them the same way.
- `import.undo_check`: refused while the ledger's opening entry in force was posted after the
  import: it took the imported stock and balances in (opening.py), and removing them would leave
  the books holding what the screens no longer have. Reverse the opening entry first.
- `import.undoing`: the entries the import's opening stock and balances posted are reversed
  (posting.reverse: the same lines swapped, dated today), so the books return to where they were;
  never a loss or a write-off. Documents that posted nothing (before the books started) reverse
  nothing. Opening stock that had no cost, and took one later (`costed_later`), is in an entry it shares with everything
  else its product did without one: only what it put there comes out (posting/inventory.first_cost_shares).
"""
from contextlib import asynccontextmanager

from app.activities.general.modules.accounting.posting import inventory
from app.activities.general.modules.accounting.posting.common import role, tenant_of
from app.activities.general.modules.accounting.services.chart import ensure_chart
from app.activities.general.modules.accounting.services.posting import (Held, active_source, cr, dr, holding, post, reverse_source,
                                                                              today, write)
from app.core.exceptions import ConflictError
from app.db.base import AsyncSessionLocal
from app.platform.tenancy.context import bind_tenant

OPENING_AFTER = ("القيد الافتتاحي للحسابات اتعمل بعد الاستيراد ده وفيه أرصدته — "
                 "اعكس القيد الافتتاحي الأول من شاشة الحسابات، وبعدين اتراجع عن الاستيراد")


@asynccontextmanager
async def on_import_saving(db, **_):
    tid = tenant_of()
    async with AsyncSessionLocal() as own:
        await bind_tenant(own, tid)
        await ensure_chart(own, tid, complete=True)
        await own.commit()
    with holding(Held()) as held:
        yield held
        await write(db, tid, held)


async def on_import_undo_check(db, *, since, **_) -> None:
    tid = tenant_of()
    entry, _ = await active_source(db, tid, "opening", "opening", "opening")
    if entry is not None and entry.created_at is not None and since is not None and entry.created_at > since:
        raise ConflictError(OPENING_AFTER)


async def on_import_undoing(db, *, entries, costed_later=(), file_name="", user_id=None, **_) -> None:
    tid = tenant_of()
    memo = "تراجع عن استيراد من ملف" + (f" «{file_name}»" if file_name else "")
    for source_type, source_id, event in entries:
        await reverse_source(db, tid, source_type, source_id, event, user_id=user_id, memo=memo)
    for mv in await inventory.first_cost_shares(db, tid, [m.id for m in costed_later]) if costed_later else []:
        if mv.opened:  # before the opening entry, the shared one didn't take in what is on hand
            await post(db, tid, "stock_movement", mv.id, "cost_undone", today(),
                       [dr(await role(db, tid, "opening_equity"), mv.value), cr(await role(db, tid, "inventory"), mv.value)],
                       memo=memo, warehouse_id=mv.warehouse_id, user_id=user_id)
