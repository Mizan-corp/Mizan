"""What permissions records in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import Action

AUDITED = {
    "user.permissions": Action("غيّر صلاحيات مستخدم", "Changed a user's permissions"),
    "user.assign_roles": Action("غيّر أدوار مستخدم", "Changed a user's roles"),
    "user.position": Action("غيّر المسمى الوظيفي لمستخدم", "Changed a user's job title"),
    "user.switch_role": Action("بدّل الدور اللي شغال بيه", "Switched the role they work in"),
    "role.create": Action("أضاف دور", "Added a role"),
    "role.update": Action("عدّل دور", "Changed a role"),
    "role.delete": Action("حذف دور", "Deleted a role"),
}
