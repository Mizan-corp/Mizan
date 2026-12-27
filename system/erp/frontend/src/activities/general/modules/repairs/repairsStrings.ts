// The repair screens' words in English: Arabic first (the key), English beside it. They join the
// Studio's one catalogue (uiStrings.t), so they follow the same language switch; keys it already has
// are not repeated here. The stages' names come with their own English.
import "@app/framework/stageStrings"; // the stage history's words
import { addStrings } from "@app/platform/site/studio/uiStrings";

addStrings({
  "العميل": "Customer",
  "الكود": "Code",
  "تحديث": "Refresh",
  "تذاكر الصيانة": "Repair tickets",
  "أجهزة العملاء اللي بتتصلّح عندك. كل تذكرة ليها كود، ولو عندك موقع العميل يتابع جهازه بيه.":
    "Customers’ devices you are repairing. Each ticket has a code; if you have a website, the customer follows the device with it.",
  "تذكرة جديدة": "New ticket",
  "فلتر المرحلة": "Filter by stage",
  "ابحث بالكود أو الرقم أو الجهاز": "Search by code, number or device",
  "لسه مفيش تذاكر صيانة": "No repair tickets yet",
  "أول ما تستلم جهاز، اعمل تذكرة من «تذكرة جديدة» وهتظهر هنا بكود تتبع.":
    "When you receive a device, create a ticket with “New ticket” and it shows here with a tracking code.",
  "الجهاز": "Device",
  "المرحلة": "Stage",
  "آخر تحديث": "Last update",
  "إجراءات": "Actions",
  "اليوم {time}": "Today {time}",
  "أمس": "Yesterday",
  "تغيير مرحلة {code}": "Change the stage of {code}",
  "تغيير المرحلة": "Change stage",
  "إلغاء التذكرة {code}": "Cancel ticket {code}",
  "إلغاء التذكرة": "Cancel ticket",
  "تذكرة صيانة جديدة": "New repair ticket",
  "اسم العميل": "Customer name",
  "رقم التليفون": "Phone number",
  "بيانات الجهاز": "The device",
  "مثال: HP EliteBook 840": "Example: HP EliteBook 840",
  "بيتكتب لوحده من {fields}، وتقدر تعدّله.": "Filled in from {fields}; you can change it.",
  "العطل": "Fault",
  "هيتعمل كود تتبع بلحاله بعد الإنشاء (مثال: MNT-7K3Q9X2M).": "A tracking code is made by itself once it is created (example: MNT-7K3Q9X2M).",
  "جارٍ الإنشاء...": "Creating…",
  "إنشاء التذكرة": "Create the ticket",
  "تعذر إنشاء التذكرة": "Could not create the ticket",
  "تغيير مرحلة التذكرة": "Change the ticket’s stage",
  "المرحلة الحالية:": "Current stage:",
  "المرحلة الحالية": "Current stage",
  "المرحلة الجديدة": "New stage",
  "الرجوع مرحلة لازم معاه ملاحظة جديدة: اكتب السبب في ملاحظة للعميل أو ملاحظة داخلية.":
    "Going back a stage needs a new note: write the reason in the note for the customer or the internal note.",
  "ملاحظة للعميل (اختياري)": "Note for the customer (optional)",
  "مثال: القطعة هتوصل يوم الأحد": "Example: the part arrives on Sunday",
  "ملاحظة داخلية (لا تظهر للعميل)": "Internal note (the customer does not see it)",
  "مفيش تحركات متسجلة لسه": "No moves recorded yet",
  "جارٍ الحفظ...": "Saving…",
  "حفظ المرحلة": "Save the stage",
  "تعذر حفظ المرحلة": "Could not save the stage",
  "إلغاء تذكرة الصيانة؟": "Cancel the repair ticket?",
  "التذكرة هتفضل في القايمة كـ«ملغي»، ومش هتتشال. مفيش حذف.":
    "The ticket stays in the list as “Cancelled” and is not removed. Nothing is deleted.",
  "جارٍ الإلغاء...": "Cancelling…",
  "أيوه، الغِ التذكرة": "Yes, cancel the ticket",
  "تعذر إلغاء التذكرة": "Could not cancel the ticket",
  // A ticket's page
  "كل التذاكر": "All tickets",
  "التذكرة مش موجودة": "There is no such ticket",
  "بيانات التذكرة": "Ticket details",
  "اتقال للعميل": "Told the customer",
  "ملاحظة للفريق": "Team note",
  "تاريخ الاستلام": "Received on",
  "العطل مش مكتوب": "No fault written",
});
