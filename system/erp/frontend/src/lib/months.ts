// The months by name, in both languages.
import type { Locale } from "@/i18n";
import { addErpStrings, erpText } from "./erpStrings";

addErpStrings({
  "يناير": "January",
  "فبراير": "February",
  "مارس": "March",
  "أبريل": "April",
  "مايو": "May",
  "يونيو": "June",
  "يوليو": "July",
  "أغسطس": "August",
  "سبتمبر": "September",
  "أكتوبر": "October",
  "نوفمبر": "November",
  "ديسمبر": "December",
});

export const MONTHS_AR = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"];

/** "2026-03" → "مارس 2026", or "March 2026" in English */
export function monthLabel(month: string, locale: Locale = "ar"): string {
  const m = Number(month.slice(5, 7));
  return `${erpText(locale, MONTHS_AR[m - 1] ?? month)} ${month.slice(0, 4)}`;
}
