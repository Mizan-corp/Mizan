"""The messages of a request for goods; each opens the request. Who may approve it hears that it arrived; whoever
asked hears that it was refused, and why, or approved with less; who prepares an approved one hears that it ended.
Callers commit."""
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.activities.general.modules.inventory.transfers.messages import who_holds
from app.framework.settings import counted
from app.platform.archive.models import ArchivedDocument
from app.platform.notifications.write import Words, add_notification, count, isolated
from app.platform.tenancy.context import bound_tenant_id

NEW, REFUSED, LOWERED, ENDED = "request_new", "request_refused", "request_lowered", "request_cancelled"


def _tell(db: AsyncSession, doc: ArchivedDocument, to: list[uuid.UUID], *, title: Words, body: Words, **more) -> None:
    for user_id in to:
        add_notification(db, tenant_id=bound_tenant_id(), user_id=user_id, title=title, body=body, data={"request": str(doc.id)},
                         link=f"/inventory/transfers/requests/{doc.id}", **more)


def _asker(doc: ArchivedDocument, user) -> list[uuid.UUID]:
    return [uuid.UUID(str(doc.created_by))] if doc.created_by and doc.created_by != user.id else []


async def arrived(db: AsyncSession, doc: ArchivedDocument, user, source: uuid.UUID, permission: str) -> None:
    """To everyone who may approve it: put on the branch it asks, or reaching every branch."""
    there, bosses = await who_holds(db, source, user, permission)
    meta, who = doc.metadata_, isolated(user.full_name)
    n, frm, to = len(meta["items"]), isolated(meta["from"]), isolated(meta["to"])
    _tell(db, doc, list(dict.fromkeys(there + bosses)), type=NEW,
          title=(f"{to} طالب بضاعة من {frm}", f"{to} is asking {frm} for goods"),
          body=(f"{who} طلب {counted(n, 'صنف واحد', 'صنفين', 'أصناف', 'صنف')}، ومستني موافقتك.",
                f"{who} asked for {count(n, 'product')} and is waiting for your approval."))


async def ended(db: AsyncSession, doc: ArchivedDocument, user, source: uuid.UUID, permission: str) -> None:
    """An approved request ended before it was sent: to who prepares it in that branch; when nobody works there, to
    who reaches every branch."""
    there, bosses = await who_holds(db, source, user, permission)
    number, who, to = isolated(doc.doc_number), isolated(user.full_name), isolated(doc.metadata_["to"])
    asker = _asker(doc, user)  # told of a refusal in words of its own
    _tell(db, doc, [p for p in there or bosses if p not in asker], type=ENDED, severity="warning",
          title=(f"الطلب {number} اتلغى، ما تجهّزهوش", f"Request {number} was cancelled, don’t prepare it"),
          body=(f"{who} لغى طلب {to}.", f"{who} cancelled the request from {to}."))


def refused(db: AsyncSession, doc: ArchivedDocument, user, reason: str) -> None:
    number, said = isolated(doc.doc_number), isolated(reason)
    _tell(db, doc, _asker(doc, user), type=REFUSED, severity="warning", title=(f"طلبك {number} اترفض", f"Your request {number} was refused"), body=(said, said))


def lowered(db: AsyncSession, doc: ArchivedDocument, user, products: int) -> None:
    number, who = isolated(doc.doc_number), isolated(user.full_name)
    _tell(db, doc, _asker(doc, user), type=LOWERED,
          title=(f"طلبك {number} اتوافق عليه بكميات أقل", f"Your request {number} was approved with less"),
          body=(f"{who} قلّل {counted(products, 'صنف واحد', 'صنفين', 'أصناف', 'صنف')}.", f"{who} lowered {count(products, 'product')}."))
