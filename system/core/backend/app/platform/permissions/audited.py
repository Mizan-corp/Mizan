"""What permissions record in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import PEOPLE, Action, Detail, Record
from app.platform.permissions.roles import ROLE_LABELS, ROLE_LABELS_EN


def _permissions() -> dict[str, tuple[str, str]]:
    from app.platform.permissions.access import declared_permissions

    return {p["id"]: (p["name"], p.get("name_en") or p["name"]) for p in declared_permissions()}


KIND = PEOPLE
_ROLES = {name: (name, ROLE_LABELS_EN[code]) for code, name in ROLE_LABELS.items()}  # the rows keep a role by its name
RECORDS = {"role": Record("sys_roles", saved=("name",), page="/settings/staff/roles", open_ar="افتح الأدوار", open_en="Open roles", needs=("users",))}
DETAILS = {
    "added": Detail("اتضاف", "Added", sign="+", words=_permissions),
    "removed": Detail("اتشال", "Taken away", sign="−", words=_permissions),
    "is_manager": Detail("مدير", "Manager"),
    "roles": Detail("الأدوار", "Roles", words=_ROLES),
    "role": Detail("الدور", "Role", words=_ROLES),
    "other_roles": Detail("أدوار تانية", "Other roles", words=_ROLES),
    "manager": Detail("مدير", "Manager"),
    "branches": Detail("الفروع", "Branches"),
    "position": Detail("المسمى الوظيفي", "Job title"),
    "name": Detail("الاسم", "Name"),
}
AUDITED = {
    "user.permissions": Action("صلاحيات[ {record}| مستخدم]", "[{record}’s|A user’s] permissions", shows="added|removed"),
    "user.assign_roles": Action("أدوار[ {record}| مستخدم]", "[{record}’s|A user’s] roles", shows="roles", changes=True),
    "user.position": Action("المسمى الوظيفي[ لـ {record}| لمستخدم]", "[{record}’s|A user’s] job title", shows="position", changes=True),
    "user.change_work": Action("تغيير شغل وصلاحيات[ {record}| موظف]", "Changed what [{record}|a staff member] does",
                               shows="role|added|removed|branches|position|manager|other_roles"),
    "user.give_every_branch": Action("إضافة كل الفروع[ لـ {record}| لموظف]", "Gave [{record}|a staff member] all branches"),
    "user.take_every_branch": Action("سحب كل الفروع[ من {record}| من موظف]", "Took all branches from [{record}|a staff member]"),
    "user.switch_role": Action("تبديل الدور اللي شغال بيه", "Switched the role they work in", routine=True),
    "role.create": Action("إضافة دور[ «{record}»]", "Added a role[ “{record}”]", shows="added"),
    "role.update": Action("تعديل دور[ «{record}»]", "Changed a role[ “{record}”]", shows="added|removed"),
    "role.delete": Action("حذف دور[ «{record}»]", "Deleted a role[ “{record}”]"),
}
