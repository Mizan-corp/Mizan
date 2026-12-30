// Batches and expiry in English: Arabic first (the key), English beside it (lib/erpStrings).
import { addErpStrings, useErpText } from "@app/lib/erpStrings";
import { qty as fq } from "@/lib/format";
import { countForm } from "@app/lib/countForm";

addErpStrings({
  // How many have no date
  "صنف واحد": "1 product", "صنفين": "2 products", "{n} أصناف": "{n} products", "{n} صنف": "{n} products",
  "قطعة واحدة": "1 piece", "قطعتين": "2 pieces", "{n} قطع": "{n} pieces", "{n} قطعة": "{n} pieces",
  "{items} في الفرع من غير تاريخ صلاحية": "{items} in the branch with no expiry date",
  "{items} ({pieces}) من غير تاريخ صلاحية": "{items} ({pieces}) with no expiry date",
  "{items} ({pieces}) في الفرع من غير تاريخ صلاحية": "{items} ({pieces}) in the branch with no expiry date",
  "كل الفروع": "All branches",
  "{items} ({pieces}) من غير تاريخ صلاحية، فمش محسوبين في المنتهي ولا اللي قرّب ينتهي.": "{items} ({pieces}) have no expiry date, so they aren’t counted as expired or expiring.",
  "اكتب التواريخ": "Write the dates",
  "الجرد بيسجّل العدد من غير تاريخ. اكتب رقم التشغيلة والتاريخ من على العلبة.": "A count records how many there are, without dates. Copy the batch number and date from the box.",

  // The list
  "من غير تاريخ": "No date",
  "بيتباعوا عادي بعد اللي ليه تاريخ، والكاشير بيتقال له يبص على العلبة. المراقب مش بيتصرف قبل ما تكتبهم.": "They are sold as usual, after the ones with a date, and the cashier is told to check the box. A controlled one isn’t dispensed until you write them.",
  "امسح العلبة أو ابحث بالاسم": "Scan the box or search by name",
  "كل اللي في المخزن ليه تاريخ صلاحية": "Everything in stock has an expiry date", "مفيش حاجة من غير تاريخ بالاسم ده": "Nothing without a date by that name",
  "اكتب التاريخ": "Write the date", "مراقب: مش بيتصرف قبل ما تكتبهم": "Controlled: not dispensed until you write them", "محجوز": "On hold",
  "رقم التشغيلة": "Batch number", "تاريخ الصلاحية": "Expiry date", "الكمية من التشغيلة دي": "How many are of this batch",
  "من {n}. لو فيه تشغيلات تانية، اكتب عدد دي بس.": "Out of {n}. If there are other batches, write only this one’s number.",
  "احفظ": "Save", "الغي": "Cancel",
  "اكتب رقم التشغيلة": "Write the batch number", "اكتب تاريخ الصلاحية": "Write the expiry date",
  "اكتب عدد من 1 لـ {n}": "Write a number from 1 to {n}", "اكتب عدد أكبر من صفر، ومش أكتر من {n}": "Write a number above zero and no more than {n}",
  "اتسجّلت التشغيلة {batch}.": "Batch {batch} is recorded.", "اتسجّلت التشغيلة {batch}. فاضل {n} من غير تاريخ.": "Batch {batch} is recorded. {n} still have no date.",
  "اللي بعده": "Next", "صفحة {n} من {of}": "Page {n} of {of}",
});

const ITEMS = ["صنف واحد", "صنفين", "{n} أصناف", "{n} صنف"], PIECES = ["قطعة واحدة", "قطعتين", "{n} قطع", "{n} قطعة"];

/** «12 صنف» and «45 قطعة», in the ERP's language. */
export function useAmounts() {
  const words = useErpText({ "اللي فات": "Previous" }), { tf } = words;
  const say = (forms: string[]) => (n: number | string) => tf(forms[Number.isInteger(Number(n)) ? countForm(Number(n)) : 3]!, { n: fq(n) });
  return { ...words, items: say(ITEMS), pieces: say(PIECES) };
}
