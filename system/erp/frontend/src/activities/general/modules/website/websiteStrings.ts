// The Website tab's words in English (E1-06b): Arabic first (the key), English beside it. They join
// the Studio's one catalogue (uiStrings.t), so the tab follows the same language switch; keys the
// Studio already has (stages, delivery, statuses) keep its English and are not repeated here.
import { addStrings, getUILang } from "@app/platform/site/studio/uiStrings";

/** For the few words whose Arabic already means something else in the Studio's catalogue
 * («الموبايل» is the preview's "mobile" there, «طلب جديد» a count): this tab's English. */
export function inLang(ar: string, en: string): string {
  return getUILang() === "en" ? en : ar;
}

addStrings({
  // The page
  "الموقع": "Website",
  "بيانات موقعك وطلباته. دورة الصفحات كلها (إنشاء، تصميم، نشر) في Studio - بيفتح في تبويب جديد منفصل.":
    "Your website’s data and orders. Everything about pages (creating, designing, publishing) happens in Studio, which opens in a new tab.",
  "اللي وصلك من موقعك، على قد صلاحيات دورك.": "What came in from your website, as far as your role allows.",
  "فتح Studio": "Open Studio",
  "مقدرناش نحمّل الصفحات. مفيش حاجة اتغيرت.": "We could not load the pages. Nothing has changed.",
  "لسه مفيش صفحات. اعمل أول صفحة من Studio.": "No pages yet. Make your first page in Studio.",
  "بيانات الموقع": "Website data",
  "تحديث": "Refresh",

  // Orders
  "طلبات الموقع": "Website orders",
  "لسه مفيش طلبات": "No orders yet",
  "أول ما عميل يطلب من الموقع، الطلب هيظهر هنا.": "When a customer orders from the website, the order shows here.",
  "الطلب": "Order",
  "العميل": "Customer",
  "الإجمالي": "Total",
  "الدفع": "Payment",
  "التاريخ": "Date",
  "الحالة": "Status",
  "حالة الطلب {order}": "Order {order} status",
  "مكتمل": "Completed",
  "عند الاستلام": "Cash on delivery",
  "فوري": "Fawry",
  "إنستاباي": "InstaPay",
  "غير مدفوع": "Unpaid",
  "مستني الدفع": "Awaiting payment",
  "مدفوع": "Paid",
  "اترجع": "Refunded",
  "توصيل لـ «{zone}»: {fee}": "Delivery to “{zone}”: {fee}",
  "مجاني": "Free",

  // Customer accounts
  "حسابات العملاء": "Customer accounts",
  "دخول العميل بالموبايل وكود لمرة واحدة. الأكواد تحت بتتقرا للعميل بنفسك - ده المسار المؤقت لحد ما إرسال واتساب يشتغل.":
    "Customers sign in with their mobile number and a one-time code. You read the codes below to the customer yourself: this is the interim route until sending by WhatsApp works.",
  "واتساب متصل": "WhatsApp connected",
  "واتساب مش متصل - الأكواد هنا بس": "WhatsApp not connected: the codes show only here",
  "المسار المؤقت: الأكواد بتظهر هنا": "Interim route: the codes show here",
  "لسه مفيش حسابات عملاء": "No customer accounts yet",
  "لما عميل يطلب كود دخول، الكود هيظهر هنا تقراه له، وبعد ما يدخل هيظهر في قايمة العملاء.":
    "When a customer asks for a sign-in code, it shows here for you to read to them. Once they sign in, they appear in the customer list.",
  "أكواد الدخول المستنية": "Pending sign-in codes",
  "مؤقت": "Interim",
  "الكود": "Code",
  "باقي": "Time left",
  "محاولات": "Attempts",
  "انتهى": "Expired",
  "العملاء": "Customers",
  "آخر طلب": "Last order",
  "تفاصيل": "Details",
  "طلبات {phone}": "Orders of {phone}",
  "إخفاء": "Hide",
  "بيتحمّل الطلبات...": "Loading orders…",
  "تعذّر تحميل طلبات العميل": "Could not load the customer’s orders",
  "مفيش طلبات على الرقم ده": "No orders on this number",

  // Delivery
  "بنحمّل التوصيل…": "Loading delivery…",
  "منطقة توصيل": "Delivery area",
  "المنطقة": "Area",
  "المصاريف": "Fee",
  "تعديل": "Edit",
  "محافظة {region}": "{region} governorate",
  "عدّل «{zone}»": "Edit “{zone}”",
  "امسح «{zone}»": "Delete “{zone}”",
  "منطقة من عندك": "An area of your own",
  "بيوصل في (أقل عدد أيام، اختياري)": "Arrives in (fewest days, optional)",
  "لحد (أكتر عدد أيام، اختياري)": "Up to (most days, optional)",
  "شغّالة (بتظهر للعميل وهو بيطلب)": "On (customers see it when they order)",
  "حفظ المنطقة": "Save the area",
  "العميل يقدر يستلم من المحل من غير مصاريف توصيل": "Customers can pick up at the shop with no delivery fee",
  "حفظ الاستلام": "Save pickup",

  // Repairs
  "الصيانة": "Repairs",
  "تتبع أجهزة العملاء. كل طلب ليه كود تتبع بيدخله العميل مع رقمه في الموقع.":
    "Track customers’ devices. Each request has a tracking code the customer enters with their number on the website.",
  "فلتر المرحلة": "Filter by step",
  "ابحث بالكود أو الرقم أو الجهاز": "Search by code, number or device",
  "لسه مفيش طلبات صيانة": "No repair requests yet",
  "أول ما تستلم جهاز، اعمل طلب من «طلب جديد» وهيظهر هنا بكود تتبع.":
    "When you receive a device, create a request with “New request” and it shows here with a tracking code.",
  "الجهاز": "Device",
  "المرحلة": "Step",
  "آخر تحديث": "Last update",
  "إجراءات": "Actions",
  "الفحص": "Diagnosis",
  "بانتظار قطع": "Waiting for parts",
  "جار الإصلاح": "Repairing",
  "جاهز": "Ready",
  "اليوم {time}": "Today {time}",
  "أمس": "Yesterday",
  "تغيير مرحلة {code}": "Change the step of {code}",
  "تغيير المرحلة": "Change step",
  "إلغاء الطلب {code}": "Cancel request {code}",
  "إلغاء الطلب": "Cancel request",
  "طلب صيانة جديد": "New repair request",
  "اسم العميل": "Customer name",
  "رقم التليفون": "Phone number",
  "مثال: HP EliteBook 840": "Example: HP EliteBook 840",
  "العطل": "Fault",
  "هيتعمل كود تتبع بلحاله بعد الإنشاء (مثال: MNT-7K3Q9X2M).": "A tracking code is made by itself once it is created (example: MNT-7K3Q9X2M).",
  "جارٍ الإنشاء...": "Creating…",
  "إنشاء الطلب": "Create the request",
  "تعذر إنشاء الطلب": "Could not create the request",
  "تغيير مرحلة الطلب": "Change the request’s step",
  "المرحلة الحالية:": "Current step:",
  "المرحلة الحالية": "Current step",
  "المرحلة الجديدة": "New step",
  "ملاحظة للعميل (اختياري)": "Note for the customer (optional)",
  "مثال: القطعة هتوصل يوم الأحد": "Example: the part arrives on Sunday",
  "ملاحظة داخلية (لا تظهر للعميل)": "Internal note (the customer does not see it)",
  "جارٍ الحفظ...": "Saving…",
  "حفظ المرحلة": "Save the step",
  "تعذر حفظ المرحلة": "Could not save the step",
  "إلغاء طلب الصيانة؟": "Cancel the repair request?",
  "الطلب هيفضل في القايمة كـ«ملغي»، ومش هيتشال. مفيش حذف.":
    "The request stays in the list as “Cancelled” and is not removed. Nothing is deleted.",
  "جارٍ الإلغاء...": "Cancelling…",
  "أيوه، الغِ الطلب": "Yes, cancel the request",
  "تعذر إلغاء الطلب": "Could not cancel the request",

  // Messages
  "رسائل الموقع": "Website messages",
  "الرسائل": "Messages",
  "غير المقروءة بس": "Unread only",
  "لسه مفيش رسائل": "No messages yet",
  "أول ما زائر يبعت من فورم التواصل في صفحة منشورة، رسالته هتظهر هنا.":
    "When a visitor sends the contact form on a published page, their message shows here.",
  "المرسل": "Sender",
  "الصفحة": "Page",
  "مقروءة": "Read",
  "تحديد رسالة {sender} كمقروءة": "Mark the message from {sender} as read",
  "تحديد كمقروءة": "Mark as read",

  // Products on the website
  "المنتجات المنشورة على الموقع": "Products on the website",
  "لسه مفيش منتجات منشورة": "No products on the website yet",
  "اختار المنتجات اللي تظهر على الموقع من إعدادات بيانات الموقع تحت.":
    "Choose the products the website shows in the website data settings below.",
  "السعر ظاهر": "Price shown",
  "السعر مخفي": "Price hidden",
  "الصورة ظاهرة": "Image shown",
  "الصورة مخفية": "Image hidden",
  "الوصف ظاهر": "Description shown",
  "الوصف مخفي": "Description hidden",
});
