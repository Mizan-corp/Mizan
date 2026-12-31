// The pharmacy page's frame and its batches in English: Arabic first (the key), English beside it (lib/erpStrings).
import { addErpStrings } from "@app/lib/erpStrings";

addErpStrings({
  "الصيدلية": "Pharmacy", "أقسام الصيدلية": "Pharmacy sections", "صرف من نقطة البيع": "Dispense at the till",
  "الصرف يتم من نقطة البيع: الدواء يُخصم من الأقرب انتهاءً، وتُسجَّل الروشتة مع الفاتورة.": "Medicines are dispensed at the till: the nearest to expire goes out first, and the prescription is kept with the invoice.",
  "أدوية في الدليل": "Medicines listed", "تُصرف بروشتة": "On prescription", "مراقبة (جدول)": "Controlled",
  "تشغيلات منتهية": "Expired batches", "تنتهي خلال 90 يومًا": "Expiring in 90 days", "روشتات اليوم": "Prescriptions today",
  "الدليل الدوائي": "Medicines", "التشغيلات والصلاحية": "Batches and expiry", "الروشتات": "Prescriptions", "سجل الأدوية المراقبة": "Controlled register",
  "عرض التشغيلات": "Which batches", "تحتاج انتباهًا": "Need attention", "كل التشغيلات": "All batches",
  "استلام تشغيلة بأمر شراء": "Receive a batch on a purchase order",
  "اللي من مورد بيدخل باستلام أمر الشراء، برقم التشغيلة وتاريخ الصلاحية لكل صنف. واللي على الرف بيدخل بالجرد، وتاريخه يتكتب بعدها في «من غير تاريخ».":
    "What a supplier delivers comes in on its purchase order, with each product’s batch number and expiry date. What is on the shelf comes in with a count, and its date is written afterwards under “No date”.",
  "لا توجد تشغيلات منتهية أو قريبة الانتهاء": "No batch has expired or is close to it", "لا توجد تشغيلات": "No batches",
  "الدواء": "Medicine", "التشغيلة": "Batch", "الصلاحية": "Expiry", "الكمية": "Quantity", "الفرع": "Branch",
  "حجز": "Hold", "إلغاء الحجز": "Release", "محجوزة": "On hold", "منتهية": "expired", "{n} يوم": "{n} days",
  "لا توجد روشتات مصروفة بعد": "No prescriptions dispensed yet",
  "تُسجَّل الروشتة تلقائيًا عند بيع دواء يُصرف بروشتة من نقطة البيع.": "A prescription is recorded by itself when a prescription medicine is sold at the till.",
  "مكررة: نفس الرقم والطبيب على الفاتورة {invoice}": "Repeated: same number and doctor on invoice {invoice}",
  "مكررة: نفس الرقم والطبيب على روشتة من العيادة": "Repeated: same number and doctor on a clinic prescription",
});

/** The prescriptions' table: other screens say some of these differently. */
export const RX_LIST_WORDS = {
  "الروشتة": "Prescription", "المريض": "Patient", "الطبيب": "Doctor", "الفاتورة": "Invoice", "التاريخ": "Date", "ملغية": "Cancelled",
};

/** The register of controlled medicines. */
export const REGISTER_WORDS = {
  "التاريخ": "Date", "الدواء": "Medicine", "التشغيلة": "Batch", "الكمية": "Quantity", "المريض": "Patient", "الرقم القومي": "National ID",
  "الطبيب": "Doctor", "الفاتورة": "Invoice", "لا توجد عمليات صرف لأدوية مراقبة": "No controlled medicine has been dispensed",
  "رجع بالمرتجع {number}": "Returned on {number}", "الفاتورة اتلغت": "The invoice was cancelled", "مش متسجّل مين": "Nobody is recorded",
};
