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
  "لسه مفيش صفحات. ابني موقعك، وبعدها انشره.": "No pages yet. Build your site, then publish it.",
  "ابني موقعك": "Build your site",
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
  "التوصيل: اتفق عليه مع العميل": "Delivery: agree it with the customer",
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

  // The ready WhatsApp message on an order
  "رقم العميل في الطلب مش رقم واتساب كامل، فمش هينفع نفتح المحادثة.":
    "The number on the order isn’t a complete WhatsApp number, so the chat can’t be opened.",
});
