// Stocktaking in English (lib/erpStrings): Arabic first, as the key.
import { addErpStrings, useErpText } from "@app/lib/erpStrings";
import { D, dateTime, formatTime } from "@/lib/format";
import type { Stocktake } from "./api";
import type { PhoneKind } from "./phone";

addErpStrings({
  "الجرد": "Stocktake",
  "عِدّ المحل حتة حتة. البيع شغال عادي وانت بتعدّ.": "Count the shop bit by bit. Selling goes on as usual while you count.",
  "صنف واحد": "1 product", "صنفين": "2 products", "{n} أصناف": "{n} products", "{n} صنف": "{n} products",
  "رجوع": "Back", "جرّب تاني": "Try again", "اقفل": "Close", "لسه": "Not yet", "تمام": "Done", "ماشي": "OK",
  "أول جرد": "First count", "كل المحل": "The whole shop", "اللي لسه ما اتجردش": "Never counted before", "رف {shelf}": "Shelf {shelf}",
  "من غير تصنيف": "No category", "من غير باركود": "No barcode", "لسه ما اتجردش": "Not counted yet", " و": " and ",

  // The first page
  "الجرد ما فتحش": "The stocktake didn’t open",
  "عِدّ رف واحد النهارده والباقي على مهلك. البيع شغال عادي، واللي لسه ما اتعدّش بيتباع عادي.": "Count one shelf today and the rest in your own time. Selling goes on, and what isn’t counted yet sells as usual.",
  "ابدأ بأصغر رف": "Start with your smallest shelf",
  "ابدأ بالرف ده": "Start with this shelf", "اختار غيره": "Choose another", "ابدأ العد": "Start counting", "عندي ملف إكسل": "I have an Excel file",
  "مش لازم أصنافك تكون متسجلة. امسح الباركود أو اكتب الاسم، وكل صنف بيتضاف وانت بتعدّ. السعر والتكلفة بعدين.": "Your products needn’t be on the system. Scan a barcode or type a name, and each one is added as you count. Prices and costs can wait.",
  "لسه مفيش جرد مفتوح. صاحب المحل هو اللي بيبدأه، وبعدها هتلاقيه هنا.": "No count is open yet. The owner starts one, and then you’ll find it here.",
  "اتعدّ {n} من {of}": "{n} of {of} counted", "اتعدّ {items}": "{items} counted", "لسه محدش عدّ حاجة": "Nothing counted yet",
  "عدّ: {who}": "Counted by {who}", "بدأ {when}، {branch}": "Started {when}, {branch}",
  "كمّل العد": "Go on counting", "راجع اللي اتعدّ": "Review what’s counted", "راجع الفرق": "Review differences",
  "كمّل دول": "Finish these", "كمّلهم": "Finish them", "ناقص سعر أو تكلفة.": "A price or a cost is missing.",
  "اللي فات": "Past counts", "فرق": "difference", "اتلغى": "Cancelled", "ابدأ جرد": "Start a count",
  "المحل كله": "The whole shop", "اتجرد {n} من {of} صنف": "{n} of {of} products counted",
  "آخر جرد {day}": "Last counted {day}", "{n} من {of}": "{n} of {of}", "بيتعدّ": "Counting", "كمّل": "Finish", "اجرد": "Count",

  // Starting
  "أنهي فرع؟": "Which branch?", "هتعدّ إيه؟": "What will you count?",
  "تصنيف أو رف": "A category or a shelf", "أسهل بداية: حتة صغيرة تخلص في مرة": "The easiest start: a small part, done in one go",
  "اللي لسه ما اتجردش بس": "Only what was never counted", "بيسيب اللي اتعدّ قبل كده": "Leaves out what was counted before",
  "ممكن تكمّله على كذا يوم": "You can take several days over it",
  "اللي بيعدّ يشوف رقم السيستم": "Counters see the system’s number",
  "مقفول أحسن: بيعدّ اللي قدامه، مش اللي مكتوب. انت بتشوف الفرق في المراجعة.": "Better off: they count what’s there, not what’s written. You see the differences in the review.",
  "قبل ما تبدأ": "Before you start",
  "عِدّ كل اللي قدامك. واللي عدّيته ما تسجّلش استلامه بعد كده، عشان ما يتحسبش مرتين.": "Count everything you see. Don’t record a receipt afterwards for goods you counted, or they count twice.",
  "بضاعة وصلت ولسه ما اتسجلتش؟ سجّل استلامها الأول.": "Goods arrived but not recorded? Record their receipt first.",
  "المتجهّز لطلبات الموقع شيله على جنب وما تعدّهوش: اتخصم خلاص.": "Set aside what’s packed for website orders and don’t count it: it’s already deducted.",

  // Counting
  "محفوظ": "Saved", "{n} على الجهاز": "{n} on this device", "مفيش نت": "Offline", "بيتبعت": "Sending",
  "مفيش نت. كمّل عادي: كل اللي بتعدّه محفوظ على الجهاز ده وهيتبعت لوحده لما النت يرجع.": "No connection. Carry on: everything you count is kept on this device and is sent by itself once you’re back online.",
  "المتصفح ده مش بيحفظ حاجة على الجهاز. خليك متوصل بالنت، وما تقفلش الصفحة قبل ما يبان «محفوظ».": "This browser keeps nothing on the device. Stay online, and don’t close the page until it says “Saved”.",
  "اللي عدّيته لسه على الجهاز وما اتبعتش: {why}": "What you counted is still on this device and wasn’t sent: {why}",
  "امسح أو اكتب الباركود أو الاسم": "Scan, or type a barcode or a name", "جهاز الباركود بيكتب هنا لوحده": "The barcode reader types here by itself",
  "صنف من غير باركود": "A product with no barcode",
  "امسح أول صنف، أو دوّر عليه بالاسم.": "Scan the first product, or find it by name.",
  "امسح أول صنف. مفيش عليه باركود؟ اكتب اسمه.": "Scan the first product. No barcode on it? Type its name.",
  "زوّد واحد": "One more", "نقّص واحد": "One less", "اكتب العدد": "Type the number",
  "كل اللي عدّيته منه": "All you counted of it", "الرقم ده بيحل محل اللي مسحته. ينفع كسور، زي 2.5.": "This replaces what you scanned. Fractions work, like 2.5.",
  "الباركود ما اتقراش كله. امسحه تاني.": "The barcode wasn't read in full. Scan it again.",
  "ده باركود، مش عدد.": "That’s a barcode, not a number.", "ده باركود، مش اسم.": "That’s a barcode, not a name.", "اكتب عدد، زي 12 أو 2.5.": "Type a number, like 12 or 2.5.",
  "بتعدّه من الأول. العد القديم اتلغى.": "Counting it afresh. The old count is dropped.",
  "منهم {n} عدّ: {who}. لو نفس المكان، ما تتعدّش مرتين.": "{n} of these were counted by {who}. If it’s the same place, don’t count it twice.",
  "مش من اللي بدأتوا تعدّوه. اتضاف للجرد ده.": "Not in what you set out to count. Added to this count.",
  "على السيستم": "On the system", "وريني رقم السيستم": "Show the system’s number",
  "آخر اللي اتعدّ": "Last counted", "لسه مفيش حاجة.": "Nothing yet.", "لسه ما اتبعتش": "not sent yet",
  "الصنف": "Product", "الرف": "Shelf", "عدّه": "Counted by", "الوقت": "Time", "العدد": "Count",
  "دوّر": "Find", "الباقي": "Left", "خلّصت": "I’m done",
  "دوّر على صنف": "Find a product", "الاسم أو الباركود": "Name or barcode", "مفيش صنف بالاسم ده.": "No product by that name.",
  "مش هنا؟ ضيفه صنف جديد": "Not here? Add it as new", "اتعدّ {n}": "Counted {n}",
  "لسه ما اتعدّش: {items}": "Left to count: {items}", "كله اتعدّ.": "Everything is counted.",
  "صنف جديد": "A new product", "اسم الصنف": "Product name", "زي: ماوس لاسلكي أسود": "Like: black wireless mouse", "اكتب اسم للصنف.": "Give the product a name.",
  "ضيفه، واللي بعده": "Add it, and next", "السعر بعدين. لحد ما يتكتب، الصنف مش هيتباع على الكاشير.": "The price can wait. Until it has one, it can’t be sold at the till.",
  "عندك": "You have", "ده باركوده": "It’s this one", "عِدّه": "Count it", "اتضاف: {name}، {n}": "Added: {name}, {n}",
  "استنى النت الأول": "Wait for the connection",
  "{n} من اللي عدّيته لسه على الجهاز ده. أول ما النت يرجع هيتبعت لوحده، وساعتها قول خلّصت.": "{n} of your counts are still on this device. They’re sent by themselves once you’re online; say you’re done then.",
  "خلّصت عد؟": "Done counting?", "أيوه، خلّصت": "Yes, I’m done",
  "لسه ما اتعدّش: {items}. ينفع تكمّل في يوم تاني.": "Not counted yet: {items}. You can go on another day.",
  "تمام. صاحب المحل هيراجع.": "Done. The owner will review it.",
  "ما اتحسبوش": "Not counted in", "شيلهم من هنا": "Clear these",
  "الجرد ده اتقفل. اللي اتعدّ بعد كده محفوظ في المحضر، بس مش محسوب.": "This count is closed. What was counted after that is kept in its record but doesn’t change the stock.",
  "حد تاني": "someone else",
  "على الجهاز ده عدّ لسه ما اتبعتش: {who} ({n}). هيتبعت لوحده لما حساب {who} يتفتح على الجهاز ده.": "This device holds counts that weren’t sent: {who} ({n}). They’re sent by themselves once {who} signs in on this device.",
  "الحساب ده مفتوح على جهاز تاني في نفس الجرد: {phone}. اللي بيتعدّ على الاتنين بيتجمع، فما تعدّوش نفس المكان مرتين.": "This account is open on another device in the same count: {phone}. What both count is added up, so don’t count the same place twice.",
  "اتطلب يتعدّ من الأول قبل ما عدّك يوصل، فما اتحسبش. عِدّه تاني.": "A recount was asked for before your count arrived, so it doesn’t count. Count it again.",
  "اللي بتعدّه": "Counting", "من غير كود": "No code",

  // The review
  "بصّ على دول الأول": "Look at these first", "عِدّه تاني": "Recount", "التفاصيل": "Details", "الرقم صح": "It’s right", "من مكانين": "Two places",
  "اتباع منه بعد العد أكتر من اللي اتعدّ. غالباً في منه في مكان تاني.": "More sold since the count than was counted. There’s probably more of it elsewhere.",
  "اتباع منه وانتو بتعدّوه، فالعد مش مؤكد. مش هيتعتمد غير لو عدّيته تاني أو قلت إن العد صح.": "Some sold while it was being counted, so the count isn’t certain. It’s left out unless you recount it or say the count is right.",
  "مكتوب {n}. الرقم ده صح؟": "It says {n}. Is that right?", "عدّيتوا {n}، والمفروض {expected}. الرقم ده صح؟": "Counted {n}, expected {expected}. Is that right?",
  "{list}. لو من مكانين يبقوا {n}، ولو نفس المكان عِدّه تاني.": "{list}. If from two places, that’s {n}; if the same place, recount.",
  "{who} عدّ {n}": "{who} counted {n}",
  "ناقص سعر أو تكلفة: {items}": "Without a price or a cost: {items}", "ينفع بعد الاعتماد.": "This can wait until after you approve.",
  "من غير سعر: {items}. مفيش بيع على الكاشير لحد ما تكتبه.": "Without a price: {items}. No sale at the till until you write it.",
  "من غير تكلفة: {items}. القيمة مش محسوبة لسه.": "Without a cost: {items}. The value isn’t counted yet.",
  "جهاز لسه ما خلّصش عد": "A phone hasn’t finished counting", "أجهزة لسه ما خلّصتش عد": "Some phones haven’t finished counting",
  "اللي لسه عليها مش داخل في الأرقام دي. لو اعتمدت من غيرها، الرصيد ممكن يطلع ناقص. الأحسن تفتح الجرد وهي متوصلة بالنت وتدوس «خلّصت».": "What is still on them isn’t in these numbers. Approve without them and your stock may come out short. Better to open the count there, online, and tap “I’m done”.",
  "آخر اتصال {when}": "Last heard from {when}", "عليه {n} ما اتبعتش": "{n} counts not sent", "لسه ما وصلش منه حاجة": "Nothing from it has arrived",
  "قلت مفيش منهم، وفيه جهاز لسه ما خلّصش": "You said none left, and a phone hasn’t finished",
  "ممكن يكونوا معدودين عليه. مش هيتصفّر غير اللي تأكّده هنا، واحد واحد.": "They may be counted on it. Only the ones you confirm here, one by one, go to zero.",
  "مش معروف لو فيه جهاز لسه ما خلّصش": "There may be a phone that hasn’t finished",
  "الجرد ده بدأ قبل ما السيستم يعرف الأجهزة اللي بتعدّ. اسأل كل اللي عدّوا: يفتحوا الجرد وهم متوصلين بالنت لحد ما يبان «محفوظ»، وبعدها اعتمد.": "This count started before the system knew which phones are counting. Ask everyone who counted to open it online until it says “Saved”, then approve.",
  "الجرد ده بدأ قبل ما السيستم يعرف الأجهزة اللي بتعدّ. حدّث الصفحة وبصّ عليه، وبعدها اعتمد.": "This count started before the system knew which phones are counting. Refresh the page, look at it, then approve.",
  "قلت مفيش منهم، وممكن يكون فيه جهاز لسه ما خلّصش": "You said none left, and a phone may not have finished",
  "هوافق من غير أي عدّ لسه ما وصلش": "I approve without any count that hasn’t arrived", "أجهزة ما خلّصتش": "Phones not finished", "مش معروف": "Not known",
  "فعلاً مفيش": "Really none", "هوافق من غير اللي عليه": "I approve without what’s on it", "هوافق من غير اللي عليهم": "I approve without what’s on them",
  "اللي هيوصل بعد كده مش هيغيّر الرصيد.": "What arrives later won’t change the stock.",
  "اللي عدّيته على الجهاز ده لسه ما وصلش. استنى النت واعتمد تاني.": "What you counted on this device hasn’t arrived yet. Wait for the connection and approve again.",
  "وصل جديد بعد ما فتحت المراجعة. بصّ عليه واعتمد تاني.": "Something new arrived since you opened the review. Look at it and approve again.",
  "فيه جهاز لسه ما خلّصش عد. حدّث الصفحة وشوف مين، وبعدها اعتمد.": "A phone hasn’t finished counting. Refresh the page to see whose, then approve.",
  "، ": ", ", "{who} ({phone})": "{who} ({phone})", "آيفون": "iPhone", "آيباد": "iPad", "موبايل أندرويد": "Android phone", "تابلت أندرويد": "Android tablet", "كمبيوتر": "computer", "جهاز": "device",
  "اللي عندك": "What you have", "اتعدّوا لأول مرة": "Counted for the first time", "التكلفة": "Cost", "الإجمالي": "Total", "من غير تكلفة لسه": "No cost yet",
  "التكلفة {cost}": "Cost {cost}", "شوف الـ{n} كلهم": "See all {n}",
  "الفرق، الأكبر الأول": "Differences, biggest first", "مفيش ولا فرق. كل اللي اتجرد قبل كده مطابق.": "No differences. Everything counted before matches.",
  "عدّيتوا {n}، والمفروض {expected}": "Counted {n}, expected {expected}", "المفروض وقت العد": "Expected at the time", "الفرق": "Difference", "القيمة": "Value",
  "عدّه اتنين": "Counted by two people", "اتباع منه بعد العد على طول": "One sold right after the count", "مفيش منه": "None left",
  "هتسيبهم زي ما هم": "Left as they are", "اتسابوا زي ما هم": "Left as they were", "رجّعه": "Put it back",
  "محدش عدّ: {items}": "Nobody counted: {items}",
  "عِدّهم في أي وقت. لحد ساعتها بيتباعوا عادي.": "Count them any time. Until then they sell as usual.",
  "هيفضلوا زي ما هم. مش هيتصفّروا لوحدهم.": "They stay as they are. They aren’t set to zero by themselves.",
  "قلت إن مفيش من: {items}.": "You said there are none of: {items}.",
  "شوفهم وقول لو حاجة خلصت": "See them, and say if any ran out", "كمّل عدّهم": "Count them",
  "حاجة منهم خلصت؟": "Did any of these run out?", "علّم على اللي مفيش منه خالص. الباقي هيفضل زي ما هو.": "Tick the ones with none left. The rest stay as they are.",
  "على السيستم {n}": "{n} on the system",
  "لما تعتمد": "When you approve", "قيمة اللي عندك": "Value of what you have", "أول مرة": "First time", "ناقص": "Short", "زيادة": "Over", "صافي الفرق": "Net difference", "مطابق": "Matching",
  "أول جرد بيبقى رصيد أول المدة، مش مكسب.": "A first count becomes your opening stock, not a gain.",
  "ده اللي عندي": "This is what I have", "اعتمد الجرد": "Approve the count", "لسه مفيش عدّ يتراجع.": "Nothing to review yet.",
  "ده اللي عندك؟": "Is this what you have?", "تعتمد الجرد؟": "Approve the count?", "أيوه، اعتمد": "Yes, approve", "اعتمد": "Approve",
  "هيتسجل {items} بالعدد اللي عدّيتوه.": "{items} recorded with the quantities you counted.",
  "هيتسجل {items} بالعدد اللي عدّيتوه، والقيمة {value}.": "{items} recorded with the quantities you counted, worth {value}.",
  "لسه ما اتجردش: {items}. البيع شغال عادي.": "Not counted yet: {items}. Selling goes on as usual.",
  "أرقام شكلها غلط: {items}. بصّ عليها قبل ما تعتمد.": "Numbers that look wrong: {items}. Check them before you approve.",
  "رصيد {items} هيتعدّل.": "Stock of {items} changes.", "هيتسجل رصيد أول المدة لـ{items}.": "Opening stock is recorded for {items}.", "هيفضل زي ما هو: {items}.": "Left as it is: {items}.",
  "بيتسجل باسمك وما بيتمسحش. لو طلع رقم غلط، اجرد الصنف تاني.": "It’s recorded under your name and can’t be deleted. If a number turns out wrong, count that product again.",
  "الغي الجرد": "Cancel this count", "تلغي الجرد؟": "Cancel this count?", "أيوه، الغيه": "Yes, cancel it",
  "الرصيد مش هيتغيّر، واللي اتعدّ مش هيتحسب. الأصناف الجديدة هتفضل موجودة.": "Stock doesn’t change and what was counted isn’t used. New products stay.",
  "عندك دلوقتي": "You have now", "العد": "Counted", "المفروض وقتها": "Expected then",
  "{who}: كتب {n}": "{who} typed {n}", "{who}: مسح {n}": "{who} scanned {n}", "اتباع {n}": "Sold {n}", "{what} {n}": "{what} {n}", "فاتورة {ref}": "invoice {ref}",
  "البيعة حصلت بين عدّتين، فمش معروف هي قبل ولا بعد. عِدّه تاني أضمن.": "The sale fell between two counts, so we can’t tell which came first. Recounting is safer.",
  "اللي اتحرك بعد العد محسوب: عندك منه {n}.": "What moved after the count is allowed for: you have {n}.",
  "لما تعتمد، رصيده هيبقى {n}.": "Once approved, its stock will be {n}.", "العد صح": "The count is right", "سيبه زي ما هو": "Leave it as it is",

  // The record
  "جرد رقم {n}": "Count no. {n}", "بقى عندك رصيد": "You have your stock", "الجرد اتعتمد": "The count is approved",
  "{items}. القيمة لما تكتب التكلفة.": "{items}. Their value comes with their cost.",
  "{items}، القيمة {value}.": "{items}, worth {value}.",
  "رصيد {items} اتظبط على اللي عدّيتوه، ناقص اللي اتباع بعد العد.": "Stock of {items} is now what you counted, less what sold after the count.",
  "اللي اتغيّر": "What changed", "مفيش فرق": "No differences", "كل اللي اتجرد قبل كده طلع مطابق.": "Everything counted before matched.",
  "اللي اتجرد": "What", "اتعتمد": "Approved", "رصيد أول المدة": "Opening stock", "ما اتعدّش": "Not counted", "وصل متأخر: {items}": "Arrived late: {items}",
  "وصل بعد ما الجرد اتقفل": "Arrived after the count was closed", "اتعتمد من غير اللي على": "Approved without",
  "محفوظ هنا وما غيّرش الرصيد. لو الكمية موجودة فعلاً، اجرد الصنف تاني.": "Kept here, and stock didn’t change. If the quantity is really there, count the product again.",
  "ما كانش معدود": "Wasn’t counted", "كان معدود {n}": "Was counted {n}", "باللي وصل": "with what arrived",
  "اطبع المحضر": "Print the record", "كمّل الباقي": "Go on with the rest", "اتجرد {n} من {of} صنف في المحل.": "{n} of the shop’s {of} products are counted.",
  "اجرد {what}": "Count {what}", "كمّل {what}": "Finish {what}", "مش دلوقتي": "Not now", "الجرد ده اتلغى. الرصيد ما اتغيّرش.": "This count was cancelled. Stock didn’t change.",

  // Prices and costs that waited
  "ارجع للجرد": "Back to stocktakes",
  "باقي {items}": "{items} left", "كله كمل": "All done", "كله كامل": "All complete", "كل اللي اتعدّ ليه سعر وتكلفة.": "Everything counted has a price and a cost.",
  "كل صنف ليه سعر. الناقص تكلفة بس.": "Every product has a price. Only costs are missing.", "بيتحفظ وانت بتكتب.": "Saved as you type.",
  "سعر البيع": "Selling price", "العدد {n}": "Quantity {n}", "اكتب رقم، زي 120 أو 99.5.": "Type a number, like 120 or 99.5.",
});

const NF = new Intl.NumberFormat("en-US", { maximumFractionDigits: 3 });
const MONEY = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 });
const PIECES = new Set(["عدد", "قطعة", "قطعه", "حبة", "وحدة"]); // as stocktake/approval.py
/** Keeps an Arabic name or a shelf code from pulling the numbers beside it out of order in English. */
const apart = (s: string): string => `\u2068${s}\u2069`;
export const num = (v: string | number): string => NF.format(Number(D(v).toDecimalPlaces(3)));

export function useWords() {
  const x = useErpText();
  /** «3 أصناف»: a number of products, as Arabic counts them. */
  const items = (n: number): string =>
    n === 1 ? x.t("صنف واحد") : n === 2 ? x.t("صنفين") : x.tf(n % 100 >= 3 && n % 100 <= 10 ? "{n} أصناف" : "{n} صنف", { n: num(n) });
  const money = (v: string | number): string => `${MONEY.format(Number(D(v).toDecimalPlaces(2)))} ${x.en ? "EGP" : "ج.م"}`;
  /** A value of nothing means nobody wrote a cost, not that it is worth 0. */
  const worth = (v: string): string => (Number(v) ? money(v) : x.t("من غير تكلفة لسه"));
  const name = (p: { name: string; name_en: string | null }): string => x.named(p.name, p.name_en);
  /** Its unit, unless it is just pieces: a bare number says that. */
  const unit = (p: { unit: string | null }): string => (p.unit && !PIECES.has(p.unit.trim()) ? p.unit : "");
  const names = (list: string[]): string => list.map(apart).join(x.t(" و"));
  const shelf = (n: string | null | undefined): string => (n ? x.tf("رف {shelf}", { shelf: apart(n) }) : "");
  const title = (s: Pick<Stocktake, "scope" | "shelf" | "category_name" | "category_name_en">): string =>
    s.scope === "category" ? x.named(s.category_name ?? "", s.category_name_en) : s.scope === "shelf" ? shelf(s.shelf)
      : x.t(s.scope === "uncounted" ? "اللي لسه ما اتجردش" : "كل المحل");
  const KINDS: { [k in PhoneKind]: string } = { iphone: "آيفون", ipad: "آيباد", android: "موبايل أندرويد", android_tablet: "تابلت أندرويد", computer: "كمبيوتر", unknown: "جهاز" };
  const phone = (kind: PhoneKind): string => x.t(KINDS[kind] ?? "جهاز");
  /** The time, and the day too when it isn't today. */
  const when = (at: string): string => (new Date(at).toDateString() === new Date().toDateString() ? formatTime(at) : dateTime(at));
  return { ...x, phone, when, items, money, worth, name, names, shelf, title, unit };
}
