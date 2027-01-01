// The HR log in words, in both languages (services/audit.py lists what is logged). What a person typed stays as typed.
import { date, qty } from "@/lib/format";
import { moneyIn } from "@app/lib/currency";
import { type Held, heldSays } from "./held";
import { ATTENDANCE_STATUS, clockOf, isRule, PERIOD_STATUS, RECORD_TYPE, ruleName } from "./lib";
import type { Say } from "./strings";

type Both = [ar: string, en: string];

/** Python's weekday numbers (the server's): Monday 0 … Sunday 6. */
const WEEKDAYS: Both[] = [["الاثنين", "Monday"], ["الثلاثاء", "Tuesday"], ["الأربعاء", "Wednesday"], ["الخميس", "Thursday"], ["الجمعة", "Friday"], ["السبت", "Saturday"], ["الأحد", "Sunday"]];

export const AUDIT_ACTION: Record<string, Both> = {
  create: ["إضافة", "Added"], update: ["تعديل", "Changed"], cancel: ["إلغاء", "Cancelled"], carry: ["ترحيل", "Carried over"], leave_out: ["ترك لشهر تاني", "Left for another month"],
  settle: ["تسوية", "Settled"], collect: ["خصم مع الشهر", "Deducted with the month"], delete: ["حذف", "Deleted"], stop: ["إيقاف", "Stopped"], start: ["إعادة تفعيل", "Brought back"],
  import: ["استيراد", "Imported"], calculate: ["حساب", "Calculated"], submit: ["إرسال للمراجعة", "Sent for review"], approve: ["اعتماد", "Approved"], pay: ["صرف", "Paid"],
  reopen: ["إعادة فتح", "Reopened"], deduct: ["خصم", "Deducted"], keep: ["من غير خصم", "Not deducted"],
  reopen_shortage: ["اتشال الخصم لحد ما يتقرر تاني", "Taken off until it is decided again"], give_back: ["رجوع خصم", "Given back"],
};
export const AUDIT_ENTITY: Record<string, Both> = {
  employee: ["موظف", "Employee"], payroll_entry: ["راتب", "Salary"], advance: ["سلفة / خصم / مكافأة", "Advance / deduction / bonus"], attendance: ["حضور", "Attendance"],
  shortage: ["عجز وردية", "Shift shortage"], payroll_period: ["شهر الرواتب", "Payroll month"], payroll_settings: ["إعدادات الرواتب", "Payroll settings"],
};
const FIELD: Record<string, Both> = {
  monthly_salary: ["الراتب", "Salary"], bonus: ["المكافأة", "Bonus"], deductions: ["الخصومات", "Deductions"], drawer_variance: ["فرق الدرج", "Drawer difference"], net_salary: ["الصافي", "Net pay"],
  amount: ["المبلغ", "Amount"], type: ["النوع", "Kind"], month: ["الشهر", "Month"], from: ["من", "From"], to: ["إلى", "To"], name: ["الاسم", "Name"], position: ["الوظيفة", "Position"],
  branch_from: ["من يوم", "From"], hire_date: ["تاريخ التعيين", "Start date"], shift_schedule: ["المواعيد", "Hours"], is_active: ["نشط", "Active"], emp_code: ["الكود", "Code"],
  date: ["اليوم", "Day"], check_in: ["الحضور", "In"], check_out: ["الانصراف", "Out"], status: ["الحالة", "Status"], employees: ["الموظفون", "Employees"], total: ["الإجمالي", "Total"],
  added: ["أُضيف", "Added"], updated: ["عُدّل", "Changed"], skipped: ["تُخطّي", "Skipped"], approved_amount: ["المعتمد", "Approved"], shortage: ["العجز", "Shortage"], uncovered: ["المرتب ما كفّاهوش", "Not covered by the salary"], deducted: ["اتخصم", "Deducted"], branch: ["الفرع", "Branch"],
};
const MONEY = new Set(["monthly_salary", "bonus", "deductions", "drawer_variance", "net_salary", "amount", "total", "approved_amount", "shortage", "deducted", "uncovered"]);

/** What the server writes itself beside a change. */
const REASON: [RegExp, string][] = [
  [/^إضافة موظف$/, "Employee added"], [/^تعديل بيانات الموظف$/, "Employee's details changed"], [/^تعديل الراتب$/, "Salary changed"], [/^إيقاف الموظف$/, "Employee stopped"],
  [/^إعادة تشغيل الموظف$/, "Employee brought back"], [/^تعديل يدوي$/, "Changed by hand"], [/^استيراد حضور من ملف$/, "Attendance imported from a file"],
  [/^تعديل إعدادات الرواتب$/, "Payroll settings changed"], [/^حساب الرواتب$/, "Salaries calculated"], [/^إرسال الرواتب للمراجعة$/, "Salaries sent for review"],
  [/^اعتماد الرواتب$/, "Salaries approved"], [/^صرف الرواتب$/, "Salaries paid"], [/^إعادة فتح شهر الرواتب$/, "Payroll month reopened"], [/^تعديل راتب$/, "A salary changed"],
  [/^سلفة مرحّلة من رواتب شهر (\S+) \(لم يغطها صافي الراتب\)$/, "Advance carried over from the salaries of $1 (the net pay didn't cover it)"],
  [/^إعادة فتح رواتب شهر (\S+)$/, "The salaries of $1 were reopened"], [/^اتغيّر القرار$/, "It was decided otherwise"],
  [/^العجز اتغيّر$/, "The shortage changed"], [/^المرتب ما كفّاش$/, "The salary didn't cover it"], [/^اتفتح شهر الخصم تاني$/, "The month it was deducted in was opened again"],
];

function said(key: string, value: unknown, L: Say, cur: string): string {
  if (value === null || value === undefined || value === "") return isRule(key) ? L("مش متحدد", "not set") : "—";
  if (typeof value === "boolean") return value ? L("أيوه", "yes") : L("لأ", "no");
  const word = String(value), known = PERIOD_STATUS[word] ?? RECORD_TYPE[word] ?? (key === "status" ? ATTENDANCE_STATUS[word] : undefined);
  if (known) return L(known.label, known.en);
  if (key === "weekend_day" && WEEKDAYS[+word]) return L(...WEEKDAYS[+word]!);
  if (MONEY.has(key) && Number.isFinite(+word)) return moneyIn(word, cur);
  if (isRule(key) && Number.isFinite(+word)) return qty(word);
  if (key === "check_in" || key === "check_out") return clockOf(word);
  return /^\d{4}-\d\d-\d\d$/.test(word) ? date(word) : word;
}

/** "الراتب: 2,600.00 ج.م ← 3,000.00 ج.م" from the details the server logged. `cur`: the shop's currency, as it is shown. */
export function describe(details: Record<string, unknown> | null, L: Say, cur: string): string {
  const { held, ...rest } = details ?? {};
  const words = Object.entries(rest).flatMap(([key, value]) => {
    const moved = value && typeof value === "object" && "from" in value && "to" in value ? value : null;
    if (key === "shift_id") return moved ? [L("الوردية اتغيّرت", "Shift changed")] : []; // kept by its number
    if (key === "user_id") return moved ? [L("حساب الدخول اتغيّر", "Sign-in account changed")] : [];
    // Kept with the hours, and named like them.
    if (key === "apply_missing_checkout_penalty" && "missing_checkout_penalty_hours" in details!) return [];
    const name = FIELD[key] ?? (isRule(key) ? [ruleName(key, (ar) => ar), ruleName(key, (_, en) => en)] as Both : null);
    if (!name || (!moved && (value === null || value === ""))) return []; // left empty when it was added
    if (moved) return [`${L(...name)}: ${said(key, moved.from, L, cur)} ${L("←", "→")} ${said(key, moved.to, L, cur)}`];
    return [`${L(...name)}: ${said(key, value, L, cur)}`];
  });
  // «منه» is said after the shortage it is part of.
  if (held) words.push(...heldSays(held as Held, L).map((pieces) => pieces.join("").replace(/\.$/, "")));
  return words.join(" · ");
}

export function reasonOf(reason: string | null, L: Say): string {
  const known = reason && REASON.find(([ar]) => ar.test(reason));
  return known ? L(reason, reason.replace(...known)) : reason ?? "";
}
