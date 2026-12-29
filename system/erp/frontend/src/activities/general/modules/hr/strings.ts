// The HR screens' language: each line holds its Arabic and its English.
import { useI18nStore } from "@/i18n";

/** One line in both languages; the page's is the one shown. */
export type Say = (ar: string, en: string) => string;

export function useText(): { en: boolean; L: Say } {
  const en = useI18nStore((s) => s.locale) === "en";
  return { en, L: (ar, english) => (en ? english : ar) };
}

/** What the server writes beside a day, in English; the manager's own words («[…]») stay as typed. */
const DAY_NOTES: [RegExp, string][] = [
  [/^قبل تاريخ التعيين$/, "before the start date"],
  [/^بعد آخر يوم شغل$/, "after the last day"],
  [/^عطلة أسبوعية$/, "weekly day off"],
  [/^غياب$/, "absent"],
  [/^لم يتم تسجيل حضور اليوم$/, "no attendance yet today"],
  [/^شيفت مؤقت: (.*)$/, "shift for the day: $1"],
  [/^إجازة مدفوعة$/, "paid leave"],
  [/^إجازة \(تجاوز الحد (\d+) أيام\)$/, "unpaid leave (over $1 days)"],
  [/^مأمورية عمل$/, "work errand"],
  [/^افتراض دخول وخصم ([\d.]+) ساعة$/, "no check-in: $1 h deducted"],
  [/^افتراض خروج وخصم ([\d.]+) ساعة$/, "no check-out: $1 h deducted"],
  [/^افتراض خروج مبكر (\d+) ساعة$/, "no check-out: $1 h deducted twice"], // months approved before it was taken once
  [/^لم يسجل دخول$/, "no check-in"],
  [/^لم يسجل خروج$/, "no check-out"],
  [/^عذر \(إلغاء التأخير\)$/, "excused lateness"],
  [/^عذر \(إلغاء الانصراف المبكر\)$/, "excused early leave"],
  [/^عذر$/, "excused"],
  [/^قيد العمل$/, "still at work"],
  [/^إلغاء الإضافي$/, "overtime cancelled"],
];
export function dayNote(note: string, en: boolean): string {
  if (!en || !note) return note;
  return note.split(" / ").map((part) => {
    const known = DAY_NOTES.find(([ar]) => ar.test(part));
    return known ? part.replace(known[0], known[1]) : part;
  }).join(" / ");
}
