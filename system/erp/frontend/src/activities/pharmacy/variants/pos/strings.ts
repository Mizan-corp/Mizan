// The till's pharmacy words in English: Arabic first (the key), English beside it (lib/erpStrings).
import { addErpStrings } from "@app/lib/erpStrings";

addErpStrings({
  "روشتة": "Prescription", "مراقب": "Controlled",
  "بيانات الروشتة": "Prescription details",
  "أدوية مراقبة": "Controlled drugs", "أدوية تُصرف بروشتة": "Sold on prescription",
  "مطلوب قبل التأكيد:": "Needed before you confirm:",
  "تاريخ الصلاحية مش متسجّل، بص عليه على العلبة": "No expiry date on record. Check it on the box.",
  "، ": ", ",
  "رقم الروشتة ده اتكتب قبل كده": "This prescription number was used before",
  "الرقم {number} مكتوب لنفس الطبيب على الفاتورة {invoice} بتاريخ {date}.": "Number {number}, from the same doctor, is on invoice {invoice} of {date}.",
  "الرقم {number} مكتوب لنفس الطبيب على روشتة اتصرفت في العيادة بتاريخ {date}.": "Number {number}, from the same doctor, is on a prescription dispensed in the clinic on {date}.",
  "كمّل البيع": "Go on with the sale", "صحّح الرقم": "Correct the number",
});
