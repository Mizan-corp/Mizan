"""Data migrations of the till and its shifts (app/db/migrate.py runs them, across every workspace)."""
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.notifications.write import notify_people

OWN_SHIFT_NOTICE = "own_shift_roles"


async def tell_changed_roles(db: AsyncSession) -> None:
    """The standard reception role now opens and closes its own shift (`shifts:own`). A role the shop made or
    changed for its desk stays as it is, and whoever manages its users is told, once."""
    shops = (await db.execute(text("""
        SELECT r.tenant_id, array_agg(DISTINCT r.name) AS names, array_agg(DISTINCT COALESCE(r.name_en, r.name)) AS names_en FROM sys_roles r
        WHERE r.tenant_id IS NOT NULL AND (r.code LIKE 'receptionist-%' OR r.grants ? 'repairs:manage')
          AND NOT r.grants ?| CAST(:has AS text[])
          AND EXISTS (SELECT 1 FROM user_role_assignments a JOIN users u ON u.id = a.user_id WHERE a.role_id = r.id AND a.is_active AND u.is_active)
          AND NOT EXISTS (SELECT 1 FROM notifications n WHERE n.tenant_id = r.tenant_id AND n.type = :type)
        GROUP BY r.tenant_id"""), {"has": ["shifts", "shifts:own"], "type": OWN_SHIFT_NOTICE})).all()
    for shop in shops:
        await notify_people(
            db, "users", tenant_id=shop.tenant_id, type=OWN_SHIFT_NOTICE, link="/settings/staff",
            title=("اللي بيستلم فلوس محتاج وردية باسمه", "Whoever takes money needs a shift of their own"),
            body=(f"موظف الاستقبال بقى يقدر يفتح ويقفل ورديته بنفسه. الأدوار اللي عدّلتها سيبناها زي ما هي: {'، '.join(shop.names)}. "
                  "لو أصحابها بيستلموا فلوس، ادّيهم صلاحية «يفتح ورديته ويقفلها بس، من غير حركات الدرج».",
                  f"Receptionists can now open and close their own shift. The roles you changed stay as they were: {', '.join(shop.names_en)}. "
                  "If those people take money, give them “Only open and close their own shift, no other drawer movements”."))
