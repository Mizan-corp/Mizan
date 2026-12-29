// The stock log in English (lib/erpStrings): Arabic first, as the key. What it shares with transfers is in their words.ts.
import { addErpStrings } from "@app/lib/erpStrings";

addErpStrings({
  "سجل المخزون": "Stock log", "بضاعة الموردين بتتسجل من المشتريات.": "Goods from suppliers are recorded in purchases.", "افتح المشتريات": "Open purchases",
  "سجل المخزون ما فتحش": "The stock log didn’t open", "لسه مفيش حاجة في السجل": "Nothing in the log yet", "التحويلات وطلبات البضاعة بتظهر هنا.": "Transfers and requests for goods appear here.",
  "تحويل": "Transfer", "استلام من مورد": "Goods from a supplier", "عدد المستندات: {n}": "Documents: {n}",
  "البضاعة ({items}) هترجع من {to} لرصيد {from}. اتأكد إنها رجعت فعلًا.": "The goods ({items}) go back from {to} to the stock of {from}. Make sure they are really back.",
  "السابق": "Previous", "التالي": "Next", "صفحة {page} من {pages}": "Page {page} of {pages}",
});
