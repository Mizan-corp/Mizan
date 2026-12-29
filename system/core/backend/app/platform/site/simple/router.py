"""The Simple Studio's site endpoints (ADR-017 D4, D5): state, build preview, build and publish.

`GET /site/simple/state` always answers (it carries `enabled`, which the Studio entry uses to
pick its mode). While the workspace is not in SIMPLE_STUDIO_WORKSPACES every other endpoint
answers 404.
"""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_db
from app.dependencies import require_perm
from app.platform.auth.models.user import User

from . import contact_phone, menu
from . import publish as publisher
from . import search, sections
from . import service
from . import titles
from . import translate
from .schemas import BuildIn, PublishIn

router = APIRouter(prefix="/site/simple", tags=["Site Simple Studio"])


async def require_enabled(db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("site.design"))) -> User:
    from app.platform.site.simple_flag import simple_studio_enabled
    # The server setting or the workspace's own opt-in (ADR-017 D6).
    if not await simple_studio_enabled(db):
        raise HTTPException(404, "غير متاح")
    return user


@router.get("/state")
async def state(db: AsyncSession = Depends(get_db), user: User = Depends(require_perm("site.design"))):
    return await service.get_state(db, user)


@router.post("/build/preview")
async def build_preview(data: BuildIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_enabled)):
    """What a build would write, written nowhere."""
    return await service.preview(db, data, user)


@router.post("/build")
async def build(data: BuildIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_enabled)):
    """Every page as a draft, the header, footer and colours, and the product and service
    records, in one transaction. Nothing becomes public: publishing stays the owner's step."""
    return await service.build(db, data, user)


@router.get("/publish")
async def publish_state(db: AsyncSession = Depends(get_db), user: User = Depends(require_enabled)):
    """What one press of «انشر» would publish, and the plain checklist before it."""
    return await publisher.publish_view(db, user)


@router.post("/publish")
async def publish(data: PublishIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_enabled)):
    """Every page with unpublished changes, published and made public in one transaction:
    all of them, or none and the live site unchanged."""
    try:
        return await publisher.publish_all(db, data, user)
    except publisher.PublishFailed as exc:
        return JSONResponse(status_code=exc.status, content=exc.body())


@router.get("/menu")
async def get_menu(db: AsyncSession = Depends(get_db), user: User = Depends(require_enabled)):
    """The menu, the category bar and the page bottom the Simple Studio edits (Phase 3): the
    draft on a live site, the settings themselves otherwise."""
    return await menu.get_menu(db)


@router.put("/menu")
async def put_menu(data: menu.MenuIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_enabled)):
    return await menu.put_menu(db, data, user)


@router.put("/shop")
async def put_shop(data: menu.ShopIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_enabled)):
    """«المحل»: the shop's name per language and its logo, in the header (a draft on a live site)."""
    return await menu.put_shop(db, data, user)


@router.post("/menu/discard")
async def discard_menu(db: AsyncSession = Depends(get_db), user: User = Depends(require_enabled)):
    """Back to the menu visitors have now."""
    return await menu.discard(db, user)


@router.post("/title-bands")
async def title_bands(data: titles.TitleBandsIn, db: AsyncSession = Depends(get_db),
                      user: User = Depends(require_enabled)):
    """ADR-020: pages that open with a title card get the title band in their drafts."""
    return await titles.title_bands(db, data, user)


@router.post("/home-title")
async def drop_home_title(data: titles.HomeTitleIn, db: AsyncSession = Depends(get_db),
                          user: User = Depends(require_enabled)):
    """«احذف العنوان المكرر» on the home page: its title card leaves the draft. Answers the checklist."""
    return await titles.drop_home_title(db, data, user)


@router.post("/services")
async def show_services(data: service.ShowServicesIn, db: AsyncSession = Depends(get_db),
                        user: User = Depends(require_enabled)) -> dict:
    """«اعرض خدماتي»: every active service on the site, for a site built before they were added.
    Answers the checklist; visitors see them from the next «انشر»."""
    return await service.show_services(db, data, user)


@router.post("/services/off", response_model=service.ServicesShown)
async def hide_services(data: service.HideServicesIn, db: AsyncSession = Depends(get_db),
                        user: User = Depends(require_enabled)):
    """«مش عايز أعرضها»: the site goes out without the services. The screen then asks for its checklist again."""
    return await service.hide_services(db, data, user)


@router.post("/services/menu", response_model=service.ServicesShown)
async def services_in_menu(data: service.ServicesInMenuIn, db: AsyncSession = Depends(get_db),
                           user: User = Depends(require_enabled)):
    """«شيلها من القائمة» and «رجّعها»: the services page's links, not the page."""
    return await service.services_in_menu(db, data, user)


@router.post("/contact-phone")
async def add_contact_phone(data: contact_phone.ContactPhoneIn, db: AsyncSession = Depends(get_db),
                            user: User = Depends(require_enabled)):
    """«ضيف خانة الموبايل»: the phone field on in every contact form's draft. Answers the checklist."""
    return await contact_phone.add_phone(db, data, user)


@router.put("/google")
async def put_google(data: search.GoogleIn, db: AsyncSession = Depends(get_db),
                     user: User = Depends(require_enabled)):
    """«يظهر في جوجل» from the publish list: a draft on a live site, like the menu. Answers the checklist."""
    return await search.put_google(db, data, user)


@router.get("/translations")
async def get_translations(db: AsyncSession = Depends(get_db), user: User = Depends(require_enabled)):
    """Every text written in one site language only, with its other-language box."""
    return await translate.get_translations(db)


@router.put("/translations")
async def put_translations(data: translate.TranslationsIn, db: AsyncSession = Depends(get_db),
                           user: User = Depends(require_enabled)):
    return await translate.put_translations(db, data, user)


@router.get("/sections")
async def sections_gallery(db: AsyncSession = Depends(get_db), user: User = Depends(require_enabled)):
    """«+ أضف قسم»: the kinds this workspace can add and the shop's data their previews draw."""
    return await sections.gallery(db)


@router.post("/sections/{kind}")
async def add_section(kind: str, data: sections.SectionIn, db: AsyncSession = Depends(get_db), user: User = Depends(require_enabled)):
    """One ready section, built like the kit's and checked inside its page. Writes nothing."""
    return await sections.add(db, kind, data)


# «النهارده في موقعك»: orders, service requests, messages and tracking lookups (ADR-017 A1).
from .today import router as today_router  # noqa: E402
router.include_router(today_router)
