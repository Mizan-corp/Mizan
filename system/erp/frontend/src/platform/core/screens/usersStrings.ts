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
  // Branches (#171)
  "الفروع": "Branches",
  "الفروع — {name}": "Branches — {name}",
  "كل الفروع": "All branches",
  "بدون فرع": "No branch",
  "الفروع التي يعمل فيها": "Branches they work in",
  "الفروع التي يعمل فيها *": "Branches they work in *",
  "هذا الدور يعمل في كل الفروع.": "This role works in every branch.",
  "يعمل في «{name}»، الفرع الوحيد في المنشأة.": "Works in “{name}”, the workspace’s only branch.",
  "لا يوجد فرع بعد. أول فرع تضيفه من «المخازن والفروع» يُسند إليه تلقائيًا.":
    "There is no branch yet. The first one you add in “Warehouses and branches” is assigned to them by itself.",
  "اختر فرعًا واحدًا على الأقل: بدونه لا يستطيع البيع أو العمل على المخزون.":
    "Pick at least one branch: without one they can’t sell or work on stock.",
  "دوره يصل إلى كل الفروع الآن. ما تختاره هنا يُطبَّق إذا عمل بدور آخر.":
    "Their role reaches every branch now. What you pick here applies when they act in another role.",
  "يبيع ويفتح ورديته ويعمل على المخزون في الفروع المختارة وحدها.":
    "They sell, open their shift and work on stock in the chosen branches only.",
  "يشوف حسابات كل الفروع، ويضيف ويعدّل في الفروع المختارة وحدها.":
    "They see every branch's accounts, and add or change only in the chosen branches.",
  "حفظ الفروع": "Save branches",
  "بلا فرع ولا يستطيعون البيع أو العمل على المخزون: {names}. اضغط «الفروع» في سطر كل منهم.":
    "No branch, so they can’t sell or work on stock: {names}. Press “Branches” on each one’s row.",
  // Discounts
  "أقصى خصم": "Maximum discount",
  "أقصى خصم لكل دور": "Each role’s maximum discount",
  "نسبة من سعر الصنف ومن الفاتورة كلها. صفر يعني بلا خصم.": "A percentage of an item’s price and of the whole sale. Zero means no discounts.",
  "ليس لهذا الدور صلاحية الخصم": "This role can’t give discounts",
  "أقصى خصم لـ {role} بالمئة": "Maximum discount for {role}, in percent",
  "حفظ": "Save",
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
  // Stopping access
  "وقّف دخوله": "Stop access",
  "رجّع دخوله": "Let back in",
  "إيقاف دخول {name}": "Stop {name}’s access",
  "دخول {name} اتوقف": "{name}’s access is stopped",
  "هيخرج من كل الأجهزة على طول ومش هيقدر يدخل تاني. اسمه وفواتيره وكل اللي عمله بيفضلوا زي ما هم، وتقدر ترجّع دخوله في أي وقت.":
    "They are signed out of every device at once and can’t sign in again. Their name, their sales and everything they did stay as they are, and you can let them back in at any time.",
  "عنده وردية مفتوحة من {when}، وهتفضل مفتوحة لحد ما مدير يعدّ الدرج ويقفلها.":
    "They have a shift open since {when}. It stays open until a manager counts the drawer and closes it.",
  "آخر مرة جهازه اتصل بالنت: {when}.": "Their till last connected {when}.",
  "لو عنده وردية مفتوحة، هتفضل مفتوحة لحد ما مدير يعدّ الدرج ويقفلها.":
    "If they have a shift open, it stays open until a manager counts the drawer and closes it.",
  "عدّ الدرج واقفل الوردية": "Count the drawer and close the shift",
  "لو كان بيبيع والنت مقطوع، ممكن يكون على جهازه فواتير لسه ما اتبعتتش. الأحسن توصّل الجهاز بالنت الأول وهو لسه داخل، وتستنى لحد ما تتبعت. ولو وقفته قبلها، ادخل بحسابك على نفس الجهاز وابعتها إنت، وهتتسجل باسمه.":
    "If they were selling with no internet, their device may still hold sales that haven’t been sent. It’s best to connect it first, while they are still signed in, and wait until they are sent. If you stop them before that, sign in on that same device and send them yourself; they are recorded under their name.",
  "بعدين": "Later",
  "رجوع": "Back",
  // New password
  "كلمة مرور جديدة — {name}": "New password — {name}",
  "كلمة المرور الجديدة": "The new password",
  "تعيين كلمة المرور": "Set the password",
});
