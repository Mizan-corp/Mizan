"""What auth records in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import Action

AUDITED = {
    "user.sign_in": Action("سجّل دخول", "Signed in"),
    "user.sign_in_failed": Action("محاولة دخول فشلت", "Failed sign-in"),
    "user.create": Action("أضاف مستخدم", "Added a user"),
    "user.update": Action("عدّل بيانات مستخدم", "Changed a user"),
    "user.stop": Action("أوقف مستخدم", "Stopped a user"),
    "user.let_back_in": Action("رجّع دخول مستخدم", "Let a user back in"),
    "user.reset_password": Action("غيّر كلمة مرور مستخدم", "Reset a user's password"),
    "user.change_password": Action("غيّر كلمة مروره", "Changed their own password"),
    "user.change_work": Action("غيّر شغل موظف وصلاحياته", "Changed what a staff member does"),
    "user.set_branches": Action("حدّد فروع مستخدم", "Set a user's branches"),
}
