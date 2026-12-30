import { useI18nStore } from "@/i18n";
import { formatTime } from "@/lib/format";

/** One line in both languages; the page's is the one shown. */
export type Say = (ar: string, en: string) => string;

export function useSay(): { en: boolean; L: Say } {
  const en = useI18nStore((s) => s.locale) === "en";
  return { en, L: (ar, english) => (en ? english : ar) };
}

/** A length of time as people say it: «22 دقيقة», «ساعتين», "22 min", "2 h". */
export function lasting(minutes: number, L: Say): string {
  const m = Math.floor(minutes);
  if (m < 60) return L(m === 1 ? "دقيقة" : m === 2 ? "دقيقتين" : m <= 10 ? `${m} دقايق` : `${m} دقيقة`, `${m} min`);
  const h = Math.floor(m / 60);
  return L(h === 1 ? "ساعة" : h === 2 ? "ساعتين" : h <= 10 ? `${h} ساعات` : `${h} ساعة`, `${h} h`);
}

/** "13:20" as every page writes a time: «1:20 م» · "1:20 PM". It is the clinic's own clock already, so it goes to the shared function as a
 *  winter's day in Cairo, the zone that one writes in, and comes back at the same hour. */
export const oclock = (at: string): string => (at ? formatTime(`2026-01-01T${at}:00+02:00`) : "");

/** The time in a moment the server wrote in the clinic's own time: as it is, and as people read it. */
export const clockOf = (moment: string): string => moment.slice(11, 16);
export const hour = (moment: string): string => oclock(clockOf(moment));

/** The name people are called by, for «بعد هدى»; a title stays with it. */
export function shortName(name: string): string {
  const [first, second] = name.trim().split(/\s+/);
  return first && second && /^(د|م|أ|dr|mr|mrs|ms)\.?$/i.test(first) ? `${first} ${second}` : first || name;
}
