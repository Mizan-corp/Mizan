// The payment panel in English: Arabic first (the key), English beside it (lib/erpStrings).
import { addErpStrings } from "@app/lib/erpStrings";

/** Taking the money's own words for what other screens say differently: pass them to useErpText. */
export const PAY_WORDS = {
  "طريقة الدفع": "Payment method", "آجل": "Credit", "المبلغ كامل": "Fully covered", "سجّل الباقي آجل": "Put the rest on account",
  "اعمل الفرق خصم": "Make it a discount", "عميل نقدي": "Walk-in customer", "تمام": "OK",
};

addErpStrings({
  "المطلوب": "To pay",
  "هيدفع إزاي؟": "How are they paying?",
  "قسّم الدفع": "Split",
  "ادفع بطريقة واحدة": "One method",
  "كاش": "Cash", "محفظة": "Wallet", "بنك": "Bank", "شيك": "Cheque",
  "استلمت": "Received",
  "بالظبط": "Exact",
  "الباقي للعميل": "Change",
  "لسه ناقص": "Still to pay",
  "زيادة عن المطلوب": "More than is due",
  "الفرق {gap} خصم تقريب": "{gap} rounded off",
  "الخصم ده أكبر من المسموح لك ({max}%)": "That is more than your role may take off ({max}%)",
  "نزّلنا الفرق {gap} من الفاتورة.": "{gap} taken off the bill.",
  "رجّعه": "Undo",
  "دوس على اسم الطريقة تاخد الباقي كله.": "Press a method’s name and it takes the rest.",
  "اختار المحفظة": "Choose the wallet",
  "مفيش محافظ متسجّلة. ضيفها من «الخزن والمحافظ».": "No wallets yet. Add them in “Safes and wallets”.",
  "استنى رسالة التحويل قبل ما تأكد.": "Wait for the transfer message, then confirm.",
  "الفلوس تدخل حساب البنك، مش الدرج.": "Goes to the bank account, not the drawer.",
  "اختار": "Choose", "غيّر": "Change",
  "اختار العميل": "Choose the customer",
  "من غير عميل": "No customer",
  "اسم العميل أو رقمه": "Name or phone",
  "مفيش عميل بالاسم ده.": "No customer by that name.",
  "مفيش عملاء متسجّلين لسه.": "No customers yet.",
  "فيه عملاء تاني. اكتب الاسم أو الرقم.": "There are more. Type a name or a number.",
  "دول المحفوظين على الجهاز بس. الباقي محتاج نت.": "These are only the ones kept on this device. The rest need a connection.",
  "مش من المحفوظين على الجهاز، والباقي محتاج نت.": "Not among those kept on this device, and the rest need a connection.",
  "ارجع": "Back",
  "عليه {amount}": "Owes {amount}", "ليه {amount}": "In credit {amount}", "مفيش عليه": "Owes nothing",
  "عليه من قبل": "Owed before", "ليه من قبل": "In credit before",
  "الفاتورة دي": "This bill",
  "هيبقى عليه": "Will owe", "هيفضل ليه": "Still in credit",
  "حد الآجل": "Credit limit",
  "كده يعدّي حد الآجل بـ {over}. خد جزء كاش بالتقسيم، أو المدير يرفع الحد.":
    "{over} over the limit. Split part of it to cash, or a manager raises the limit.",
  "اللي دخل يغطي الفاتورة كلها، فمفيش باقي للآجل.": "That covers the whole bill, so nothing is left for the account.",
  "الكاش محتاج وردية مفتوحة. اختار طريقة تانية أو افتح وردية.": "Cash needs an open shift. Choose another way, or open a shift.",
  "الوردية مقفولة. افتحها الأول عشان تبيع.": "The shift is closed. Open it first to sell.",
  "مقدرناش نتأكد إن الوردية مفتوحة، فالكاش مستني.": "We couldn’t check that the shift is open, so cash waits.",
  "المطلوب كان {was} وبقى {now}.": "It was {was}, and is now {now}.",
  "تم الدفع": "Paid", "التحويل وصل": "Transfer arrived", "سجّل على الحساب": "Put on account",
  "كمّل البيانات الأول": "Fill in the details first", "امسح آخر رقم": "Delete the last digit",
});
