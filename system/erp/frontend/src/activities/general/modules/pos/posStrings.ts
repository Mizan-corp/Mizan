// The till and shifts in English, for the parts written with useErpText: Arabic first (the key),
// English beside it (lib/erpStrings).
import { addErpStrings } from "@app/lib/erpStrings";

addErpStrings({
  "«{name}» لسه من غير سعر، فما ينفعش يتباع. اطلب من المدير يحط له سعر، وهيتباع أول ما الاتصال يرجع.":
    "“{name}” has no price yet, so it can’t be sold. Ask your manager to set one; it sells once the connection is back.",
  // Nothing in the list
  "لا توجد منتجات مطابقة للبحث": "No product matches the search",
  "تأكد من رقم الباركود أو ابحث باسم المنتج": "Check the barcode, or search by name",
  "لا توجد أصناف للبيع بعد": "Nothing to sell yet",
  "أضف أول صنف بسعره، وسيظهر هنا.": "Add your first product with its price and it shows here.",
  "اطلب من المدير إضافة الأصناف، وستظهر هنا.": "Ask the manager to add products, and they show here.",
  "إضافة الأصناف": "Add products",
  "نقطة البيع": "Point of sale",
  "وردية نشطة": "Shift open",
  "وردية مغلقة — فتح الآن": "No open shift. Open one",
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
  // Paying
  "المقدّم (نقدًا، إن وُجد)": "Paid now in cash (if any)",
  "المقدّم يغطي الفاتورة كلها: اختر «نقدي / محفظة».": "That pays the whole invoice: choose cash or wallet.",
  "المدفوع أقل من المطلوب بـ {gap} ج.م": "{gap} EGP less than what is due",
  "المدفوع بغير النقد أكبر من المطلوب بـ {gap} ج.م": "{gap} EGP more than what is due, and none of it in cash",
  "سجّل الباقي آجل": "Put the rest on credit",
  "اعمل الفرق خصم": "Make the rest a discount",
  "الفرق {gap} ج.م خصم تقريب": "{gap} EGP rounded off",
  "يُسجَّل كله على {wallet}": "All of it goes to {wallet}",
  "يُسجَّل المطلوب كله نقدًا": "Recorded as paid in full, in cash",
  "بعد خصم {off} ج.م": "After {off} EGP off",
  "إلغاء الخصم": "Remove the discount",
  // No connection
  "، ": ", ",
  "لا يوجد اتصال، والبيع مستمر.": "No connection, and you can go on selling.",
  "الفواتير تُحفظ على هذا الجهاز وتُرسل وحدها عند عودة الاتصال.": "Invoices are saved on this device and sent by themselves when the connection is back.",
  "الأسعار والمخزون كما كانت الساعة {time}.": "Prices and stock are as of {time}.",
  "محفوظة على الجهاز وستُرسل: {n}": "Saved, will be sent: {n}",
  "لم تُقبل وتحتاج مراجعة: {n}": "Refused, need a look: {n}",
  "تُرسل عندما يدخل {name} بحسابه على هذا الجهاز": "Sent when {name} signs in on this device",
  "لم يقبلها الخادم": "The server refused it",
  "تنتظر وردية مفتوحة: افتح وردية لتُرسل فيها": "Waiting for an open shift: open one and it is sent into it",
  "محفوظة على الجهاز، وتُرسل عند عودة الاتصال": "Saved on this device, sent when the connection is back",
  "السبب: {why}": "Reason: {why}",
  "إعادة الإرسال": "Send again",
  "حذفها من الجهاز": "Delete from this device",
  "فواتير محفوظة على هذا الجهاز": "Invoices saved on this device",
  "كل الفواتير أُرسلت، ولا شيء محفوظ على الجهاز.": "Every invoice was sent; nothing is saved on this device.",
  "عالج السبب (مع المدير إن لزم) ثم أعد الإرسال. الفاتورة المحذوفة لا تُسجَّل في المبيعات ولا تُخصم من المخزون.":
    "Fix the reason (with your manager if needed), then send again. A deleted invoice is never recorded in sales or taken off the stock.",
  "محفوظة على الجهاز، وتُرسل بعد تجديد الاشتراك": "Saved on this device, sent once the subscription is renewed",
  "إرسال الآن": "Send now",
  "تُرسل عند عودة الاتصال": "Sent when the connection is back",
  "حذف فاتورة لم تُسجَّل": "Delete an invoice that wasn’t recorded",
  "لن تظهر هذه البيعة في المبيعات أو الدرج أو المخزون. احذفها فقط إذا ألغيت البيع أو سجّلته من جديد.":
    "This sale won’t show in sales, the drawer or stock. Delete it only if you undid the sale or recorded it again.",
  "لا يوجد اتصال، ولم تُحفظ أصناف هذا الفرع على الجهاز بعد. تُحفظ أول مرة تفتح فيها نقطة البيع وأنت متصل.":
    "No connection, and this branch’s products aren’t on this device yet. They are saved the first time you open the point of sale online.",
  "المخزون غير كافي لـ {name} (المتاح {available} حسب آخر مزامنة)": "Not enough stock of {name} ({available} left as of the last sync)",
  "تجاوز حد الائتمان للعميل حسب آخر مزامنة (الحد: {limit})": "Over the customer’s credit limit as of the last sync (limit: {limit})",
  "بيع دون اتصال {at}": "Sold offline {at}",
  "تعذر حفظ الفاتورة على هذا الجهاز. لا تسلّم البضاعة قبل عودة الاتصال، أو سجّل البيع على ورق.":
    "The invoice couldn’t be saved on this device. Wait for the connection before handing over the goods, or write the sale down.",
  "حُفظت الفاتورة على هذا الجهاز": "The invoice is saved on this device",
  "ستُرسل وحدها عند عودة الاتصال، وتأخذ رقمها وقتها. لا تسجّلها مرة أخرى.": "It is sent by itself when the connection is back, and gets its number then. Don’t record it again.",
  "الإجمالي": "Total",
  "الباقي للعميل": "Change",
  "فاتورة جديدة": "New sale",
  "انتهت الجلسة. الفاتورة محفوظة على الجهاز، وتُرسل بعد دخولك من جديد.": "Your session ended. The invoice is saved on this device and is sent after you sign in again.",
  "فُتحت الوردية على هذا الجهاز، وتُسجَّل عند عودة الاتصال": "The shift is open on this device and is recorded when the connection is back",
  "حركات الدرج وإغلاق الوردية تحتاج إلى اتصال": "The drawer and closing a shift need a connection",
  "البيع مستمر من نقطة البيع، والفواتير تُحفظ على هذا الجهاز.": "Selling goes on in the point of sale, and invoices are saved on this device.",
  // A sale whose page went away while it was being recorded
  "بنتأكد من آخر بيعة": "Checking the last sale",
  "البيعة اتسجّلت": "The sale was recorded",
  "البيعة ما اتسجّلتش": "The sale wasn’t recorded",
  "البيعة محفوظة على الجهاز ده": "The sale is saved on this device",
  "رقمها": "Its number is",
  "، ما تسجّلهاش تاني.": ", so don’t record it again.",
  "ما تسجّلهاش تاني لحد ما رقمها يظهر.": "Don’t record it again until its number shows.",
  "هتتبعت بعد تجديد الاشتراك، ما تسجّلهاش تاني.": "It is sent once the subscription is renewed, so don’t record it again.",
  "هتتبعت لما تفتح وردية، ما تسجّلهاش تاني.": "It is sent when you open a shift, so don’t record it again.",
  "لسه ما اتبعتتش وهتتبعت لوحدها، ما تسجّلهاش تاني.": "It isn’t sent yet and will be sent by itself, so don’t record it again.",
  "رجّع الأصناف للسلة": "Back to the cart",
  "لم يتأكد تسجيلها، وستُرسل من جديد: {why}": "It isn’t confirmed yet and is sent again: {why}",
  "انقطع الاتصال قبل أن يظهر رقم الفاتورة. لا تغلق الصفحة واضغط التأكيد مرة أخرى: لن تُسجَّل مرتين.":
    "The connection dropped before the invoice number showed. Keep the page open and confirm again: it won’t be recorded twice.",
  "طباعة الإيصال": "Print receipt",
  "فهمت": "Got it",
  "السلة المفتوحة في نافذة أُغلقت وُضعت في الفواتير المعلقة": "The cart that was open in a closed window is with the held bills",
  "السلة فيها أصناف، فوُضعت البيعة المرفوضة في الفواتير المعلقة": "The cart has items, so the refused sale is with the held bills",
  "هذا الجهاز لا يحفظ الفواتير (المساحة ممتلئة، أو نافذة خاصة).": "This device can’t keep invoices (its storage is full, or this is a private window).",
  "لا تغلق الصفحة قبل أن يظهر رقم الفاتورة، ولا بيع إذا انقطع الاتصال.": "Don’t close the page before the invoice number shows. Selling stops if the connection is lost.",
  "لا يوجد اتصال أيضًا، فلا بيع حتى يعود.": "There is no connection either: selling stops until it is back.",
  "استئناف": "Resume",
  "آخر إيصال": "Last receipt",
  "تفريغ": "Clear",
  "الطابعة والورق": "Printer and paper",
  // The trial or the plan ended
  "البيع متوقف": "Selling has stopped",
  "يفتح لوحده هنا بعد التجديد.": "It opens here by itself after the renewal.",
  "اقفل الوردية": "Close the shift",
  "على هذا الجهاز فواتير محفوظة لم تُرسل ({n}). لا تُحذف، وما بيع منها قبل الانتهاء يُرسل وحده.":
    "Invoices on this device aren’t sent yet ({n}). They are kept, and those sold before the end are sent by themselves.",
  "على هذا الجهاز فواتير تُرسل بعد تجديد الاشتراك ({n})، ونقديتها {cash} غير محسوبة في المتوقع.":
    "Invoices on this device are sent after the renewal ({n}); their cash, {cash}, isn’t in the expected amount.",
  // Discounts
  "خصم": "Discount",
  "خصم على {name}": "Discount on {name}",
  "ج.م": "EGP",
  "على الفاتورة كلها": "On the whole sale",
  "الفاتورة كلها": "the whole sale",
  "اكتب خصمًا صحيحًا: مبلغ، أو نسبة حتى 100%": "Type a discount: an amount, or a percentage up to 100%",
  "أقصى خصم لدورك {max}%: {most} هنا": "Your role’s maximum is {max}%: {most} here",
  "خصم «{name}» أكبر من أقصى خصم لدورك ({max}%)": "The discount on “{name}” is over your role’s maximum ({max}%)",
  "الخصم على الفاتورة أكبر من أقصى خصم لدورك ({max}%)": "The discount on this sale is over your role’s maximum ({max}%)",
  // Quantities
  "كمية {name}": "Quantity of {name}",
  "«{name}» يُباع بالعدد الصحيح (وحدته «{unit}»)": "“{name}” is sold in whole numbers (its unit is “{unit}”)",
  "اكتب كمية أكبر من صفر، بثلاث خانات عشرية على الأكثر": "Type a quantity above zero, with up to three decimals",
  // Closing a shift with sales still on the device
  "على هذا الجهاز فواتير لم تُرسل بعد ({n}). أرسلها أولًا، وإلا ظهرت نقديتها زيادة في الدرج.":
    "Invoices on this device aren’t sent yet ({n}). Send them first, or their cash shows as a surplus in the drawer.",
  "على هذا الجهاز فواتير لم يقبلها الخادم ({n})، ونقديتها {cash} غير محسوبة في المتوقع. راجعها من نقطة البيع قبل الإغلاق.":
    "Invoices on this device were refused ({n}), and their cash, {cash}, isn’t in the expected amount. Look at them in the point of sale before closing.",
});
