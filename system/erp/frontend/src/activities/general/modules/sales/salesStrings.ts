// A sale's status in English (lib.ts statusLabel gives the Arabic, the key): wherever a sale is listed.
import { addErpStrings } from "@app/lib/erpStrings";

addErpStrings({
  "مكتملة": "Completed",
  "آجل": "On credit",
  "مرتجعة بالكامل": "Fully returned",
  "مرتجعة جزئياً": "Partly returned",
  "مستند مرتجع": "Return",
  "ملغاة": "Cancelled",
  "عرض سعر": "Quotation",
  "مسودة": "Draft",
});
