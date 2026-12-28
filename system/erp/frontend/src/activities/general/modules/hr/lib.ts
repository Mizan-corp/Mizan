// HR: labels and the screens' logic that isn't drawing (tested in __tests__/lib.test.ts).

export const ATTENDANCE_STATUS: Record<string, { label: string; en: string; tone: "success" | "warning" | "danger" | "muted" | "brand" }> = {
  present: { label: "حاضر", en: "Present", tone: "success" },
  absent: { label: "غائب", en: "Absent", tone: "danger" },
  leave: { label: "إجازة", en: "Leave", tone: "brand" },
  mission: { label: "مأمورية", en: "Work errand", tone: "brand" },
  excuse: { label: "عذر", en: "Excused", tone: "warning" },
  weekend: { label: "عطلة أسبوعية", en: "Weekly day off", tone: "muted" },
  "pre-hire": { label: "قبل التعيين", en: "Before the start date", tone: "muted" },
};

export const PERIOD_STATUS: Record<string, { label: string; en: string; tone: "success" | "warning" | "danger" | "muted" | "brand" }> = {
  draft: { label: "مسودة", en: "Draft", tone: "muted" },
  review: { label: "قيد المراجعة", en: "In review", tone: "warning" },
  approved: { label: "معتمد", en: "Approved", tone: "brand" },
  paid: { label: "مصروف", en: "Paid", tone: "success" },
};

export const RECORD_TYPE: Record<string, { label: string; tone: "success" | "warning" | "danger" }> = {
  "سلفة": { label: "سلفة", tone: "warning" },
  "خصم": { label: "خصم", tone: "danger" },
  "مكافأة": { label: "مكافأة", tone: "success" },
};

export const AUDIT_ACTION: Record<string, string> = {
  create: "إضافة", update: "تعديل", cancel: "إلغاء", carry: "ترحيل", delete: "حذف", stop: "إيقاف", start: "إعادة تفعيل",
  import: "استيراد", calculate: "حساب", submit: "إرسال للمراجعة", approve: "اعتماد", pay: "صرف", reopen: "إعادة فتح",
};
export const AUDIT_ENTITY: Record<string, string> = {
  employee: "موظف", payroll_entry: "راتب", advance: "سلفة / خصم / مكافأة", attendance: "حضور", payroll_period: "شهر الرواتب",
  payroll_settings: "إعدادات الرواتب",
};

/** Python's weekday numbers (the server's): Monday 0 … Sunday 6. */
export const WEEKDAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"];
export const WEEKDAYS_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export interface HrSettings {
  /** False: the shop records no attendance and every salary is paid whole; null: it hasn't said. */
  records_attendance: boolean | null;
  days_in_month: number;
  grace_period_minutes: number;
  late_penalty_multiplier: number | string;
  missing_checkout_penalty_hours: number | string;
  apply_missing_checkout_penalty: boolean;
  overtime_enabled: boolean;
  weekend_paid: boolean;
  weekend_day: number;
  day_start_hour: number;
  paid_leave_days: number;
  default_shift_start_hour: number;
  default_shift_end_hour: number;
}

export const NUMBER_SETTINGS: { key: keyof HrSettings; label: string; hint: string; en: [label: string, hint: string]; min: number; max: number; step?: number }[] = [
  { key: "days_in_month", label: "أيام العمل في الشهر", hint: "يُقسم عليها الراتب لحساب أجر اليوم والساعة", en: ["Working days in a month", "The salary is divided by them for a day's and an hour's pay"], min: 1, max: 31 },
  { key: "paid_leave_days", label: "أيام الإجازة المدفوعة في الشهر", hint: "ما زاد عليها إجازة بلا أجر", en: ["Paid leave days in a month", "Leave beyond them is unpaid"], min: 0, max: 31 },
  { key: "grace_period_minutes", label: "سماح التأخير (دقائق)", hint: "لا يُحتسب تأخير أقل منها", en: ["Lateness allowed (minutes)", "Less than this isn't counted as late"], min: 0, max: 240 },
  { key: "late_penalty_multiplier", label: "مضاعف خصم التأخير", hint: "ساعة التأخير تُخصم بهذا المضاعف", en: ["Lateness multiplier", "An hour late is deducted this many times"], min: 0, max: 10, step: 0.25 },
  { key: "missing_checkout_penalty_hours", label: "خصم نسيان البصمة (ساعات)", hint: "عند غياب بصمة الدخول أو الخروج", en: ["Deduction for a missed punch (hours)", "When a check-in or check-out is missing"], min: 0, max: 24, step: 0.5 },
  { key: "day_start_hour", label: "بداية يوم الحضور (ساعة)", hint: "البصمة قبلها تُحسب لليوم السابق (ورديات الليل)", en: ["Start of the attendance day (hour)", "A punch before it counts for the day before (night shifts)"], min: 0, max: 12 },
  { key: "default_shift_start_hour", label: "بداية الوردية الافتراضية (ساعة)", hint: "لموظف بلا وردية", en: ["Default shift starts at (hour)", "For an employee without a shift"], min: 0, max: 23 },
  { key: "default_shift_end_hour", label: "نهاية الوردية الافتراضية (ساعة)", hint: "لموظف بلا وردية", en: ["Default shift ends at (hour)", "For an employee without a shift"], min: 0, max: 23 },
];

export type SettingsForm = Record<string, string | boolean>;

/** The saved settings as the form shows them. */
export function settingsForm(s: HrSettings): SettingsForm {
  const form = Object.fromEntries(Object.entries(s).map(([k, v]) => [k, typeof v === "boolean" ? v : String(v)]));
  return { ...form, records_attendance: s.records_attendance == null ? "" : s.records_attendance ? "yes" : "no" };
}

/** The settings form as the API takes it: whole numbers where the server wants integers; null for
 *  what isn't a number in range (the form shows it and doesn't send). A shop that
 *  records no attendance sends only that: the rules, hidden from it, stay as they were saved. */
export function settingsPayload(form: SettingsForm): Partial<HrSettings> | null {
  if (form.records_attendance === "no") return { records_attendance: false };
  const out: Record<string, number | boolean | string> = form.records_attendance === "yes" ? { records_attendance: true } : {};
  for (const s of NUMBER_SETTINGS) {
    const raw = String(form[s.key] ?? "").trim();
    const v = Number(raw);
    if (!raw || !Number.isFinite(v) || v < s.min || v > s.max) return null;
    if (!s.step && !Number.isInteger(v)) return null;
    out[s.key] = s.step ? raw : v;
  }
  const weekend = Number(form.weekend_day);
  if (!Number.isInteger(weekend) || weekend < 0 || weekend > 6) return null;
  out.weekend_day = weekend;
  for (const k of ["apply_missing_checkout_penalty", "overtime_enabled", "weekend_paid"]) out[k] = Boolean(form[k]);
  return out as Partial<HrSettings>;
}

/** The hours the payroll counts for a shift "HH:MM" → "HH:MM", as the engine does: whole hours
 *  (the minutes are ignored), an overnight shift wrapping past midnight. */
export function shiftHours(start: string, end: string): number {
  const s = Number(start.split(":")[0]) || 0;
  const e = Number(end.split(":")[0]) || 0;
  return e > s ? e - s : 24 - s + e;
}

/** "YYYY-MM" of today in Egypt (the server's months). */
export function currentMonth(now: Date = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Cairo", year: "numeric", month: "2-digit" }).format(now).slice(0, 7);
}

/** "08:30" of a stored check-in/out (wall-clock time marked UTC: the zone is ignored). */
export function clockOf(iso: string | null | undefined): string {
  if (!iso) return "—";
  const m = /T(\d{2}:\d{2})/.exec(iso);
  return m ? m[1] : "—";
}

export interface Paged<T> { items: T[]; total: number; page: number; page_size: number }
