// Transfers in English (lib/erpStrings): Arabic first, as the key. Numbers and names are the stocktake's.
import { dateTime, dayMonth, formatTime, moneyEGP } from "@/lib/format";
import { addErpStrings } from "@app/lib/erpStrings";
import { num, useWords as useShared } from "../stocktake/words";
import type { Row, Status } from "./api";

addErpStrings({
  "التحويلات": "Transfers", "البضاعة اللي بتتنقل بين فروعك.": "Goods moving between your branches.", "تحويل جديد": "New transfer",
  "التحويلات ما فتحتش": "The transfers didn’t open", "التحويل ما فتحش": "The transfer didn’t open", "ارجع للتحويلات": "Back to transfers",

  // The list
  "محتاج قرارك": "Needs your decision", "مستني قرار الإدارة": "Waiting for a manager’s decision",
  "شوف وقرّر": "Look and decide", "التفاصيل": "Details", "جاية لك": "Coming to you", "من {place}": "From {place}", "مع {who}": "with {who}", "على {who}": "with {who}",
  "استلم": "Receive", "طلبات الفروع": "Requests from branches", "{place} طالب {items}": "{place} asks for {items}", "جهّزها": "Prepare it",
  "و{items} كمان": "and {items} more",
  "في الطريق": "On the way", "بضاعتك اللي لسه ما وصلتش: {value}": "Yours, not arrived yet: {value}",
  "هات الأقدم": "Show older ones",
  "لسه مفيش تحويلات": "No transfers yet", "لما تنقل بضاعة من مكان لمكان، هتلاقيها هنا.": "When you move goods from one place to another, they appear here.",
  "وصل زيادة {n} من {name}": "{n} more {name} arrived than were sent", "زيادة {n} من {name}": "{n} extra {name}", "ناقص {n} من {name}": "{n} × {name} missing",
  "وصل جزء": "Part arrived", "محتاج قرار": "Needs a decision", "وصل": "Arrived", "وصل ناقص": "Arrived short", "اتلغى": "Cancelled",

  // Sending
  "من": "From", "إلى": "To", "البضاعة": "Goods", "امسح الباركود أو اكتب الاسم": "Scan a barcode or type a name",
  "مفيش صنف بالاسم ده.": "No product by that name.", "مفيش صنف بالباركود ده.": "No product has this barcode.", "ما اتزودش. اكتب كمية «{name}» الأول.": "Not added. Enter the quantity of “{name}” first.", "ده خدمة، ومالهاش مخزون.": "That’s a service: it has no stock.",
  "المتاح {n}": "{n} available", "لسه ما اتجردش هنا": "Not counted here yet",
  "لازم نعرف فيه كام هنا قبل ما يتنقل.": "We need to know how many are here before moving any.", "اكتب فيه كام": "Enter how many",
  "المتاح {n} بس.": "Only {n} there.", "خليها {n}": "Make it {n}", "الكمية": "Quantity", "شيل": "Remove",
  "مين هياخدها؟": "Who is taking them?", "اسم السواق أو الموظف": "The driver’s or employee’s name",
  "لو نقصت حاجة، هيبان إنها كانت معاه. لو سيبتها فاضية هتبقى على {who}.": "If something is missing, the record says they had it. Left empty, it says {who}.",
  "محدش في الفرع ده يقدر يأكد الاستلام. اللي بيدير الفرعين يقدر.": "Nobody in that branch may confirm what arrives. Whoever manages both branches can.",
  "ابعتها": "Send it", "وصلت خلاص": "Already there", "انقلها دلوقتي": "Move it now", "هتوصل بعدين": "Arrives later",
  "اتبعتت. {place} هيستلمها.": "Sent. {place} will receive them.", "اتنقلت لـ{place}.": "Moved to {place}.",
  "فيه كام دلوقتي في {place}؟": "How many are in {place} now?", "عِدّه قبل ما تطلّع منه.": "Count before you take any out.", "سجّل": "Save",
  "العدد ده محتاج موافقة المدير.": "This count needs a manager’s approval.",
  "التحويل بيبقى بين مكانين. ضيف فرع أو مخزن تاني الأول.": "A transfer is between two places. Add another branch or store first.",

  "الطلب ده مبقاش مستني تجهيز.": "This request no longer waits to be prepared.", "ممكن يكون اتبعت أو اتلغى.": "It may have been sent or cancelled.",
  "الطلب ده بيجهّزه اللي شغال في {place}.": "Whoever works in {place} prepares this request.",

  // Receiving
  "استلم البضاعة": "Receive the goods", "اتبعت {n}": "{n} sent", "أقل": "Fewer", "أكتر": "More", "اللي وصل من {name}": "Arrived: {name}",
  "بعتها {who}، {when}، مع {carrier}. عِدّها، وغيّر الرقم لو مختلف.": "Sent by {who}, {when}, with {carrier}. Count them, and change a number if it’s different.",
  "بعتها {who}، {when}. عِدّها، وغيّر الرقم لو مختلف.": "Sent by {who}, {when}. Count them, and change a number if it’s different.",
  "الصنف ده اتجرد هنا {when}، بعد ما اتبعت. العد كان فيه البضاعة دي؟": "This product was counted here on {when}, after it was sent. Were these goods in that count?",
  "اكتب كمية أكبر من صفر، أو شيل الصنف.": "Enter more than zero, or remove the product.", "اكتب وصل كام. لو موصلش حاجة، اكتب صفر.": "Enter how many arrived. If none did, enter 0.",
  "«{name}» بيتعد بالواحدة. اكتب رقم من غير كسور.": "{name} is counted by the piece. Enter a whole number.",
  "أيوه، اتعدّت": "Yes, counted", "لأ": "No", "ناقص {n}": "{n} missing", "زيادة {n}": "{n} extra",
  "ناقص من {items}.": "{items} short.", "الباقي لسه جاي، ولا ده كل اللي وصل؟": "Is the rest still coming, or is this all there is?",
  "ده كل اللي وصل": "This is all of it", "موصلش حاجة": "Nothing arrived", "الباقي لسه جاي": "The rest is coming",
  "زيادة في {items}.": "{items} over.", "الزيادة هتستنى قرار الإدارة قبل ما تتباع.": "The extra waits for a manager before it can be sold.",
  "استلمتها": "Received", "وصل كله": "All of it arrived",
  "اتسجل. الإدارة هتشوف الفرق.": "Recorded. A manager will look at the difference.", "استلمتها. بقت في رصيد الفرع.": "Received. They’re in the branch’s stock now.",
  "استلمتها. لسه ما اتجردش في الفرع: {items}. الكمية هتبان بعد الجرد.": "Received. Not counted in this branch yet: {items}. The quantity shows after a count.",
  "مفيش نت. الأرقام اللي كتبتها هنا، وتقدر تستلم لما النت يرجع.": "No connection. The numbers you typed stay here, and you can receive once you’re back online.",

  // One transfer
  "كانت مع {who}": "{who} had it", "مش محسوبة في رصيد أي فرع لحد ما تقرر.": "In no branch’s stock until you decide.", "قرّر": "Decide",
  "الصنف": "Product", "اتبعت": "Sent", "رجع {n}": "{n} back", "اتشطب {n}": "{n} written off", "في الطريق {n}": "{n} on the way", "تشغيلة {n}": "Batch {n}",
  "مين عمل إيه": "Who did what", "مع": "Carried by", "قيمة اللي ما وصلش": "Value not arrived", "اطبع الإذن": "Print the note",
  "الغي التحويل": "Cancel the transfer", "رجّع الباقي": "Take back the rest", "رجّعها": "Send them back", "طلب": "Request",
  "اللي لسه ما اتجردش وصل واتسجل، ورصيده في {place} هيبان بعد أول جرد.": "What arrived but was never counted is recorded. Its stock in {place} shows after the first count.",
  "اللي لسه ما اتجردش وصل واتسجل، ورصيده في {place} هيبان لما تكتب فيه كام.": "What arrived but was never counted is recorded. Its stock in {place} shows once you enter how many there are.",
  "عِدّ كل اللي في الفرع منه، واللي وصل معاه.": "Count all the branch has of it, including what just arrived.",
  "بعت البضاعة": "sent the goods", "نقل البضاعة واستلمها": "moved the goods and received them", "استلم الكل": "received everything", "استلم، ووصل زيادة {items}": "received, and {items} came extra", "{said}، ووصل زيادة {items}": "{said}, and {items} came extra",
  "استلم جزء، والباقي جاي": "received part; the rest is coming", "استلم، وقال إن ده كل اللي وصل": "received, and said this is all that came",
  "رجّع البضاعة": "took the goods back", "قال إنه وصل": "said it had arrived", "رجّعه للمكان اللي طلع منه": "put it back where it came from",
  "شطبه: ضاع أو اتكسر": "wrote it off as lost or broken", "زوّده على اللي اتبعت": "added it to what was sent", "قال إن الزيادة غلط في العد": "said the extra was miscounted",
  "المسؤول: {who}": "Responsible: {who}",

  // Before a count
  "فيه بضاعة جاية للفرع ده": "Goods are on their way to this branch", "{items} من {place}": "{items} from {place}",
  "لو وصلت، استلمها الأول. لو لسه، ما تعدّهاش.": "If they have arrived, receive them first. If not, don’t count them.", "استلمها": "Receive them",

  // Asking another branch
  "اطلب بضاعة": "Ask for goods", "أوامر تانية": "More actions", "هتطلب من": "Ask", "توصل لـ": "Deliver to", "محتاج إيه؟": "What do you need?", "ابعت الطلب": "Send the request",
  "فيه كفاية هناك": "Enough there", "الموجود هناك أقل من كده": "Fewer than that there", "الطلب اتبعت. هيوصلك الرد هنا.": "Request sent. The answer will show here.",
  "طلباتك": "Your requests", "مستني الموافقة": "Waiting for approval", "بيتجهّز": "Being prepared", "اترفض": "Refused", "اتبعت لك": "Sent to you",
  "محتاج موافقتك": "Needs your approval", "شوف الطلب": "See the request", "الطلب ما فتحش": "The request didn’t open", "طلب {place}": "{place} request",
  "{who} طلبها، {when}": "{who} asked, {when}", "طلب {n}": "{n} asked", "أقل من المطلوب بـ{n}": "{n} fewer than asked", "هيتبعت من {name}": "To send: {name}",
  "{who} هيشوف الكميات اللي وافقت عليها.": "{who} will see the quantities you approve.", "ارفض": "Refuse", "وافقت على الطلب.": "Request approved.",
  "ترفض الطلب؟": "Refuse the request?", "ليه؟": "Why?", "{who} هيقرا السبب.": "{who} will read the reason.", "ارفض الطلب": "Refuse it", "الطلب اترفض.": "Request refused.",
  "اتطلب": "Asked", "اتوافق على": "Approved", "طلب البضاعة": "asked for the goods", "وافق على الطلب": "approved the request", "وافق، وقلّل كمية {items}": "approved it, with less of {items}",
  "رفض الطلب": "refused the request", "لغى الطلب": "cancelled the request", "ليه اترفض": "Why it was refused", "الغي الطلب": "Cancel the request", "تلغي الطلب؟": "Cancel the request?", "اطلبها تاني": "Ask again", "الطلب اتلغى.": "Request cancelled.",

  // Boxes
  "مش بيتباع لحد ما يوصل": "can’t be sold until it arrives", "كل اللي نعرفه عندك": "All we know you have", "كل اللي عندك": "All you have",
  "تلغي التحويل؟": "Cancel the transfer?", "ترجّع الباقي؟": "Take back the rest?",
  "{items} هيرجعوا لرصيد {place}. تأكد إن البضاعة عندك فعلًا.": "{items} go back to the stock of {place}. Make sure you really have them.",
  "الغيه": "Cancel it", "لأ، سيبه": "No, leave it", "البضاعة رجعت للرصيد.": "The goods are back in stock.",
  "وصل {place}": "It reached {place}", "اتلقى بعد الاستلام. هيزيد في رصيده.": "Found after receiving. It joins that stock.",
  "لسه في {place} أو رجع له": "It’s still at {place}, or came back", "هيرجع لرصيده.": "It goes back to that stock.",
  "ضاع أو اتكسر": "Lost or broken", "{value} تتسجل خسارة، والقرار باسمك.": "{value} is recorded as a loss. The decision is in your name.",
  "تتسجل خسارة، والقرار باسمك.": "Recorded as a loss. The decision is in your name.",
  "{place} بعت أكتر من المكتوب": "{place} sent more than it wrote", "{n} يتنقلوا من رصيده لـ{place}.": "{n} move from its stock to {place}.",
  "غلط في العد": "It was miscounted", "مفيش رصيد بيتغير.": "No stock changes.",
  "مين المسؤول؟": "Who is responsible?", "{who}، كانت معاه": "{who}, who had it", "{who}، بعت": "{who}, sent", "{who}، استلم": "{who}, received", "محدش": "Nobody",
  "ملاحظة": "Note", "سجّل القرار": "Record the decision", "القرار اتسجل باسمك.": "Decision recorded in your name.",

  // The pages transfers left
  "نقل البضاعة بين الفروع وطلبها بقوا في صفحة لوحدهم.": "Moving goods between branches, and asking for them, has a page of its own.", "افتح التحويلات": "Open transfers",
});

export const STATUS: Record<Status, string> = { sent: "في الطريق", partly: "وصل جزء", short: "محتاج قرار", received: "وصل", less: "وصل ناقص", cancelled: "اتلغى" };

const PLACE = /^(ال)?(فرع|مخزن|معرض|محل)(\s|$)/;
/** «فرع المعادي», but «المخزن الرئيسي» and an English name as they are (platform/permissions/branches.py says it the same way). */
export const placeIn = (en: boolean, name: string): string => (en || PLACE.test(name) || !/[\u0600-\u06ff]/.test(name) ? name : `فرع ${name}`);

export function useWords() {
  const x = useShared();
  const place = (p: { name: string }): string => `\u2068${placeIn(x.en, p.name)}\u2069`;
  const apart = (s: string | null | undefined): string => `\u2068${s ?? ""}\u2069`;
  /** Who has the goods on the way: whoever took them, else whoever sent them. */
  const holder = (r: Pick<Row, "carrier" | "sent_by">): string => apart(r.carrier || r.sent_by);
  /** Words that say something else on another screen of the app, whose English is one table. */
  const own = { past: x.en ? "Past transfers" : "اللي فات", back: x.en ? "Take it back" : "رجّعه", yes: x.en ? "Approve" : "وافق" };
  /** «28 ديسمبر، 9:40 ص»; the year too, when it isn't this one. */
  const when = (at: string): string => (new Date(at).getFullYear() === new Date().getFullYear() ? `${dayMonth(at)}${x.en ? ", " : "، "}${formatTime(at)}` : dateTime(at));
  /** A quantity with its unit, unless it is just pieces. */
  const much = (n: string | number, p: { unit: string }): string => `${num(n)} ${x.unit(p)}`.trim();
  return { ...x, num, place, apart, holder, own, when, much, money: moneyEGP };
}
