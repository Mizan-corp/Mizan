// The HR screens' language: each line holds its Arabic and its English.
import { useI18nStore } from "@/i18n";

/** One line in both languages; the page's is the one shown. */
export type Say = (ar: string, en: string) => string;

export function useText(): { en: boolean; L: Say } {
  const en = useI18nStore((s) => s.locale) === "en";
  return { en, L: (ar, english) => (en ? english : ar) };
}

/** What the server writes beside a day: how it is said in Arabic when that is otherwise, and in English. The manager's own words («[…]») stay as typed. */
const DAY_NOTES: [RegExp, ar: string | null, en: string][] = [
  [/^قبل تاريخ التعيين$/, null, "before the start date"],
  [/^بعد آخر يوم شغل$/, null, "after the last day"],
  [/^عطلة أسبوعية$/, null, "weekly day off"],
  [/^غياب$/, null, "absent"],
  [/^لم يتم تسجيل حضور اليوم$/, null, "no attendance yet today"],
  [/^شيفت مؤقت: (.*)$/, null, "shift for the day: $1"],
  [/^إجازة مدفوعة$/, null, "paid leave"],
  [/^إجازة \(تجاوز الحد (\d+) أيام\)$/, null, "unpaid leave (over $1 days)"],
  [/^مأمورية عمل$/, null, "work errand"],
  [/^لم يسجل دخول$/, "ماسجّلش حضور، اتحسب من أول الوردية", "no check-in, counted from the shift's start"],
  [/^لم يسجل خروج$/, "ماسجّلش انصراف، اتحسب لآخر الوردية", "no check-out, counted to the shift's end"],
  [/^افتراض دخول وخصم ([\d.]+) ساعة$/, "ماسجّلش حضور، اتحسب من أول الوردية واتخصم {hours}", "no check-in, counted from the shift's start, {hours} deducted"],
  [/^افتراض خروج وخصم ([\d.]+) ساعة$/, "ماسجّلش انصراف، اتحسب لآخر الوردية واتخصم {hours}", "no check-out, counted to the shift's end, {hours} deducted"],
  [/^افتراض خروج مبكر (\d+) ساعة$/, "ماسجّلش انصراف، واتخصم {hours} مرتين", "no check-out, {hours} deducted twice"], // months approved before it was taken once
  [/^عذر \(إلغاء التأخير\)$/, null, "excused lateness"],
  [/^عذر \(إلغاء الانصراف المبكر\)$/, null, "excused early leave"],
  [/^عذر$/, null, "excused"],
  [/^قيد العمل$/, null, "still at work"],
  [/^إلغاء الإضافي$/, null, "overtime cancelled"],
];
/** A day of someone with no shift is counted whole. */
const NO_SHIFT: Record<string, [ar: string, en: string]> = {
  "لم يسجل دخول": ["ماسجّلش حضور، اتحسب يوم كامل", "no check-in, counted as a whole day"],
  "لم يسجل خروج": ["ماسجّلش انصراف، اتحسب يوم كامل", "no check-out, counted as a whole day"],
};

function hours(n: string, en: boolean): string {
  if (en) return `${n} hour${+n === 1 ? "" : "s"}`;
  return +n === 1 ? "ساعة واحدة" : +n === 2 ? "ساعتين" : `${n} ${+n >= 3 && +n <= 10 && Number.isInteger(+n) ? "ساعات" : "ساعة"}`;
}

export function dayNote(note: string, en: boolean, noShift = false): string {
  if (!note) return note;
  return note.split(" / ").map((part) => {
    if (noShift && NO_SHIFT[part]) return NO_SHIFT[part][en ? 1 : 0];
    const known = DAY_NOTES.find(([kept]) => kept.test(part)), words = known && known[en ? 2 : 1];
    return words ? part.replace(known[0], words).replace("{hours}", hours(part.match(known[0])![1] ?? "", en)) : part;
  }).join(" / ");
}
