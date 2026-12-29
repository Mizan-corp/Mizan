"""What signing in and the users page record in the audit trail (app/platform/audit/actions.py)."""
from app.platform.audit.actions import PEOPLE, Action, Detail, Record
from app.platform.permissions.roles import ROLE_LABELS, ROLE_LABELS_EN

KIND = PEOPLE
RECORDS = {"user": Record("users", "full_name", saved=("name",), page="/settings/staff/{id}", open_ar="افتح صفحته", open_en="Open their page", needs=("users",))}
DETAILS = {
    "full_name": Detail("الاسم", "Name"),
    "role": Detail("الدور", "Role", words={code: (name, ROLE_LABELS_EN[code]) for code, name in ROLE_LABELS.items()}),
    "times": Detail("عدد المرات", "Times", times=True),
    "warehouse_ids": Detail("الفروع", "Branches"),
    "default_warehouse_id": Detail("الفرع الأساسي", "Main branch"),
    "is_active": Detail("يقدر يدخل", "Can sign in"),
    "is_manager": Detail("مدير", "Manager"),
    "phone": Detail("التليفون", "Phone"),
    "email": Detail("الإيميل", "Email"),
}
AUDITED = {
    "user.sign_in": Action("تسجيل دخول", "Signed in", routine=True),
    "user.sign_in_failed": Action("[كلمة السر غلط على حساب {record}|محاولة دخول باسم مش موجود]",
                                  "[Wrong password for {record}|Tried to sign in with a name nobody has]", shows="times", unknown=True),
    "user.create": Action("إضافة مستخدم[: {record}]", "Added a user[: {record}]", shows="role"),
    "user.update": Action("تعديل بيانات مستخدم[: {record}]", "Changed a user[: {record}]", changes=True),
    "user.stop": Action("إيقاف دخول[ {record}| مستخدم]", "Stopped [{record}’s|a user’s] access"),
    "user.let_back_in": Action("رجوع دخول[ {record}| مستخدم]", "Gave [{record}|a user] access again"),
    "user.reset_password": Action("كلمة سر جديدة[ لـ {record}| لمستخدم]", "New password for [{record}|a user]"),
    "user.change_password": Action("تغيير كلمة السر بتاعته", "Changed their own password"),
    "user.set_branches": Action("تحديد فروع[ {record}| مستخدم]", "Set [{record}’s|a user’s] branches", shows="warehouse_ids", changes=True),
}
