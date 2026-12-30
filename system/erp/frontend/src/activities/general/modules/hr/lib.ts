// HR: labels and the screens' logic that isn't drawing (tested in __tests__/lib.test.ts).
import { readAmount } from "@/lib/format";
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

export const NUMBER_SETTINGS: { key: keyof HrSettings; label: string; hint: string; en: [label: string, hint: string]; min?: number; max?: number; step?: number; rule?: true; clock?: true; answer?: true }[] = [
  { key: "days_in_month", label: "أيام العمل في الشهر", hint: "يُقسم عليها الراتب لحساب أجر اليوم والساعة", en: ["Working days in a month", "The salary is divided by them for a day's and an hour's pay"], min: 1, max: 31, answer: true },
  { key: "paid_leave_days", label: "أيام الإجازة المدفوعة في الشهر", hint: "ما زاد عليها إجازة بلا أجر", en: ["Paid leave days in a month", "Leave beyond them is unpaid"], min: 0, max: 31, answer: true },
  { key: "grace_period_minutes", label: "سماح التأخير (دقائق)", hint: "لا يُحتسب تأخير أقل منها", en: ["Lateness allowed (minutes)", "Less than this isn't counted as late"], min: 0, max: 240, rule: true },
  { key: "late_penalty_multiplier", label: "مضاعف خصم التأخير", hint: "ساعة التأخير لا تُدفع، ويُخصم فوقها هذا العدد من الساعات. فارغ = لا يُخصم التأخير ولا الانصراف المبكر", en: ["Lateness multiplier", "An hour late isn't paid, and this many hours are deducted on top. Empty: lateness and leaving early aren't deducted"], min: 0, max: 10, step: 0.25, rule: true },
  { key: "missing_checkout_penalty_hours", label: "خصم نسيان البصمة (ساعات)", hint: "عند غياب بصمة الدخول أو الخروج، لموظف له وردية. فارغ = لا يُخصم شيء", en: ["Deduction for a missed punch (hours)", "When a check-in or check-out is missing, for an employee with a shift. Empty: nothing is deducted"], min: 0, max: 24, step: 0.5, rule: true },
  { key: "day_start_hour", label: "بداية يوم الحضور (ساعة)", hint: "البصمة قبلها تُحسب لليوم السابق (ورديات الليل)", en: ["Start of the attendance day (hour)", "A punch before it counts for the day before (night shifts)"], min: 0, max: 12 },
  { key: "default_shift_start_hour", label: "بداية الوردية الافتراضية", hint: "لموظف بلا وردية. فارغ = كل يوم حضور يوم كامل من غير إضافي", en: ["Default shift starts at", "For an employee without a shift. Empty: each day attended is a full day, with no overtime"], rule: true, clock: true },
  { key: "default_shift_end_hour", label: "نهاية الوردية الافتراضية", hint: "تُكتب مع بدايتها", en: ["Default shift ends at", "Goes with its start"], rule: true, clock: true },
];

const OTHER_RULES: Record<string, [ar: string, en: string]> = {
  records_attendance: ["تسجيل الحضور", "Recording attendance"], overtime_enabled: ["احتساب العمل الإضافي", "Counting overtime"],
  weekend_paid: ["العطلة الأسبوعية مدفوعة", "Paid weekly day off"], weekend_day: ["يوم العطلة الأسبوعية", "Weekly day off"],
  apply_missing_checkout_penalty: ["خصم نسيان البصمة (ساعات)", "Deduction for a missed punch (hours)"],
};
export const isRule = (key: string) => key in OTHER_RULES || NUMBER_SETTINGS.some((x) => x.key === key);
/** A payroll rule as the settings screen names it. */
export const ruleName = (key: string, L: (ar: string, en: string) => string): string => {
  const s = NUMBER_SETTINGS.find((x) => x.key === key);
  return s ? L(s.label, s.en[0]) : OTHER_RULES[key] ? L(...OTHER_RULES[key]) : key;
};

export type SettingsForm = Record<string, string | boolean>;

/** The saved settings as the form shows them. A missed punch costs hours only when the shop turned that on. */
export function settingsForm(s: HrSettings): SettingsForm {
  const form = Object.fromEntries(Object.entries(s).map(([k, v]) => [k, typeof v === "boolean" ? v : String(v ?? "")]));
  if (!s.apply_missing_checkout_penalty) form.missing_checkout_penalty_hours = "";
  return { ...form, records_attendance: s.records_attendance == null ? "" : s.records_attendance ? "yes" : "no" };
}

/** The settings form as the API takes it: whole numbers where the server wants integers; null for
 *  what isn't a number in range (the form shows it and doesn't send). An empty rule is no rule, and an
 *  empty answer isn't sent: the payroll asks for it. A shop that records no attendance sends only that: the rules, hidden from it, stay as they were saved. */
export function settingsPayload(form: SettingsForm): Partial<HrSettings> | null {
  if (form.records_attendance === "no") return { records_attendance: false };
  const out: Record<string, number | boolean | string | null> = form.records_attendance === "yes" ? { records_attendance: true } : {};
  for (const s of NUMBER_SETTINGS) {
    const raw = String(form[s.key] ?? "").trim();
    if (!raw && s.rule) {
      out[s.key] = null;
      continue;
    }
    if (!raw && s.answer) continue;
    if (s.clock) {
      out[s.key] = raw;
      continue;
    }
    const v = readAmount(raw, s.step ? 2 : 0);
    if (!v || v.lt(s.min ?? 0) || v.gt(s.max ?? 0)) return null;
    out[s.key] = s.step ? v.toString() : v.toNumber();
  }
  if ((out.default_shift_start_hour === null) !== (out.default_shift_end_hour === null)) return null;
  const weekend = Number(form.weekend_day);
  if (!Number.isInteger(weekend) || weekend < 0 || weekend > 6) return null;
  out.weekend_day = weekend;
  for (const k of ["overtime_enabled", "weekend_paid"]) out[k] = Boolean(form[k]);
  out.apply_missing_checkout_penalty = out.missing_checkout_penalty_hours !== null;
  return out as Partial<HrSettings>;
}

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
