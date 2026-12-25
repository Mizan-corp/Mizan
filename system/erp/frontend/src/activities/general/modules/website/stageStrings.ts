// Moving a website order between its stages (ERP-GAPS G3): Arabic first (the key), English beside
// it; they join the Studio's one catalogue (uiStrings.t).
import { addStrings } from "@app/platform/site/studio/uiStrings";

addStrings({
  "سبب الرجوع": "Why it goes back",
  "رجوع {order} من «{from}» لـ «{to}»: اكتب السبب": "Moving {order} back from “{from}” to “{to}”: say why",
  "رجّعه": "Move it back",
  // The customer's checkout note, an order's details and its stage history (Wirya trial of #488, sf5).
  "ملاحظة العميل": "Customer’s note",
  "تفاصيل الطلب {order}": "Order {order} details",
  "التفاصيل": "Details",
  "اقفل": "Close",
  "المنتجات": "Products",
  "العنوان": "Address",
  "سجل المراحل": "Stage history",
  "اتقال للعميل: {note}": "Told the customer: {note}",
  "لسه متحركش من مرحلته الأولى": "It has not moved from its first stage yet",
  // An order older than the stage history (Wirya acceptance of #497, sf7).
  "دلوقتي:": "Now:",
  "سجل المراحل بيبدأ من {date}": "Stage history starts on {date}",
  "مفيش تحركات متسجلة": "No moves recorded",
  "بنجيب السجل…": "Getting the history…",
  "مقدرناش نجيب السجل.": "We could not load the history.",
});
