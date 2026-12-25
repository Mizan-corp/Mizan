// Users › Permissions and Roles in English (E1-06b, sf7). Arabic first (the key), English beside it
// (lib/erpStrings). Permission, role and job-title names come from the server in both languages.
import { addErpStrings } from "@app/lib/erpStrings";

addErpStrings({
  "المستخدمون والصلاحيات": "Users and permissions",
  "مستخدم جديد": "New user",
  "جارٍ التحميل": "Loading",
  "لا يوجد مستخدمون": "No users yet",
  // The list
  "اسم المستخدم": "Username",
  "الاسم": "Name",
  "المسمى الوظيفي": "Job title",
  "الدور الحالي": "Current role",
  "الأدوار المسندة": "Assigned roles",
  "الحالة": "Status",
  "نشط": "Active",
  "موقوف": "Suspended",
  "الأدوار": "Roles",
  "الصلاحيات": "Permissions",
  "كلمة مرور المالك تُغيَّر من لوحة المالك": "The owner's password is changed in the owner panel",
  "كلمة مرور جديدة": "New password",
  "، ": ", ",
  // New user
  "اسم المستخدم *": "Username *",
  "الاسم الكامل *": "Full name *",
  "كلمة المرور *": "Password *",
  "الدور": "Role",
  "إنشاء المستخدم": "Create the user",
  // Permissions
  "صلاحيات — {name}": "Permissions — {name}",
  "صلاحيات الدور الذي يعمل به المستخدم الآن. إذا اختلفت عن دوره القياسي يُنشأ له دور خاص به بهذه الصلاحيات بالضبط.":
    "The permissions of the role the user acts as now. If they differ from their standard role, the user gets a role of their own with exactly these permissions.",
  "مُسندة من وحدات غير مثبتة": "Held from modules that aren't installed",
  "الدور يملك هذه الصلاحيات ووحداتها غير مثبتة في المنشأة. أزل علامة أي منها لسحبها.":
    "The role holds these, but their modules aren't installed in the workspace. Untick one to take it away.",
  "مدير (يعتمد المرتجعات والخصومات)": "Manager (approves returns and discounts)",
  "حفظ الصلاحيات": "Save permissions",
  // Roles
  "الأدوار — {name}": "Roles — {name}",
  "— بدون مسمى —": "— No job title —",
  "خاصة بنشاط المنشأة": "For the workspace's activity",
  "عامة": "General",
  "مسميات المنشأة": "The workspace's job titles",
  "المسمى يقترح الأدوار المناسبة فقط؛ الأدوار وحدها تحدد الصلاحيات.": "A job title only suggests roles; roles alone decide permissions.",
  "يعمل المستخدم بدور واحد في كل مرة، ويبدّل بين أدواره من القائمة العلوية. لا يمكنك إسناد دور يتجاوز صلاحيات دورك الحالي.":
    "A user acts as one role at a time and switches between their roles from the top bar. You can't assign a role beyond your own current role's permissions.",
  "خاص بالمنشأة": "Workspace's own",
  "{n} صلاحية": "{n} permissions",
  "صلاحية واحدة": "1 permission",
  "حفظ الأدوار": "Save roles",
  // New password
  "كلمة مرور جديدة — {name}": "New password — {name}",
  "كلمة المرور الجديدة": "The new password",
  "تعيين كلمة المرور": "Set the password",
});
