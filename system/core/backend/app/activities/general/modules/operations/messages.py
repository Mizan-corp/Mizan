"""What whoever asked another branch for goods is told of the answer: refused, with the reason, or approved with
less than was asked. It opens the request. Callers commit."""
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.framework.settings import counted
from app.platform.archive.models import ArchivedDocument
from app.platform.notifications.write import add_notification, count, isolated
from app.platform.tenancy.context import bound_tenant_id

REFUSED, LOWERED = "request_refused", "request_lowered"


def _tell(db: AsyncSession, doc: ArchivedDocument, user, **message) -> None:
    if doc.created_by and doc.created_by != user.id:
        add_notification(db, tenant_id=bound_tenant_id(), user_id=uuid.UUID(str(doc.created_by)), data={"request": str(doc.id)},
                         link=f"/inventory/transfers/requests/{doc.id}", **message)


def refused(db: AsyncSession, doc: ArchivedDocument, user, reason: str) -> None:
    number, said = isolated(doc.doc_number), isolated(reason)
    _tell(db, doc, user, type=REFUSED, severity="warning", title=(f"طلبك {number} اترفض", f"Your request {number} was refused"), body=(said, said))


def lowered(db: AsyncSession, doc: ArchivedDocument, user, products: int) -> None:
    number, who = isolated(doc.doc_number), isolated(user.full_name)
    _tell(db, doc, user, type=LOWERED,
          title=(f"طلبك {number} اتوافق عليه بكميات أقل", f"Your request {number} was approved with less"),
          body=(f"{who} قلّل {counted(products, 'صنف واحد', 'صنفين', 'أصناف', 'صنف')}.", f"{who} lowered {count(products, 'product')}."))
