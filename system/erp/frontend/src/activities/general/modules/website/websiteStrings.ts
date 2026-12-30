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
  "شغّال على {host}": "Live at {host}",
  "موقعك لسه مش ظاهر للناس. كمّله وانشره.": "Visitors can’t see your site yet. Finish it, then publish it.",
  "لسه ما بنيتش موقعك.": "You haven’t built your site yet.",
  "افتح موقعك": "Open your site",
  "عدّل موقعك": "Edit your site",
  // Closing it for a while (WebsiteClosing.tsx)
  "موقعك مقفول دلوقتي": "Your site is closed right now",
  "الزوار بيلاقوا إن الموقع مقفول، ومحدش يقدر يطلب منه.": "Visitors find it closed, and nobody can order from it.",
  "شوف اللي بيظهر لهم": "See what they see",
  "صاحب المحل هو اللي يقدر يفتحه.": "The shop’s owner can open it.",
  "افتح الموقع للزوار": "Open the site to visitors",
  "الموقع لسه مقفول. حاول تاني.": "The site is still closed. Try again.",
  "قفل الموقع مؤقتًا": "Close the site for a while",
  "لو في إجازة أو جرد: الزوار يلاقوا إن الموقع مقفول لحد ما تفتحه.": "For a holiday or a stocktake: visitors find the site closed until you open it.",
  "اقفل الموقع": "Close the site",
  "تقفل الموقع؟": "Close the site?",
  "هيقف:": "Stops:",
  "الزوار مش هيشوفوا صفحات الموقع، ومحدش هيقدر يطلب منه أو يبعتلك رسالة.": "visitors won’t see the site’s pages, and nobody can order from it or send you a message.",
  "هيفضل:": "Stays:",
  "صفحاتك ومنتجاتك والطلبات اللي وصلت قبل كده، كلها زي ما هي.": "your pages, your products and the orders you already have, all as they are.",
  "تقدر تفتحه تاني في أي وقت.": "You can open it again any time.",
  "الموقع لسه مفتوح. حاول تاني.": "The site is still open. Try again.",
  "سيبه مفتوح": "Keep it open",
  "كمّل موقعك": "Finish your site",
  "ابني موقعك": "Build your site",
  "مقدرناش نوصل لبيانات موقعك. مفيش حاجة اتغيرت.": "We couldn’t reach your site’s details. Nothing has changed.",
  "لسه ما حددتش مناطق التوصيل وأسعارها، فموقعك بيقول للعميل إنكم هتتفقوا عليه.":
    "You haven’t set delivery areas and prices, so your site tells customers you’ll agree it with them.",
  "حدّد التوصيل": "Set up delivery",
  "شوف موقعك بالشكل الجديد": "See your site in the new look",
  "بيفتح ليك إنت بس على عنوان موقعك، بمنتجاتك وكلامك. زوارك مش هيتغيّر عندهم حاجة.":
    "It opens for you alone at your site’s address, with your products and your words. Nothing changes for your visitors.",
  "جرّب الشكل الجديد": "Try the new look",
  "التجربة ما فتحتش. حاول تاني.": "The try-out didn’t open. Try again.",
  "المتصفح منع الصفحة الجديدة. اسمح بيها وحاول تاني.": "The browser stopped the new tab. Allow it and try again.",
  "متقدّم": "Advanced",
  "صفحات الموقع وبياناته": "the site’s pages and data",
  "اسم الموقع، والأقسام والخدمات اللي بتظهر عليه، بتتظبط من الاستوديو.": "The site’s name, and the categories and services it shows, are set in the Studio.",
  "بيانات الموقع": "Site data",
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
  "العميل بيدخل بموبايله وكود لمرة واحدة. اقرا له الكود من هنا لحد ما إرسال واتساب يشتغل.":
    "Customers sign in with their mobile number and a one-time code. Read them the code from here until sending by WhatsApp works.",
  "واتساب متصل": "WhatsApp connected",
  "واتساب مش متصل - الأكواد هنا بس": "WhatsApp not connected: the codes show only here",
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
  "المنطقة": "Area",
  "تعديل": "Edit",
  "منطقة من عندك": "An area of your own",
  "حفظ المنطقة": "Save the area",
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
  "المنتجات اللي على موقعك": "Products on your site",
  "لسه مفيش منتجات على موقعك": "No products on your site yet",
  "شغّل «يظهر في الموقع» على المنتجات اللي عايز الناس تشوفها.": "Turn on “Shows on the site” for the products you want people to see.",
  "اختار من الاستوديو المنتجات اللي عايز الناس تشوفها.": "Choose in the Studio the products you want people to see.",
  "اختار المنتجات": "Choose products",
  "شوف الكل ({n})": "See all ({n})",
  "اعرض أقل": "Show less",
  "متوقّفة عن البيع، فمش ظاهرة على الموقع:": "No longer sold, so not on the site:",
  "السعر ظاهر": "Price shown",
  "السعر مخفي": "Price hidden",
  "الصورة ظاهرة": "Image shown",
  "الصورة مخفية": "Image hidden",

  // The ready WhatsApp message on an order
  "رقم العميل في الطلب مش رقم واتساب كامل، فمش هينفع نفتح المحادثة.":
    "The number on the order isn’t a complete WhatsApp number, so the chat can’t be opened.",
});
