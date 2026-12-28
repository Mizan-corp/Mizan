// The till and shifts in English, for the parts written with useErpText: Arabic first (the key),
// English beside it (lib/erpStrings).
import { addErpStrings } from "@app/lib/erpStrings";

addErpStrings({
  "نقطة البيع": "Point of sale",
  "الورديات": "Shifts",
  // No branch yet (#171)
  "حسابك غير مسند إلى فرع بعد": "Your account has no branch yet",
  "البيع وفتح الوردية يكونان في فرع محدد. الحل خطوة واحدة:": "Selling and opening a shift happen in a branch. One step fixes it:",
  "اطلب من {names} أن يفتح «المستخدمون والصلاحيات»، ويضغط «الفروع» في سطر {me}، ويختار فرعك.":
    "Ask {names} to open “Users and permissions”, press “Branches” on {me}’s row and pick your branch.",
  " أو ": " or ",
  "المدير": "your manager",
  "بعدها اضغط «إعادة المحاولة» هنا. لا تحتاج إلى تسجيل الدخول من جديد.": "Then press “Try again” here. You don’t need to sign in again.",
  "صلاحيتك تسمح بذلك: افتح «المستخدمون والصلاحيات»، واضغط «الفروع» في سطرك، واختر فرعك.":
    "You can do it yourself: open “Users and permissions”, press “Branches” on your row and pick your branch.",
  "فتح المستخدمين": "Open users",
  "لا يوجد فرع في المنشأة بعد": "The workspace has no branch yet",
  "البيع يكون من فرع له مخزون. أضف أول فرع من «المخازن والفروع»، وسيعمل فيه كل المستخدمين تلقائيًا.":
    "Sales come out of a branch’s stock. Add the first branch in “Warehouses and branches”; every user works there at once.",
  "البيع يكون من فرع له مخزون. اطلب من المدير إضافة أول فرع من «المخازن والفروع»، وسيعمل فيه كل المستخدمين تلقائيًا.":
    "Sales come out of a branch’s stock. Ask your manager to add the first branch in “Warehouses and branches”; every user works there at once.",
  "المخازن والفروع": "Warehouses and branches",
  "إعادة المحاولة": "Try again",
});
