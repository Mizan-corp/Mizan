// A sale's status and way of paying in English (lib.ts statusLabel and paymentLabel give the Arabic, the
// key): wherever a sale is listed.
import { addErpStrings } from "@app/lib/erpStrings";

addErpStrings({
  "مكتملة": "Completed",
  "مدفوع": "Paid",
  "متبقي": "Unpaid",
  "متبقي {amount}": "{amount} unpaid",
  "آجل": "On credit",
  "نقدي": "Cash",
  "محفظة": "Wallet",
  "تحويل بنكي": "Bank transfer",
  "شيك": "Cheque",
  "عند الاستلام": "Cash on delivery",
  "عميل نقدي": "Cash customer",
  "إجراءات {number}": "Actions for {number}",
  "من الموقع": "From the website",
  "المبيعات": "Sales",
  "المزيد": "More",
  "مرتجعة بالكامل": "Fully returned",
  "مرتجعة جزئياً": "Partly returned",
  "مستند مرتجع": "Return",
  "ملغاة": "Cancelled",
  "عرض سعر": "Quotation",
  "مسودة": "Draft",
  "البائع {seller}. أُرسلت من جهازه بحساب {sender} بعد إيقاف دخوله.":
    "Sold by {seller}. Sent from their device by {sender} after their access was stopped.",
});
