// HR: labels and the screens' logic that isn't drawing (tested in __tests__/lib.test.ts).
import { erpText } from "@app/lib/erpStrings";
import { MONTHS_AR } from "@app/lib/months";

export const ATTENDANCE_STATUS: Record<string, { label: string; en: string; tone: "success" | "warning" | "danger" | "muted" | "brand" }> = {
  present: { label: "حاضر", en: "Present", tone: "success" },
  absent: { label: "غائب", en: "Absent", tone: "danger" },
  leave: { label: "إجازة", en: "Leave", tone: "brand" },
  mission: { label: "مأمورية", en: "Work errand", tone: "brand" },
  excuse: { label: "عذر", en: "Excused", tone: "warning" },
  weekend: { label: "عطلة أسبوعية", en: "Weekly day off", tone: "muted" },
  "pre-hire": { label: "قبل التعيين", en: "Before the start date", tone: "muted" },
  left: { label: "بعد آخر يوم شغل", en: "After the last day", tone: "muted" },
};

export const PERIOD_STATUS: Record<string, { label: string; en: string; tone: "success" | "warning" | "danger" | "muted" | "brand" }> = {
  draft: { label: "مسودة", en: "Draft", tone: "muted" },
  review: { label: "قيد المراجعة", en: "In review", tone: "warning" },
  approved: { label: "معتمد", en: "Approved", tone: "brand" },
  paid: { label: "مصروف", en: "Paid", tone: "success" },
};

export const RECORD_TYPE: Record<string, { label: string; en: string; tone: "success" | "warning" | "danger" }> = {
  "سلفة": { label: "سلفة", en: "Advance", tone: "warning" },
  "خصم": { label: "خصم", en: "Deduction", tone: "danger" },
  "مكافأة": { label: "مكافأة", en: "Bonus", tone: "success" },
};

/** Python's weekday numbers (the server's): Monday 0 … Sunday 6. */
export const WEEKDAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"];
export const WEEKDAYS_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

/** A month by its number, 1 to 12: «نوفمبر». */
export const monthName = (month: number, en: boolean) => erpText(en ? "en" : "ar", MONTHS_AR[month - 1]!);
/** "2026-12" after "2026-11". */
export function nextMonth(month: string): string {
  const [year, m] = month.split("-").map(Number) as [number, number];
  return m === 12 ? `${year + 1}-01` : `${year}-${String(m + 1).padStart(2, "0")}`;
}

export interface HrSettings {
  /** False: the shop records no attendance and every salary is paid whole; null: it hasn't said. */
  records_attendance: boolean | null;
  /** Null until the shop answers (asked before its first payroll from attendance), like the paid leave days. */
  days_in_month: number | null;
  /** The deduction rules: null until the shop sets them, and nothing is deducted by them. */
  grace_period_minutes: number | null;
  late_penalty_multiplier: number | string | null;
  missing_checkout_penalty_hours: number | string | null;
  apply_missing_checkout_penalty: boolean;
  overtime_enabled: boolean;
  weekend_paid: boolean;
  weekend_day: number;
  day_start_hour: number;
  paid_leave_days: number | null;
  /** "HH:MM", both or neither. */
  default_shift_start_hour: string | null;
  default_shift_end_hour: string | null;
}

const RULES: Record<string, [ar: string, en: string]> = {
  records_attendance: ["تسجيل الحضور", "Recording attendance"], days_in_month: ["أيام الشغل في الشهر", "Working days in a month"],
  paid_leave_days: ["إجازة مدفوعة في الشهر", "Paid leave a month"], weekend_day: ["يوم الإجازة الأسبوعية", "Weekly day off"],
  weekend_paid: ["يوم الإجازة مدفوع", "The day off is paid"], grace_period_minutes: ["سماح التأخير", "Late arrival allowance"],
  late_penalty_multiplier: ["خصم التأخير", "Lateness deduction"], overtime_enabled: ["الوقت الإضافي", "Overtime"],
  apply_missing_checkout_penalty: ["خصم نسيان البصمة", "Deduction for a missed punch"], missing_checkout_penalty_hours: ["خصم نسيان البصمة", "Deduction for a missed punch"],
  day_start_hour: ["بداية اليوم", "Start of the day"], default_shift_start_hour: ["وردية اللي مالوش وردية", "Hours for people with no shift"],
  default_shift_end_hour: ["وردية اللي مالوش وردية", "Hours for people with no shift"],
};
export const isRule = (key: string) => key in RULES;
/** A payroll rule in a list of them, by the name of its line on the settings page. */
export const ruleName = (key: string, L: (ar: string, en: string) => string): string => (RULES[key] ? L(...RULES[key]) : key);

/** The hours the payroll counts for a shift "HH:MM" → "HH:MM", as the engine does: 7.5 for one of seven and a
 *  half, an overnight shift wrapping past midnight. */
export function shiftHours(start: string, end: string): number {
  const minutes = (time: string) => { const [h, m] = time.split(":"); return (Number(h) || 0) * 60 + (Number(m) || 0); };
  const s = minutes(start), e = minutes(end);
  return Math.round(((e > s ? e - s : 1440 - s + e) / 60) * 100) / 100;
}

/** "YYYY-MM" of today in Egypt (the server's months). */
export function currentMonth(now: Date = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Cairo", year: "numeric", month: "2-digit" }).format(now).slice(0, 7);
}

/** "YYYY-MM-DD" of today in Egypt, and the last day of a month ("YYYY-MM"). */
export function today(now: Date = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Cairo", year: "numeric", month: "2-digit", day: "2-digit" }).format(now);
}
export function lastDayOf(month: string): string {
  const [y, m] = month.split("-").map(Number);
  return `${month}-${new Date(Date.UTC(y, m, 0)).getUTCDate()}`;
}

/** "08:30" of a stored check-in/out (wall-clock time marked UTC: the zone is ignored). */
export function clockOf(iso: string | null | undefined): string {
  if (!iso) return "—";
  const m = /T(\d{2}:\d{2})/.exec(iso);
  return m ? m[1] : "—";
}

export interface Paged<T> { items: T[]; total: number; page: number; page_size: number }
