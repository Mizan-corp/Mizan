"""Private ERP catalog only. Not public projection, request intake or payment."""
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.base import get_db
from app.dependencies import require_perm
from app.framework.activation import require_module
from app.framework.loader import registry
import json
from app.platform.audit.models import AuditLog
from . import service
from .models import HelpdeskOffering
from .schemas import EnquiryStatus, OfferingCreate, OfferingArchive, OfferingUpdate, SellServices, UnsoldServices

router = APIRouter(prefix="/helpdesk", tags=["Help Desk"], dependencies=[Depends(require_module("helpdesk"))])

async def catalog_enabled(db: AsyncSession = Depends(get_db),
                          _=Depends(require_perm("helpdesk:view", "helpdesk:manage"))):
    values = (await registry.get_settings(db, "helpdesk"))["values"]
    if values.get("service_catalog") is not True:
        raise HTTPException(409, "Service catalog is disabled. Existing records are preserved.")


def audit(db, user, row, action, details):
    # Use the actual declared audit schema. Shared service currently targets old columns.
    db.add(AuditLog(tenant_id=user.tenant_id, action_type=action, entity_type="helpdesk_offering",
                    entity_id=row.id, user_id=user.id, user_name=user.full_name,
                    details=json.dumps(details)))


def project(row):
    return {"id": str(row.id), "name": row.name, "name_en": row.name_en or "",
            "description": row.description, "description_en": row.description_en or "",
            "starting_amount": str(row.starting_amount), "currency": row.currency,
            "price_kind": row.price_kind, "icon": row.icon, "is_active": row.is_active}

@router.get("/offerings", dependencies=[Depends(catalog_enabled)])
async def list_offerings(db: AsyncSession = Depends(get_db), user=Depends(require_perm("helpdesk:view"))):
    rows = (await db.execute(select(HelpdeskOffering).where(HelpdeskOffering.tenant_id == user.tenant_id)
                            .order_by(HelpdeskOffering.created_at.desc()).limit(200))).scalars().all()
    return {"items": [project(row) for row in rows], "limit": 200}

@router.post("/offerings", status_code=201, dependencies=[Depends(catalog_enabled)])
async def create_offering(payload: OfferingCreate, db: AsyncSession = Depends(get_db),
                          user=Depends(require_perm("helpdesk:manage"))):
    if not user.tenant_id:
        raise HTTPException(403, "Workspace required")
    row = HelpdeskOffering(tenant_id=user.tenant_id, **payload.model_dump())
    db.add(row)
    await db.flush()
    result = project(row)
    audit(db, user, row, "create", {"price_kind": row.price_kind, "currency": row.currency})
    await service.told(db, row, user)
    await db.commit()
    return result


@router.get("/offerings/unsold", response_model=UnsoldServices, dependencies=[Depends(catalog_enabled), Depends(require_perm("inventory"))])
async def list_unsold(db: AsyncSession = Depends(get_db), user=Depends(require_perm("helpdesk:manage"))):
    """The services the till doesn't sell yet, and for each what there may be the same one written twice."""
    return {"items": await service.unsold(db)}


@router.post("/offerings/sell", response_model=UnsoldServices, dependencies=[Depends(catalog_enabled), Depends(require_perm("inventory"))])
async def sell_offerings(payload: SellServices, db: AsyncSession = Depends(get_db), user=Depends(require_perm("helpdesk:manage"))):
    """Put these services on sale, as the items said to be them or as new ones. All of them or none; answers with what is left."""
    said = {one.id: one.same_as for one in payload.services}
    rows = (await db.execute(select(HelpdeskOffering).where(HelpdeskOffering.tenant_id == user.tenant_id, HelpdeskOffering.id.in_(said))
                             .order_by(HelpdeskOffering.id).with_for_update())).scalars().all()
    if len(rows) < len(said):
        raise HTTPException(404, "Service not found")
    for row in rows:
        await service.told(db, row, user, answered=True, same_as=said[row.id])
    await db.commit()
    return {"items": await service.unsold(db)}

@router.patch("/offerings/{offering_id}/archive", dependencies=[Depends(catalog_enabled)])
async def archive_offering(offering_id: UUID, payload: OfferingArchive,
                           db: AsyncSession = Depends(get_db), user=Depends(require_perm("helpdesk:manage"))):
    row = (await db.execute(select(HelpdeskOffering).where(HelpdeskOffering.id == offering_id,
                           HelpdeskOffering.tenant_id == user.tenant_id).with_for_update())).scalar_one_or_none()
    if row is None:
        raise HTTPException(404, "Service not found")
    before = row.is_active
    row.is_active = payload.is_active
    result = project(row)
    audit(db, user, row, "archive" if not row.is_active else "restore",
          {"is_active": {"before": before, "after": row.is_active}})
    await service.told(db, row, user)
    await db.commit()
    return result

@router.patch('/offerings/{offering_id}',dependencies=[Depends(catalog_enabled)])
async def update_offering(offering_id: UUID,payload: OfferingUpdate,
        db: AsyncSession=Depends(get_db),user=Depends(require_perm('helpdesk:manage'))):
    row=(await db.execute(select(HelpdeskOffering).where(HelpdeskOffering.id==offering_id,
        HelpdeskOffering.tenant_id==user.tenant_id).with_for_update())).scalar_one_or_none()
    if row is None:raise HTTPException(404,'Service not found')
    # name_en reads as "" in the projection, so a legacy NULL row must compare equal to it
    # or every edit of an offering created before the column would fail the 409 guard.
    before={key:(getattr(row,key) or '') if key in ('name_en','description_en') else getattr(row,key)
            for key in ['name','name_en','description','description_en','starting_amount','currency','price_kind','icon']}
    desired=payload.values.model_dump()
    if before==desired:return project(row)
    if before!=payload.expected.model_dump():raise HTTPException(409,'Service changed; reload before editing')
    for key,value in desired.items():setattr(row,key,value)
    audit(db,user,row,'update',{'changed_fields':[key for key in desired if before[key]!=desired[key]],
        'price_kind':row.price_kind,'currency':row.currency})
    await service.told(db,row,user)
    await db.commit()
    return project(row)


@router.get("/enquiries")
async def list_enquiries(db: AsyncSession = Depends(get_db), user=Depends(require_perm("helpdesk:view"))):
    """Website enquiries as work intake: read-only, newest first.

    Status is changed by a person through PATCH /enquiries/{id}/status. The
    module never invents a booking, dispatch or invoicing state for it.
    """
    from .enquiries import offering_names, project as project_enquiry
    from .models import HelpdeskEnquiry
    rows = (await db.execute(select(HelpdeskEnquiry)
            .where(HelpdeskEnquiry.tenant_id == user.tenant_id)
            .order_by(HelpdeskEnquiry.created_at.desc(), HelpdeskEnquiry.id)
            .limit(201))).scalars().all()
    truncated = len(rows) > 200
    rows = rows[:200]
    names = await offering_names(db, user.tenant_id, rows)
    items = []
    for row in rows:
        item = project_enquiry(row)
        item["service_names"] = names.get(item["service_id"] or "")
        items.append(item)
    return {"items": items, "limit": 200, "truncated": truncated, "read_only": True}


@router.patch("/enquiries/{enquiry_id}/status")
async def set_enquiry_status(enquiry_id: UUID, body: EnquiryStatus, db: AsyncSession = Depends(get_db),
                             user=Depends(require_perm("helpdesk:manage"))):
    """Record that an enquiry was contacted or closed.

    A person did this, so who and when go to the audit log. It never creates a
    booking, work order or invoice. A repeat of the current status changes and
    logs nothing.
    """
    from .enquiries import TransitionRefused, apply_transition, project as project_enquiry
    from .models import HelpdeskEnquiry
    row = (await db.execute(select(HelpdeskEnquiry)
           .where(HelpdeskEnquiry.id == enquiry_id, HelpdeskEnquiry.tenant_id == user.tenant_id)
           .with_for_update())).scalars().first()
    if row is None:
        raise HTTPException(404, "Enquiry not found")
    try:
        previous = apply_transition(row, body.status)
    except TransitionRefused:
        raise HTTPException(409, f"An enquiry that is {row.status} cannot be set to {body.status}.")
    if previous is not None:
        db.add(AuditLog(tenant_id=user.tenant_id, action_type="status", entity_type="helpdesk_enquiry",
                        entity_id=row.id, user_id=user.id, user_name=user.full_name,
                        details=json.dumps({"reference": row.reference, "from": previous, "to": row.status})))
        await db.commit()
    return project_enquiry(row)
