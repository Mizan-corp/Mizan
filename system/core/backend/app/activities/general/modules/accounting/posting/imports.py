"""The ledger's side of undoing an Excel import (ADR-019, «تراجع عن الاستيراد»).

- `import.undo_check`: refused while the ledger's opening entry in force was posted after the
  import: it took the imported stock and balances in (opening.py), and removing them would leave
  the books holding what the screens no longer have. Reverse the opening entry first.
- `import.undoing`: the entries the import's opening stock and balances posted are reversed
  (posting.reverse: the same lines swapped, dated today), so the books return to where they were;
  never a loss or a write-off. Documents that posted nothing (before the books started) reverse
  nothing.
"""
from app.activities.general.modules.accounting.posting.common import tenant_of
from app.activities.general.modules.accounting.services.posting import active_source, reverse_source
from app.core.exceptions import ConflictError

OPENING_AFTER = ("القيد الافتتاحي للحسابات اتعمل بعد الاستيراد ده وفيه أرصدته — "
                 "اعكس القيد الافتتاحي الأول من شاشة الحسابات، وبعدين اتراجع عن الاستيراد")


async def on_import_undo_check(db, *, since, **_) -> None:
    tid = tenant_of()
    entry, _ = await active_source(db, tid, "opening", "opening", "opening")
    if entry is not None and entry.created_at is not None and since is not None and entry.created_at > since:
        raise ConflictError(OPENING_AFTER)


async def on_import_undoing(db, *, entries, user_id=None, **_) -> None:
    tid = tenant_of()
    for source_type, source_id, event in entries:
        await reverse_source(db, tid, source_type, source_id, event, user_id=user_id,
                             memo="تراجع عن استيراد من ملف")
