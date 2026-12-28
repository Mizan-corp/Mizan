// Settings in English (E1-06b part 2): Arabic first (the key), English beside it (lib/erpStrings).
// Settings › Fields and › Stages keep their own S dictionaries; module names come from the catalogue.
import { addErpStrings } from "@app/lib/erpStrings";

addErpStrings({
  "توجد تغييرات غير محفوظة. تجاهلها والانتقال؟": "You have unsaved changes. Discard them and move on?",
  "ليست لديك صلاحية إدارة إعدادات مساحة العمل.": "You don’t have permission to manage this workspace’s settings.",
  "الإعدادات": "Settings",
  "إعدادات مساحة العمل حسب صلاحيات دورك الحالي. إعدادات حساب المالك تبقى منفصلة.":
    "The workspace’s settings, as your current role allows. The owner account’s settings stay separate.",
  "عام · مساحة العمل وتفضيلاتي": "General · The workspace and my preferences",
  "بيانات المحل · الاسم والتليفون والعنوان": "Business profile · Name, phone and address",
  "الحقول · حقول السجلات الإضافية": "Fields · Records’ extra fields",
  "المراحل · مراحل الطلبات وتذاكر الصيانة": "Stages · Order and repair ticket stages",
  "البحث في الموديولز": "Search modules",
  "إعدادات الموديولز": "Module settings",
  "جارٍ تحميل الموديولز...": "Loading modules...",
  "تعذر تحميل الموديولز.": "Couldn’t load the modules.",
  "إعادة المحاولة": "Try again",
  "غير مفعّل في مساحة العمل": "Not turned on in this workspace",
  "الموديولز المتاحة، مع توضيح غير المفعّل. التثبيت والإزالة في إدارة الموديولز، وليس هنا.":
    "The available modules, with those not turned on marked. Installing and removing happen in module management, not here.",
  // A module's panel
  "تم حفظ التغييرات المرسلة فقط.": "Only the changes sent were saved.",
  "جارٍ تحميل إعدادات الموديول...": "Loading the module’s settings...",
  "تعذر تحميل الإعدادات أو لا تملك صلاحية الوصول. لم تتغير القيم.":
    "Couldn’t load the settings, or you don’t have access. Nothing changed.",
  "إعدادات الموديول": "Module settings",
  "الـ Variation الحالي": "Current variation",
  "غير متاح": "Not available",
  "يُحدد من نشاط مساحة العمل. للعرض فقط، وليس تغييرًا للنشاط أو للـ Variation.":
    "Set by the workspace’s activity. Shown for reference; it doesn’t change the activity or the variation.",
  "الميزات والخيارات المعرّفة للموديول": "The module’s declared features and options",
  "تظهر الحقول المسجلة فقط. لا يضيف هذا العرض ميزات أو يعطل موديولًا كاملًا.":
    "Only registered fields show. This view doesn’t add features or turn a whole module off.",
  "لا توجد خيارات مسجلة لهذا الموديول حاليًا. هذا لا يعني أنه معطّل.":
    "No options are registered for this module yet. That does not mean it is off.",
  "فشل الحفظ. لم يتم تأكيد التغييرات. أعد تحميل الإعدادات قبل المحاولة مجددًا.":
    "Saving failed and the changes weren’t confirmed. Reload the settings before trying again.",
  "إعادة تحميل القيم المحفوظة": "Reload the saved values",
  "جارٍ الحفظ...": "Saving...",
  "حفظ إعدادات الموديول": "Save the module’s settings",
  "تراجع عن التغييرات": "Undo the changes",
});
