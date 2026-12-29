// The stock log in English (lib/erpStrings): Arabic first, as the key. What it shares with transfers is in their words.ts.
import { addErpStrings } from "@app/lib/erpStrings";

addErpStrings({
  "سجل المخزون": "Stock log", "كل المستندات": "All documents", "استلام بضاعة": "Receiving goods",
  "سجل المخزون ما فتحش": "The stock log didn’t open", "لسه مفيش حاجة في السجل": "Nothing in the log yet", "التحويلات وطلبات البضاعة بتظهر هنا.": "Transfers and requests for goods appear here.",
  "تحويل": "Transfer", "استلام من مورد": "Goods from a supplier", "عدد المستندات: {n}": "Documents: {n}",
  "البضاعة ({items}) هترجع من {to} لرصيد {from}. اتأكد إنها رجعت فعلًا.": "The goods ({items}) go back from {to} to the stock of {from}. Make sure they are really back.",
  "استلام بضاعة من مورد": "Receiving goods from a supplier",
  "بضاعة المورد بتتسجل بأمر شراء من صفحة المشتريات: الكميات بتزيد في المخزن بتكلفتها، والمبلغ بيتضاف على حساب المورد، وكله بيتسجل في الحسابات.":
    "Goods from a supplier are recorded with a purchase order, on the purchases page: the quantities are added to the store at their cost, the amount goes on the supplier’s account, and the books are updated.",
  "افتح المشتريات": "Open purchases",
  "السابق": "Previous", "التالي": "Next", "صفحة {page} من {pages}": "Page {page} of {pages}",
});
