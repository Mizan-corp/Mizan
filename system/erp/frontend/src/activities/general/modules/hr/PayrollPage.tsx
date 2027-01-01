/**
 * PAGE CONTRACT
 * Page: الرواتب (/hr/payroll)
 * User: مسؤول الرواتب (payroll)، المعتمد (payroll:approve)، الصارف (payroll:pay)
 * Purpose: حساب رواتب الشهر من الحضور، أو المرتب كامل في محل مابيسجّلش حضور (إعداد)، تعديلات كل راتب (مكافأة، خصم، فرق درج) وتفصيل أيامه، ثم
 * التقديم والاعتماد والصرف؛ إعادة فتح شهر معتمد بتأكيد. ما لا يغطيه الصافي من السلف يُرحَّل للشهر التالي.
 */
import { type ReactNode, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import { Calculator, CheckCircle2, Coins, FileText, ListChecks, LockOpen, Pencil, Send } from "lucide-react";
import { ListRow, ListRows, ResponsiveList } from "@/components/app/list";
import { api } from "@/lib/api";
import { printDocument, receiptParams } from "@app/lib/documents";
import { D, date as fmtDate, dayMonth, latinDigits, readAmount, readSignedAmount, signedMoney } from "@/lib/format";
import { AmountInput, StillNeeded } from "@app/components/AmountInput";
import { amountProblem } from "@app/lib/amount";
import { Badge, Button, Card, ConfirmDialog, ErrorBox, Input, Modal, Spinner, useToast } from "@/components/ui";
import { useAuth } from "@/stores/auth";
import { useModulesStore } from "@app/stores/modules";
import { PaySourceSelect, sourceFields } from "@app/components/PaySourceSelect";
import { moneyIn, useCurrency } from "@app/lib/currency";
import { useTenantNav } from "@app/lib/tenant";
import { ATTENDANCE_STATUS, clockOf, currentMonth, type HrSettings, PERIOD_STATUS, ruleName } from "./lib";
import { Rows, uncut } from "./components/common";
import { type Decision, type Shortage, Shortages, PaidNothing, StillUndecided } from "./components/Shortages";
import { dayNote, type Say, useText } from "./strings";

// A month nobody calculated yet is a draft without an id (reading it creates nothing).
type Answer = "records_attendance" | "days_in_month" | "paid_leave_days";
interface Period {
  id: string | null; month: string; status: "draft" | "review" | "approved" | "paid"; approved_amount?: string | null;
  /** What calculating it now goes by: attendance, whole salaries, or `ask`: the shop hasn't said which. */
  basis: "attendance" | "full" | "ask";
  /** What the shop has to say before a month is calculated. */
  asks: Answer[];
  /** Attendance was turned on, and counts from this later month; this one is paid whole. */
  attendance_from?: string | null;
  /** Attendance records in the month. */
  attendance_days: number;
  /** Whose salary, records, attendance or shift changed since the month was calculated, or who isn't in it and would be: it isn't submitted or approved before it's calculated again. */
  changed: Changed[];
  /** The shop's payroll rules changed since. */
  changed_rules: string[];
  /** Until it's approved: advances, deductions and bonuses from earlier months, and what the month does with each. */
  earlier_records: EarlierRecord[];
  /** Until it's approved: its cashiers' shift shortages, and what was decided about each. */
  shortages: Shortage[];
  /** Whose net is nothing because of what is deducted for their shifts, until it's approved. */
  paid_nothing?: string[];
  /** Who stopped working and isn't paid right in the month, which calculating it again doesn't mend. */
  leavers: Leaver[];
  /** Its books are closed: approving it is an expense of today, under this title. */
  month_closed: boolean; expense_title: string;
}
type Kind = "advance" | "deduction" | "bonus";
interface EarlierRecord { id: string; name: string; kind: Kind; amount: string; date: string; note: string; state: "collect" | "left_out" | "settled"; reason: string | null }
type Change =
  | { what: "salary"; from: string; to: string }
  | { what: "advances"; from: string; to: string }
  | { what: "shift"; from: string | null; to: string | null }
  | { what: Kind; change: "added" | "removed"; amount: string; date: string }
  | { what: "left"; to: string | null }
  /** The calculation would put them in the month, and they have no pay in it. `hired`: their start date, when it is written; `back`: they had stopped and came back. */
  | { what: "missing"; hired: string | null; back: boolean }
  | { what: "attendance" }
  | { what: "lateness" }
  | { what: "hired" };
interface Changed { employee_id: string; name: string; changes: Change[] }
/** `day`: nobody wrote their last day; `out`: with attendance, someone stopped isn't calculated. */
interface Leaver { id: string; name: string; left_on: string | null; needs: "day" | "out" }
/** An entry paid without attendance: the days paid of the month's, the first and last of them when they aren't the month's own, and in words. */
interface Paid { days: number; of: number; from: string | null; to: string | null; words: string }
interface NotCounted { overtime: boolean; lateness: boolean; missed_punches: number }
interface Entry {
  id: string; employee_id: string; emp_name: string; position: string | null; net_salary: string; base_salary: string;
  base_pay: string | null; bonus: string | null; deductions: string | null; advances: string | null; advances_carried: string | null;
  lateness_deduction: string | null; overtime_pay: string | null; bonus_payment: string | null; drawer_variance: string | null;
  working_days: number | null; notes: string | null; without_attendance: Paid | null;
  /** The note was written where it says it is printed; an older one stays off the payslip. */
  notes_on_slip?: boolean;
  /** Attended with no shift: what the shop's rules can't count for them. */
  not_counted?: NotCounted | null;
}
const paidWords = (p: Paid, L: Say) => {
  const span = p.from && p.from === p.to ? `${dayMonth(p.from)} only`
    : [p.from ? `From ${dayMonth(p.from)}` : "", p.to ? `${p.from ? "to" : "Up to"} ${dayMonth(p.to)}` : ""].filter(Boolean).join(" ");
  return L(p.words, span ? `${span}: ${p.days} of ${p.of} days` : "The whole month");
};
/** What an entry needs said beside its pay: the part of the month paid, or that no attendance gave it none. */
const payNote = (e: Entry, attendanceDays: number, L: Say) =>
  e.without_attendance ? (e.without_attendance.days < e.without_attendance.of ? paidWords(e.without_attendance, L) : null)
    : attendanceDays > 0 && !e.working_days && D(e.base_pay ?? 0).isZero() && D(e.base_salary).gt(0) ? L("مفيش له حضور في الشهر", "No attendance this month") : null;
interface Day { date: string; status: string; check_in?: string | null; check_out?: string | null; work_hours: number; late_minutes: number;
  early_minutes?: number; overtime_hours: number; note: string;
  /** Time missing from the shift that was paid: the shop set no rule to deduct it, or the employee has no shift. */
  credited_hours?: number; no_shift?: boolean }
interface Breakdown { employee: string; month: string; period_status: string; breakdown: Day[] | null; entry: Record<string, string | number | null> }

const ADJUSTABLE = ["draft", "review"];

/** What a month's salary can be adjusted by. Only the drawer's difference may be below zero. */
const ADJUSTMENTS = [
  ["bonus", "مكافأة", "Bonus"], ["deductions", "خصومات", "Deductions"], ["drawer_variance", "فرق الدرج (±)", "Drawer (±)"],
] as const;

export default function PayrollPage() {
  const { L } = useText();
  const qc = useQueryClient();
  const cur = useCurrency();
  const [asked] = useSearchParams(), wanted = asked.get("month") ?? ""; // a link to one month
  const [month, setMonth] = useState(/^\d{4}-(0[1-9]|1[0-2])$/.test(wanted) ? wanted : currentMonth());
  const [paying, setPaying] = useState(false);
  const [paySource, setPaySource] = useState("");
  const [reopening, setReopening] = useState(false);
  const [adjusting, setAdjusting] = useState<{ entry: Entry; bonus: string; deductions: string; drawer_variance: string; notes: string; wrote: boolean } | null>(null);
  const [detail, setDetail] = useState<Entry | null>(null);
  const can = useAuth((s) => s.can);
  const canApprove = can("payroll:approve");
  const canPay = can("payroll:pay");

  const period = useQuery({
    queryKey: ["payroll-period", month],
    queryFn: () => api.get<Period>("/hr/payroll/period", { month }),
    retry: false,
    enabled: !!month,
  });
  const entries = useQuery({
    queryKey: ["payroll", month],
    queryFn: () => api.get<Entry[]>("/hr/payroll", { month }),
    enabled: !!month,
  });

  const { toast } = useToast();
  const invalidate = (msg?: string) => {
    qc.invalidateQueries({ queryKey: ["payroll-period"] });
    qc.invalidateQueries({ queryKey: ["payroll"] });
    qc.invalidateQueries({ queryKey: ["hr-advances"] });
    if (msg) toast("success", msg);
  };

  const calc = useMutation({ mutationFn: () => api.post("/hr/payroll/calculate", { month }), onSuccess: () => invalidate(L("تم حساب رواتب الشهر", "The month's payroll is calculated")) });
  const answer = useMutation({
    mutationFn: (settings: Partial<HrSettings>) => api.put("/hr/settings", { settings }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["hr-settings"] }); qc.invalidateQueries({ queryKey: ["role-screens"] }); invalidate(L("حُفظت إجابتك", "Your answer is saved")); },
  });
  // A step the server refused: something may have changed since the page was read.
  const recheck = () => { qc.invalidateQueries({ queryKey: ["payroll-period"] }); };
  const decide = useMutation({
    mutationFn: ({ id, ...body }: { id: string; state: EarlierRecord["state"]; reason?: string }) => api.post(`/hr/payroll/period/earlier-records/${id}?month=${month}`, body),
    onSuccess: () => invalidate(L("اتحسب من جديد", "Calculated again")),
    onError: recheck,
  });
  const short = useMutation({
    mutationFn: ({ shift_id, ...body }: Decision) => api.put(`/hr/payroll/period/shortages/${shift_id}?month=${month}`, body),
    onSuccess: () => invalidate(L("اتحسب من جديد", "Calculated again")),
    onError: recheck,
  });
  const submit = useMutation({ mutationFn: () => api.post(`/hr/payroll/period/submit?month=${month}`), onSuccess: () => invalidate(L("تم تقديم الشهر للمراجعة", "The month is sent for review")), onError: recheck });
  const approve = useMutation({ mutationFn: () => api.post(`/hr/payroll/period/approve?month=${month}`), onSuccess: () => invalidate(L("تم اعتماد الرواتب", "Payroll approved")), onError: recheck });
  const pay = useMutation({
    mutationFn: () => api.post(`/hr/payroll/period/pay?month=${month}`, sourceFields(paySource)),
    onSuccess: () => {
      setPaying(false);
      setPaySource("");
      qc.invalidateQueries({ queryKey: ["safes"] });
      qc.invalidateQueries({ queryKey: ["wallets"] });
      invalidate(L("تم صرف الرواتب", "Payroll paid"));
    },
  });
  const reopen = useMutation({
    mutationFn: () => api.post(`/hr/payroll/period/reopen?month=${month}`),
    onSuccess: () => { setReopening(false); invalidate(L("تمت إعادة فتح الشهر", "The month is open again")); },
    onError: () => setReopening(false),
  });
  const adjust = useMutation({
    mutationFn: (a: NonNullable<typeof adjusting>) =>
      api.put(`/hr/payroll/${a.entry.id}`, {
        bonus: readAmount(a.bonus, 2)?.toFixed(2) ?? "0", deductions: readAmount(a.deductions, 2)?.toFixed(2) ?? "0",
        drawer_variance: readSignedAmount(a.drawer_variance, 2)?.toFixed(2) ?? "0", notes: a.notes || null, notes_on_slip: a.wrote,
      }),
    onSuccess: () => { setAdjusting(null); invalidate(L("حُفظ تعديل الراتب", "Pay change saved")); },
  });

  const status = period.data?.status;
  const adjustable = !!status && ADJUSTABLE.includes(status);
  const openAdjust = (e: Entry) => {
    setDetail(null);
    setAdjusting({ entry: e, bonus: D(e.bonus ?? 0).toFixed(2), deductions: D(e.deductions ?? 0).toFixed(2),
      drawer_variance: D(e.drawer_variance ?? 0).toFixed(2), notes: e.notes ?? "", wrote: false });
  };
  const printSlip = (e: Entry) => printDocument(`/hr/payroll/report/employee/${e.employee_id}`, { month, report_type: "ticket", ...receiptParams() });
  const stepIndex = status ? { draft: 0, review: 1, approved: 2, paid: 3 }[status] : -1;
  const rows = entries.data ?? [];
  const totalNet = rows.reduce((s, e) => s.plus(D(e.net_salary ?? 0)), D(0));
  const totalCarried = rows.reduce((s, e) => s.plus(D(e.advances_carried ?? 0)), D(0));
  // How the rows shown were calculated; the setting may have changed since.
  const whole = rows.some((e) => e.without_attendance);
  const basis = period.data?.basis;
  const attendanceDays = period.data?.attendance_days ?? 0;
  // A whole salary isn't calculated ahead of its month (the server refuses it too).
  const early = basis === "full" && month > currentMonth();
  const asks = period.data?.asks ?? [];
  const asking = status === "draft" && asks.length > 0;
  const stale = status === "draft" && rows.length > 0 && !asking && whole !== (basis === "full");
  const changes = asking || stale ? [] : period.data?.changed ?? [];
  const changed = adjustable ? changes : [];
  const changedRules = asking || stale || !adjustable ? [] : period.data?.changed_rules ?? [];
  const outdated = changed.length + changedRules.length > 0;
  const earlier = asking || stale ? [] : period.data?.earlier_records ?? [];
  const shortages = asking || stale ? [] : period.data?.shortages ?? [];
  const busy = calc.isPending || decide.isPending || short.isPending || answer.isPending || submit.isPending || approve.isPending || pay.isPending || reopen.isPending;
  const actionError = (calc.error ?? decide.error ?? short.error ?? answer.error ?? (outdated ? null : submit.error ?? approve.error) ?? reopen.error) as Error | null;
  const adjustNeeds = !adjusting ? []
    : ADJUSTMENTS.filter(([k]) => amountProblem(adjusting[k], { minus: k === "drawer_variance" })).map(([, ar, en]) => L(ar, en));

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">{L("الرواتب", "Payroll")}</h1>
          <p className="mt-0.5 text-xs text-muted">{L("حساب ← تقديم ← اعتماد ← صرف. لا يتغير شهر معتمد إلا بإعادة فتحه.", "Calculate → submit → approve → pay. An approved month changes only if you open it again.")}</p>
        </div>
        <div className="flex items-center gap-2 max-md:*:h-11">
          <Input type="month" className="num w-44" value={month} aria-label={L("الشهر", "Month")}
                 onChange={(e) => { setMonth(e.target.value); [calc, decide, short, submit, approve, reopen].forEach((m) => m.reset()); }} />
          <Button variant="outline" disabled={!month || asking} onClick={() => printDocument("/hr/payroll/report/monthly", { month, ...receiptParams() })}>
            <FileText size={16} /> {L("تقرير المرتبات", "Payroll report")}
          </Button>
        </div>
      </div>

      {period.isError ? (
        // The period couldn't be read: no step is offered (treating it as a draft would invite a recalculation).
        <ErrorBox message={(period.error as Error).message} onRetry={() => period.refetch()} />
      ) : period.isLoading || !status ? (
        <Rows n={1} />
      ) : (
        <Card className="p-4">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={PERIOD_STATUS[status].tone}>{L(PERIOD_STATUS[status].label, PERIOD_STATUS[status].en)}</Badge>
            {[
              { label: L("حساب", "Calculate"), icon: <Calculator size={16} /> },
              { label: L("تقديم", "Submit"), icon: <Send size={16} /> },
              { label: L("اعتماد", "Approve"), icon: <CheckCircle2 size={16} /> },
              { label: L("صرف", "Pay"), icon: <Coins size={16} /> },
            ].map((s, i) => (
              <div key={s.label} className="flex items-center gap-2">
                <div className={`flex items-center gap-2 rounded-full px-3 py-1.5 text-sm font-semibold ${i <= stepIndex ? "bg-primary text-primary-foreground" : "bg-elevated text-muted"}`}>
                  {s.icon} {s.label}
                </div>
                {i < 3 && <span className="text-muted rtl:-scale-x-100">→</span>}
              </div>
            ))}
            {(status === "review" || status === "approved") && canApprove && (
              <Button variant="ghost" className="text-xs" onClick={() => setReopening(true)} disabled={busy}>
                <LockOpen size={16} /> {L("إعادة فتح", "Open again")}
              </Button>
            )}
          </div>
          {outdated && <ChangedSince people={changed} rules={changedRules} cur={cur} />}
          {adjustable && !asking && !stale && <WithoutShift entries={rows.filter((e) => e.not_counted)} draft={status === "draft"} />}
          {earlier.length > 0 && <EarlierRecords items={earlier} busy={busy} cur={cur} onDecide={(a, state, reason) => decide.mutate({ id: a.id, state, reason })} />}
          {shortages.length > 0 && <Shortages items={shortages} busy={busy} cur={cur} month={month} error={short.error as Error | null} onDecide={(d, done) => short.mutate(d, { onSuccess: done })} />}
          {!asking && !stale && <Leavers people={period.data?.leavers ?? []} />}
          <div className="mt-4 max-md:[&_button]:h-11">
            {busy ? (
              <Button disabled><Spinner /> {L("جارٍ التنفيذ…", "Working…")}</Button>
            ) : outdated ? (
              <Button onClick={() => calc.mutate()}><Calculator size={16} /> {L("احسب تاني", "Calculate again")}</Button>
            ) : asking ? (
              <AskFirst asks={asks} noAttendance={basis === "ask"} onAnswer={(settings) => answer.mutate(settings)} />
            ) : status === "paid" ? (
              <Badge tone="success">{L("تم صرف رواتب هذا الشهر", "This month's payroll is paid")}</Badge>
            ) : entries.isSuccess && !rows.length ? early ? (
              <p className="text-sm">{L("الشهر ده لسه مابدأش.", "This month hasn't started yet.")}</p>
            ) : (
              <Button onClick={() => calc.mutate()}><Calculator size={16} /> {L("حساب رواتب الشهر", "Calculate the month")}</Button>
            ) : status === "draft" ? (
              <div className="flex gap-2">
                <Button variant="outline" onClick={() => calc.mutate()}>{L("إعادة الحساب", "Calculate again")}</Button>
                <Button onClick={() => submit.mutate()}><Send size={16} /> {L("تقديم للمراجعة", "Send for review")}</Button>
              </div>
            ) : status === "review" ? (
              canApprove ? <>
                {period.data!.month_closed && (
                  <p role="status" className="mb-3 text-sm">{L(`شهر ${month} مغلق، فالمرتبات هتتسجل مصروف بتاريخ النهارده، باسم «${period.data!.expense_title}».`,
                    `${month} is closed, so the salaries are recorded as an expense of today, named “\u2068${period.data!.expense_title}\u2069”.`)}</p>
                )}
                <StillUndecided items={shortages} cur={cur} month={month} />
                <PaidNothing names={period.data!.paid_nothing ?? []} month={month} />
                <Button onClick={() => approve.mutate()}><CheckCircle2 size={16} /> {L("اعتماد", "Approve")}</Button>
              </>
                : <Badge tone="warning">{L("بانتظار الاعتماد من صاحب صلاحية اعتماد الرواتب", "Waiting for someone who can approve payroll")}</Badge>
            ) : canPay ? (
              <Button variant="danger" onClick={() => setPaying(true)}><Coins size={16} /> {L("صرف الرواتب", "Pay salaries")}</Button>
            ) : (
              <Badge tone="warning">{L("معتمد — بانتظار الصرف من صاحب صلاحية صرف الرواتب", "Approved. Waiting for someone who can pay salaries")}</Badge>
            )}
          </div>
          {(status === "approved" || status === "paid") && changes.length > 0 && <SinceApproval people={changes} paid={status === "paid"} cur={cur} />}
          {!asking && <PayBasis whole={rows.length ? whole : basis === "full"} stale={stale} adjustable={adjustable} attendanceDays={attendanceDays} from={period.data?.attendance_from} />}
          {actionError && <div className="mt-3"><ErrorBox message={actionError.message} /></div>}
          {status === "approved" && (
            <p className="mt-3 text-xs text-muted">{L("الاعتماد يسجّل الرواتب مصروفًا بانتظار الصرف؛ المبلغ يخرج من الخزنة عند الصرف. لا تتغير رواتب الشهر ولا حضوره ولا سلفه بعد الاعتماد إلا بإعادة فتحه.", "Approving records the salaries as an expense to be paid. The money leaves the safe when you pay. After approval, the month's pay, attendance and advances change only if you open it again.")}</p>
          )}
          {totalCarried.gt(0) && (
            <p className="mt-3 text-xs text-muted">
              {L("سلف لم يغطها صافي الرواتب:", "Advances the net pay didn't cover:")} <span className="num font-semibold text-ink">{moneyIn(totalCarried, cur)}</span>
              {status === "approved" || status === "paid" ? L(" — رُحّلت سلفاً مفتوحة للشهر التالي.", ". Carried to next month as open advances.") : L(" — تُرحَّل للشهر التالي عند الاعتماد.", ". They carry to next month on approval.")}
            </p>
          )}
        </Card>
      )}

      <ConfirmDialog
        open={reopening}
        onClose={() => setReopening(false)}
        onConfirm={() => !reopen.isPending && reopen.mutate()}
        title={L(`إعادة فتح رواتب ${month}`, `Open ${month} again`)}
        message={L("يُلغى مصروف الرواتب المعتمد ويُعكس قيده، وتُلغى السلف التي رُحّلت منه للشهر التالي، ويعود الشهر مسودة يمكن تعديلها وإعادة حسابها ثم اعتمادها من جديد. لا يُعاد فتح شهر صُرف.",
          "The approved salary expense is cancelled and its ledger entry reversed, and the advances carried from it to next month are cancelled. The month becomes a draft you can change, calculate and approve again. A paid month can't be opened again.")}
        confirmLabel={L("إعادة فتح الشهر", "Open the month again")}
      />

      <Modal open={paying} onClose={() => setPaying(false)} title={L(`صرف رواتب ${month}`, `Pay salaries of ${month}`)}>
        <form onSubmit={(e) => { e.preventDefault(); if (!pay.isPending && paySource) pay.mutate(); }} className="flex flex-col gap-4">
          <div className="rounded-xl border border-line bg-elevated/40 p-3 text-sm">
            <span className="text-muted">{L("إجمالي صافي الرواتب:", "Total net pay:")} </span>
            <strong className="num font-black">{moneyIn(period.data?.approved_amount ?? totalNet, cur)}</strong>
          </div>
          <div>
            <label htmlFor="payroll-source" className="mb-1 block text-sm font-medium">{L("تُصرف من *", "Pay from *")}</label>
            <PaySourceSelect id="payroll-source" value={paySource} onChange={setPaySource} />
          </div>
          {pay.isError && <ErrorBox message={(pay.error as Error).message} />}
          <Button type="submit" variant="danger" className="w-full h-10 font-bold" disabled={pay.isPending || !paySource}>
            {pay.isPending ? <Spinner /> : L("تأكيد الصرف", "Confirm payment")}
          </Button>
        </form>
      </Modal>

      <Modal open={!!adjusting} onClose={() => setAdjusting(null)} title={L(`تعديلات راتب ${adjusting?.entry.emp_name ?? ""}`, `Change the pay of ${adjusting?.entry.emp_name ?? ""}`)}>
        {adjusting && (
          <form className="flex flex-col gap-3 max-md:[&_button]:h-11 max-md:[&_input]:h-11" onSubmit={(e) => {
            e.preventDefault();
            if (!adjust.isPending && !adjustNeeds.length) adjust.mutate(adjusting);
          }}>
            <p className="text-xs text-muted">{L("تحل محل المكافآت والخصومات المحسوبة من السجلات لهذا الشهر، ويُعاد تكوين الصافي من الأجر المستحق. يُسجَّل التعديل في سجل التدقيق.", "These replace the month's recorded bonuses and deductions, and the net is worked out again from the pay earned. The change is kept in the audit log.")}</p>
            <div className="grid grid-cols-3 gap-3">
              {ADJUSTMENTS.map(([k, ar, en]) => (
                <div key={k}>
                  <label htmlFor={`adj-${k}`} className="mb-1 block text-xs font-semibold text-muted">{L(ar, en)}</label>
                  <AmountInput id={`adj-${k}`} minus={k === "drawer_variance"} value={adjusting[k]} onChange={(v) => setAdjusting({ ...adjusting, [k]: v })} />
                </div>
              ))}
            </div>
            <div>
              <label htmlFor="adj-notes" className="mb-1 block text-xs font-semibold text-muted">{L("ملاحظات", "Notes")}</label>
              <Input id="adj-notes" maxLength={1000} aria-describedby="adj-notes-hint" value={adjusting.notes} onChange={(e) => setAdjusting({ ...adjusting, notes: e.target.value, wrote: true })} />
              <p id="adj-notes-hint" className="mt-1 text-xs text-muted">{adjusting.notes && !adjusting.wrote && !adjusting.entry.notes_on_slip
                ? L("الملاحظة دي قديمة وما بتتطبعش في إيصال المرتب. لو عدّلتها هتتطبع.", "This is an older note and isn't printed on the payslip. If you change it, it will be.")
                : L("بتتطبع في إيصال المرتب جنب المبلغ اللي غيّرته.", "Printed on the payslip, beside the amount you changed.")}</p>
            </div>
            {adjust.isError && <ErrorBox message={(adjust.error as Error).message} />}
            <StillNeeded items={adjustNeeds} />
            <Button type="submit" className="h-10 font-bold" disabled={adjust.isPending || adjustNeeds.length > 0}>{adjust.isPending ? <Spinner /> : L("حفظ", "Save")}</Button>
          </form>
        )}
      </Modal>

      <BreakdownModal entry={detail} onClose={() => setDetail(null)} currency={cur} onAdjust={adjustable ? openAdjust : undefined} onPrint={printSlip} />

      {entries.isLoading ? <Rows /> : entries.isError ? (
        <ErrorBox message={(entries.error as Error).message} onRetry={() => entries.refetch()} />
      ) : !rows.length ? !asking && !early && (
        <Card className="p-10 text-center text-sm text-muted">{L("لم تُحسب رواتب هذا الشهر بعد — ابدأ بالحساب", "This month isn't calculated yet. Start with Calculate.")}</Card>
      ) : (
        <ResponsiveList tableFrom={860} table={
        <div className="overflow-x-auto rounded-xl border border-line bg-card">
          {/* Numbers run left to right in both languages and end on the right, so their headings do too. */}
          <table className="w-full text-sm [&_td.num]:whitespace-nowrap">
            <thead>
              <tr className="border-b border-line text-xs text-muted">
                <th className="p-3 text-start">{L("الموظف", "Employee")}</th>
                <th className="p-3 text-end">{L("الأساسي", "Salary")}</th>
                <th className="p-3 text-end">{L("المستحق", "Earned")}</th>
                <th className="p-3 text-end">{whole ? L("مكافآت", "Bonuses") : L("مكافآت وإضافي", "Bonuses and overtime")}</th>
                <th className="p-3 text-end">{whole ? L("خصومات", "Deductions") : L("خصومات وتأخير", "Deductions and lateness")}</th>
                <th className="p-3 text-end">{L("سلف", "Advances")}</th>
                <th className="p-3 text-end">{L("الصافي", "Net")}</th>
                <th className="p-3"><span className="sr-only">{L("إجراءات", "Actions")}</span></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((e) => {
                const plus = D(e.bonus ?? 0).plus(D(e.overtime_pay ?? 0)).plus(D(e.bonus_payment ?? 0));
                const minus = D(e.deductions ?? 0).plus(D(e.lateness_deduction ?? 0));
                const note = payNote(e, attendanceDays, L);
                return (
                  <tr key={e.id} className="border-b border-line/60 last:border-0 hover:bg-elevated">
                    <td className="p-3 font-semibold">{e.emp_name}
                      {note && <div className="text-[11px] font-normal text-muted">{note}</div>}
                      {e.notes ? <div className="text-[11px] font-normal text-muted">{e.notes}</div> : null}
                    </td>
                    <td className="num p-3 text-end">{moneyIn(e.base_salary, cur)}</td>
                    <td className="num p-3 text-end">{e.base_pay != null ? moneyIn(e.base_pay, cur) : "—"}</td>
                    <td className={`num p-3 text-end ${plus.isZero() ? "text-muted" : "text-success-ink"}`}>{moneyIn(plus, cur)}</td>
                    <td className={`num p-3 text-end ${minus.isZero() ? "text-muted" : "text-danger"}`}>{moneyIn(minus, cur)}</td>
                    <td className="num p-3 text-end">
                      {moneyIn(e.advances ?? 0, cur)}
                      {D(e.advances_carried ?? 0).gt(0) && <div className="text-[10px] text-muted">{L("يُرحَّل منها", "Carried:")} {moneyIn(e.advances_carried!, cur)}</div>}
                    </td>
                    <td className="num p-3 text-end font-black">{moneyIn(e.net_salary, cur)}</td>
                    <td className="p-3">
                      <div className="flex justify-end gap-1">
                        <Button variant="ghost" size="icon" className="size-8 px-0!" aria-label={L(`تفصيل أيام ${e.emp_name}`, `Details of ${e.emp_name}`)} onClick={() => setDetail(e)}>
                          <ListChecks className="size-4" />
                        </Button>
                        {adjustable && (
                          <Button variant="ghost" size="icon" className="size-8 px-0!" aria-label={L(`تعديل راتب ${e.emp_name}`, `Change the pay of ${e.emp_name}`)} onClick={() => openAdjust(e)}>
                            <Pencil className="size-4" />
                          </Button>
                        )}
                        <Button variant="ghost" size="sm" className="h-8 text-xs" onClick={() => printSlip(e)}>
                          {L("إيصال المرتب", "Payslip")}
                        </Button>
                      </div>
                    </td>
                  </tr>
                );
              })}
              <tr className="bg-elevated font-black">
                <td className="p-3">{L("الإجمالي", "Total")}</td>
                <td colSpan={5} />
                <td className="num p-3 text-end">{moneyIn(totalNet, cur)}</td>
                <td />
              </tr>
            </tbody>
          </table>
        </div>
        }>
          <div className="flex flex-col gap-3">
            <p className="flex flex-wrap items-baseline justify-between gap-x-4 px-1">
              <span className="text-[13px] text-muted-foreground">{L("إجمالي الصافي", "Total net")}</span>
              <strong className="num text-xl font-semibold tracking-tight">{moneyIn(totalNet, cur)}</strong>
            </p>
            <ListRows label={L("رواتب الشهر", "The month's payroll")}>
              {rows.map((e) => (
                <ListRow key={e.id} wholeName title={e.emp_name} openLabel={L(`${e.emp_name} · تفصيل الراتب`, `${e.emp_name} · pay details`)} onOpen={() => setDetail(e)}
                         amount={<span className="num">{moneyIn(e.net_salary, cur)}</span>} details={uncut(e.position, payNote(e, attendanceDays, L))} />
              ))}
            </ListRows>
          </div>
        </ResponsiveList>
      )}
    </div>
  );
}

const KIND: Record<Kind, [ar: string, en: string]> = { advance: ["سلفة", "advance"], deduction: ["خصم", "deduction"], bonus: ["مكافأة", "bonus"] };

function useSayChange(cur: string) {
  const { L } = useText();
  return (c: Change) => {
    if (c.what === "attendance") return L("الحضور", "attendance");
    if (c.what === "lateness") return L("إعدادات التأخير بتاعته", "their lateness settings");
    if (c.what === "hired") return L("تاريخ التعيين", "start date");
    if (c.what === "shift") return L(`الوردية كانت ${c.from ?? "مش محددة"} وبقت ${c.to ?? "مش محددة"}`, `shift was ${c.from ?? "not set"}, now ${c.to ?? "not set"}`);
    if (c.what === "salary") return L(`المرتب كان ${moneyIn(c.from, cur)} وبقى ${moneyIn(c.to, cur)}`, `salary was ${moneyIn(c.from, cur)}, now ${moneyIn(c.to, cur)}`);
    if (c.what === "left") return c.to ? L(`آخر يوم شغل ${dayMonth(c.to)}`, `last day worked ${dayMonth(c.to)}`) : L("رجع الشغل", "back at work");
    if (c.what === "missing" && c.back) return L("رجع الشغل بعد الحساب", "back at work since the calculation");
    if (c.what === "missing") return L("اتضاف بعد الحساب", "added after the calculation") + (c.hired ? "" : L("، ومن غير تاريخ تعيين", ", with no start date"));
    if (c.what === "advances") return L(`السلف كانت ${moneyIn(c.from, cur)} وبقت ${moneyIn(c.to, cur)}`, `advances were ${moneyIn(c.from, cur)}, now ${moneyIn(c.to, cur)}`);
    const [ar, en] = KIND[c.what];
    return L(`${ar} ${moneyIn(c.amount, cur)} بتاريخ ${dayMonth(c.date)}`, `${en} of ${moneyIn(c.amount, cur)} on ${dayMonth(c.date)}`) + (c.change === "removed" ? L(" اتشالت", ", removed") : "");
  };
}

/** The first few of a list, the rest with a tap. */
function Few<T>({ items, children, className }: { items: T[]; children: (item: T) => ReactNode; className?: string }) {
  const { L } = useText();
  const [all, setAll] = useState(false);
  const more = items.length - SHOWN;
  return (
    <ul className={className}>
      {(all ? items : items.slice(0, SHOWN)).map(children)}
      {more > 0 && !all && <li><button type="button" className={LINK} onClick={() => setAll(true)}>{L(`و${more} كمان`, `and ${more} more`)}</button></li>}
    </ul>
  );
}

function ChangeLines({ people, cur }: { people: Changed[]; cur: string }) {
  const { L } = useText();
  const say = useSayChange(cur);
  return (
    <Few items={people} className="mt-1">
      {(p) => <li key={p.employee_id} className="py-1"><strong className="font-semibold">{p.name}:</strong> {p.changes.map(say).join(L("، ", "; "))}</li>}
    </Few>
  );
}

/** What changed after the month was calculated, and for whom, in place of the month's next step. */
/** Not settings the shop changed: a release did (recalculation.py). */
const COUNTED_ONCE = "missed_punch_counted_once", AWAY_COUNTED = "days_away_counted";

function ChangedSince({ people, rules, cur }: { people: Changed[]; rules: string[]; cur: string }) {
  const { L } = useText();
  const missing = people.flatMap((p) => p.changes.filter((c) => c.what === "missing"));
  const theirs = rules.filter((k) => k !== COUNTED_ONCE && k !== AWAY_COUNTED);
  return (
    <div role="status" className="mt-4 rounded-xl border border-line p-3 text-sm">
      <p className="font-semibold">{L("في حاجة اتغيرت بعد الحساب", "Something changed after the calculation")}</p>
      {rules.includes(COUNTED_ONCE) && <p className="py-1">{L("خصم نسيان البصمة بقى بيتحسب مرة واحدة. كان بيتحسب مرتين لما بصمة الخروج تنقص.", "The deduction for a missed punch is now taken once. A missed check-out used to take it twice.")}</p>}
      {rules.includes(AWAY_COUNTED) && <p className="py-1">{L("الإجازة والمأمورية اللي متسجلين من غير وقت بقوا بيتحسبوا. كانوا بيتحسبوا غياب.", "A leave or an errand recorded with no time is now counted. It used to be taken for an absence.")}</p>}
      {theirs.length > 0 && <p className="py-1">{L("إعدادات الرواتب:", "Payroll settings:")} {[...new Set(theirs.map((k) => ruleName(k, L)))].join(L("، ", ", "))}</p>}
      <ChangeLines people={people} cur={cur} />
      {missing.some((c) => !c.back && !c.hired) && <p className="py-1 text-muted">{L("اللي مالوش تاريخ تعيين بيدخل في الشهر ده. لو بدأ بعده، اكتب تاريخ تعيينه قبل ما تحسب.", "Someone with no start date is counted in this month. If they started after it, write their start date before you calculate.")}</p>}
      {missing.some((c) => c.back) && <p className="py-1 text-muted">{L("اللي رجع الشغل بيدخل في الشهر ده. لو رجع بعده، غيّر تاريخ تعيينه ليوم رجوعه قبل ما تحسب.", "Someone who came back is counted in this month. If they came back after it, change their start date to the day they returned before you calculate.")}</p>}
    </div>
  );
}

/** What changed after the approval. The month is paid as approved, and the next one counts it; but for a last day,
 *  which only this month could, and whoever isn't in it, who is said of a paid month too. */
function SinceApproval({ people, paid, cur }: { people: Changed[]; paid: boolean; cur: string }) {
  const { L } = useText();
  const only = (kind: "left" | "missing" | null) => people.map((p) => ({ ...p, changes: p.changes.filter((c) => (c.what === "left" || c.what === "missing" ? c.what : null) === kind) })).filter((p) => p.changes.length > 0);
  const next = only(null), left = only("left"), missing = only("missing"), one = missing.length === 1;
  return (
    <div role="status" className="mt-4 space-y-3 text-sm text-muted">
      {missing.length > 0 && (
        <div className="text-ink">
          <p>{one ? L("في موظف مش في مرتبات الشهر ده،", "This employee isn't in the month's payroll,") : L("في موظفين مش في مرتبات الشهر ده،", "These employees aren't in the month's payroll,")}{" "}
            {paid ? one ? L("والشهر اتصرف من غيره.", "and it was paid without them.") : L("والشهر اتصرف من غيرهم.", "and it was paid without them.")
              : L(`والشهر هيتصرف زي ما اتعتمد. عشان ${one ? "تضيفه" : "تضيفهم"}، افتح الشهر تاني.`, "and it is paid as approved. To add them, open the month again.")}</p>
          <Few items={missing} className="mt-1">{(p) => <li key={p.employee_id} className="py-1"><strong className="font-semibold"><bdi>{p.name}</bdi></strong></li>}</Few>
        </div>
      )}
      {next.length > 0 && <div><p>{L("اتغير بعد الاعتماد، وهيتحسب الشهر الجاي", "Changed since the approval, and counted next month")}</p><ChangeLines people={next} cur={cur} /></div>}
      {left.length > 0 && <div><p>{L("آخر يوم شغل اتغيّر بعد الاعتماد، والشهر هيتصرف زي ما اتعتمد. لو عايز تحسبه بأيامهم، افتح الشهر تاني.", "The last day worked changed since the approval, and the month is paid as approved. To pay by their days, open the month again.")}</p><ChangeLines people={left} cur={cur} /></div>}
    </div>
  );
}

/** Advances from earlier months, and deductions and bonuses recorded after theirs was approved, seen before the month is
 *  approved: each counts in it, is left for later, or was settled outside the payroll. */
function EarlierRecords({ items, busy, onDecide, cur }: {
  items: EarlierRecord[]; busy: boolean; cur: string; onDecide: (a: EarlierRecord, state: EarlierRecord["state"], reason?: string) => void;
}) {
  const { L } = useText();
  const books = useModulesStore((s) => s.hasModule("accounting"));
  const [asking, setAsking] = useState<{ advance: EarlierRecord; state: "left_out" | "settled"; reason: string } | null>(null);
  const collected = items.filter((a) => a.state === "collect");
  const sum = (of: (a: EarlierRecord) => boolean) => collected.filter(of).reduce((total, a) => total.plus(D(a.amount)), D(0));
  const taken = sum((a) => a.kind !== "bonus"), added = sum((a) => a.kind === "bonus");
  const advances = items.every((a) => a.kind === "advance");
  const title = advances ? L("سلف من شهور فاتت", "Advances from earlier months") : L("سلف وخصومات ومكافآت من شهور فاتت", "Advances, deductions and bonuses from earlier months");
  /** Arabic says it as the word is: السلفة والمكافأة، والخصم. */
  const of = (a: EarlierRecord, she: string, he: string) => (a.kind === "deduction" ? he : she);
  const kind = (a: EarlierRecord) => L(...KIND[a.kind]);
  const settled = (a: EarlierRecord) => L(of(a, "اتسوّت قبل كده", "اتسوّى قبل كده"), "Already settled");
  const about = (a: EarlierRecord) => L(`${kind(a)} ${a.name}، ${moneyIn(a.amount, cur)} بتاريخ ${fmtDate(a.date)}`, `${a.name}'s ${kind(a)} of ${moneyIn(a.amount, cur)} on ${fmtDate(a.date)}`);
  return (
    <section aria-label={title} className="mt-4 rounded-xl border border-line p-3 text-sm">
      <p className="font-semibold">
        {title}
        {taken.gt(0) && <span className="font-normal text-muted">{L(`، هيتخصم منها ${moneyIn(taken, cur)} مع الشهر ده`, `: ${moneyIn(taken, cur)} will be deducted this month`)}</span>}
        {added.gt(0) && <span className="font-normal text-muted">{L(`، وهيتضاف ${moneyIn(added, cur)}`, `, ${moneyIn(added, cur)} added`)}</span>}
      </p>
      <Few items={items} className="mt-1 divide-y divide-line">
        {(a) => (
          <li key={a.id} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2">
            <span className="flex min-w-0 flex-wrap gap-x-4">
              <strong className="font-semibold">{a.name}</strong>
              <span>{!advances && `${kind(a)} `}{moneyIn(a.amount, cur)}</span>
              <span className="text-muted">{fmtDate(a.date)}</span>
              {a.note && <span className="text-muted">{a.note}</span>}
              {a.state !== "collect" && (
                <span className="basis-full text-muted">{a.state === "left_out" ? L(of(a, "متسابة الشهر ده", "متساب الشهر ده"), "Left out this month") : settled(a)}: {a.reason}</span>
              )}
            </span>
            <span className="flex flex-wrap gap-x-4 max-md:w-full">
              {a.state === "collect" ? (
                <>
                  <button type="button" disabled={busy} className={LINK} aria-label={L(`سيب ${about(a)}`, `Leave out ${about(a)}`)}
                          onClick={() => setAsking({ advance: a, state: "left_out", reason: "" })}>{L(of(a, "سيبها الشهر ده", "سيبه الشهر ده"), "Leave out this month")}</button>
                  <button type="button" disabled={busy} className={LINK} aria-label={L(`${about(a)} ${settled(a)}`, `${about(a)} is already settled`)}
                          onClick={() => setAsking({ advance: a, state: "settled", reason: "" })}>{settled(a)}</button>
                </>
              ) : (
                <button type="button" disabled={busy} className={LINK} aria-label={L(`احسب ${about(a)}`, `Count ${about(a)}`)}
                        onClick={() => onDecide(a, "collect")}>{L(a.kind === "bonus" ? "ضيفها الشهر ده" : of(a, "اخصمها الشهر ده", "اخصمه الشهر ده"), a.kind === "bonus" ? "Add it this month" : "Deduct it this month")}</button>
              )}
            </span>
          </li>
        )}
      </Few>
      <Modal open={!!asking} onClose={() => setAsking(null)}
             title={asking ? L(`ال${kind(asking.advance)}: ${asking.state === "settled" ? settled(asking.advance) : of(asking.advance, "سيبها الشهر ده", "سيبه الشهر ده")}`,
               asking.state === "settled" ? `The ${kind(asking.advance)} is already settled` : `Leave the ${kind(asking.advance)} out this month`) : ""}>
        {asking && (
          <form className="flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); if (!asking.reason.trim()) return; onDecide(asking.advance, asking.state, asking.reason.trim()); setAsking(null); }}>
            <p className="text-sm">{about(asking.advance)}</p>
            <p className="text-sm text-muted">
              {asking.state === "settled" ? asking.advance.kind !== "advance" ? L(of(asking.advance, "مش هتتحسب في أي شهر.", "مش هيتحسب في أي شهر."), "No month will count it.") : L("مش هتتخصم من أي شهر. لو الموظف رجّعها كاش، الغيها من السلف عشان الفلوس تدخل الخزنة.", "No month will deduct it. If it was paid back in cash, cancel it in Advances instead, so the money goes into the safe.")
                : L(of(asking.advance, "هتظهر تاني مع الشهر الجاي.", "هيظهر تاني مع الشهر الجاي."), "It comes up again next month.")}
            </p>
            {asking.state === "settled" && books && asking.advance.kind === "advance" && (
              <p className="text-sm font-semibold">{L("القيد لسه هيتعمل: السلفة هتفضل على الموظف في الدفاتر لحد ما المحاسب يسجّل قيد التسوية.", "The entry is still to be made: in the books the employee owes the advance until an accountant records it.")}</p>
            )}
            <div>
              <label htmlFor="earlier-reason" className="mb-1 block text-xs font-semibold text-muted">{L("السبب", "Reason")}</label>
              <Input id="earlier-reason" autoFocus maxLength={500} value={asking.reason} onChange={(e) => setAsking({ ...asking, reason: e.target.value })} />
            </div>
            <div className="flex justify-end gap-2 max-md:[&_button]:h-11">
              <Button type="button" variant="outline" onClick={() => setAsking(null)}>{L("رجوع", "Back")}</Button>
              <Button type="submit" disabled={!asking.reason.trim()}>{L("حفظ", "Save")}</Button>
            </div>
          </form>
        )}
      </Modal>
    </section>
  );
}

/** A picked answer is outlined, so the only filled button is the one that saves. */
const PICKED = "aria-pressed:border-primary aria-pressed:font-semibold";

/** What only the shop can say, before its first month: a zero, a whole salary or a day's price would each be a guess.
 *  Nothing is picked for it. Without attendance the salary is whole, so the other questions don't come up. */
function AskFirst({ asks, noAttendance, onAnswer }: { asks: Answer[]; noAttendance: boolean; onAnswer: (settings: Partial<HrSettings>) => void }) {
  const { L } = useText();
  const [records, setRecords] = useState(false);
  const [picked, setPicked] = useState("");
  const [typed, setTyped] = useState("");
  const [leave, setLeave] = useState("");
  const days = picked || typed;
  const counted = !asks.includes("records_attendance") || records;
  const whole = (typed: string, min: number) => /^\d{1,2}$/.test(typed.trim()) && Number(typed) >= min && Number(typed) <= 31;
  const askDays = asks.includes("days_in_month"), askLeave = asks.includes("paid_leave_days");
  const ready = (!askDays || whole(days, 1)) && (!askLeave || whole(leave, 0));
  const yes = () => (askDays || askLeave ? setRecords(true) : onAnswer({ records_attendance: true }));
  return (
    <form className="flex flex-col gap-5" onSubmit={(e) => {
      e.preventDefault();
      if (ready) onAnswer({ ...(records && { records_attendance: true }), ...(askDays && { days_in_month: Number(days) }), ...(askLeave && { paid_leave_days: Number(leave) }) });
    }}>
      {asks.includes("records_attendance") && (
        <div role="group" aria-labelledby="ask-attendance" className="flex flex-col gap-3">
          <div>
            <h2 id="ask-attendance" className="text-base font-semibold">{L("المحل بيسجّل حضور الموظفين؟", "Do you record attendance?")}</h2>
            {noAttendance && <p className="mt-1 text-sm text-muted">{L("مفيش حضور متسجل لحد دلوقتي، والمرتبات بتتحسب على أساس إجابتك.", "No attendance is recorded so far, and pay is worked out from your answer.")}</p>}
          </div>
          <div className="flex flex-wrap gap-2 max-md:flex-col">
            <Button type="button" variant="outline" onClick={() => onAnswer({ records_attendance: false })}>{L("لأ، كل موظف بياخد مرتبه كامل", "No, everyone gets the full salary")}</Button>
            <Button type="button" variant="outline" className={PICKED} aria-pressed={records} onClick={yes}>{L("أيوه، المرتب بيتحسب من الحضور", "Yes, pay is worked out from it")}</Button>
          </div>
        </div>
      )}
      {counted && askDays && (
        <div role="group" aria-labelledby="ask-days">
          <label id="ask-days" htmlFor="ask-days-box" className="text-base font-semibold">{L("المرتب بيتقسم على كام يوم في الشهر؟", "How many days is the month's salary divided by?")}</label>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            {["26", "30"].map((n) => (
              <Button key={n} type="button" variant="outline" className={`num min-w-14 ${PICKED}`} aria-pressed={picked === n} onClick={() => { setPicked(n); setTyped(""); }}>{n}</Button>
            ))}
            <Input id="ask-days-box" inputMode="numeric" maxLength={2} autoComplete="off" className="num w-28 max-md:h-11" placeholder={L("رقم تاني", "Another")}
                   value={typed} onChange={(e) => { setTyped(latinDigits(e.target.value)); setPicked(""); }} />
          </div>
        </div>
      )}
      {counted && askLeave && (
        <div>
          <label htmlFor="ask-leave" className="text-base font-semibold">{L("كام يوم إجازة بأجر في الشهر؟", "How many paid leave days a month?")}</label>
          <p className="mt-1 text-sm text-muted">{L("لو مفيش، اكتب 0.", "If there are none, write 0.")}</p>
          <Input id="ask-leave" inputMode="numeric" maxLength={2} autoComplete="off" className="num mt-3 w-28 max-md:h-11" value={leave} onChange={(e) => setLeave(latinDigits(e.target.value))} />
        </div>
      )}
      {counted && (askDays || askLeave) && <div><Button type="submit" disabled={!ready}>{L("حفظ", "Save")}</Button></div>}
      <p className="text-sm text-muted">{L("تقدر تغيّر إجابتك بعدين من «حساب المرتبات» في الإعدادات.", "You can change your answer later in Payroll rules, in Settings.")}</p>
    </form>
  );
}

const SHOWN = 5;
const LINK = "font-semibold text-ink underline underline-offset-4 max-md:block max-md:min-h-11 max-md:w-fit max-md:py-3";

/** To the payroll rules, at the one that is meant. */
function ToRule({ rule, children }: { rule: string; children: ReactNode }) {
  const { tenantTo } = useTenantNav();
  return <Link to={tenantTo(`/settings/payroll?at=hr.${rule}`)} className={LINK}>{children}</Link>;
}

/** Before the month is approved: what isn't counted, and for whom, as no shift gives the hour it would start from or its price. */
function WithoutShift({ entries, draft }: { entries: Entry[]; draft: boolean }) {
  const { L } = useText();
  const [all, setAll] = useState(false);
  if (!entries.length) return null;
  const more = entries.length - SHOWN;
  // Whoever missed a punch first, so folding the list never hides them.
  const names = [...entries].sort((a, b) => (b.not_counted?.missed_punches ?? 0) - (a.not_counted?.missed_punches ?? 0));
  const has = (part: keyof NotCounted) => entries.some((e) => e.not_counted?.[part]);
  const parts = [has("overtime") && L("الإضافي", "overtime"), has("lateness") && L("خصم التأخير", "lateness"),
    has("missed_punches") && L("خصم نسيان البصمة", "missed punches")].filter(Boolean) as string[];
  return (
    <div role="status" className="mt-4 rounded-xl border border-line p-3 text-sm">
      <p className="font-semibold">
        {L(`موظفين ليهم حضور ومالهمش وردية: ${entries.length}.`, `Employees with attendance but no shift: ${entries.length}.`)}{" "}
        {parts.length === 1 && has("overtime") ? L("الإضافي بتاعهم مش محسوب.", "Their overtime isn't counted.")
          : L(`مش محسوب ليهم: ${parts.join("، ")}.`, `Not counted for them: ${parts.join(", ")}.`)}
      </p>
      <ul className="mt-1 flex flex-wrap gap-x-5 md:gap-y-1">
        {(all ? names : names.slice(0, SHOWN)).map((e) => (
          <li key={e.id}>
            <Link to={`/hr?${new URLSearchParams({ tab: "employees", q: e.emp_name.slice(0, 100), employee: e.employee_id })}`} className={LINK}
                  aria-label={L(`تحديد وردية ${e.emp_name}`, `Set the shift of ${e.emp_name}`)}>{e.emp_name}</Link>
            {!!e.not_counted?.missed_punches && (
              <span className="text-xs text-muted max-md:-mt-2 max-md:block md:ms-1.5">{L(`نسيان بصمة: ${e.not_counted.missed_punches}`, `missed punches: ${e.not_counted.missed_punches}`)}</span>
            )}
          </li>
        ))}
        {more > 0 && !all && (
          <li><button type="button" className={LINK} onClick={() => setAll(true)}>{L(`و${more} كمان`, `and ${more} more`)}</button></li>
        )}
      </ul>
      <p className="mt-1 text-muted">
        {draft ? L("حدد الوردية من اسم الموظف وبعدها أعد الحساب، أو عدّل المبلغ بإيدك من تعديل الراتب.", "Choose a name to set the shift, then calculate again. Or change the amount by hand in Change pay.")
          : L("عشان يتحسب، حدد الوردية وأعد فتح الشهر واحسبه تاني. أو عدّل المبلغ بإيدك من تعديل الراتب.", "To count it, set the shift, open the month again and calculate it. Or change the amount by hand in Change pay.")}{" "}
        {more > 0 && <ToRule rule="default_shift">{L("وردية واحدة لكل اللي مالهمش", "One shift for everyone without")}</ToRule>}
      </p>
    </div>
  );
}

/** Who stopped working and isn't paid right in the month: why, and what puts it right. */
function Leavers({ people }: { people: Leaver[] }) {
  const { L } = useText();
  if (!people.length) return null;
  const noDay = people[0].needs === "day"; // the month is paid one way, so they all need the same
  return (
    <div role="status" className="mt-4 rounded-xl border border-line p-3 text-sm">
      <p className="font-semibold">{noDay ? L("اتوقفوا ومحدش كتب آخر يوم اشتغلوه", "Stopped, and nobody wrote their last day")
        : L("اتوقفوا قبل حساب الشهر، فمش داخلين فيه", "Stopped before the month was calculated, so not in it")}</p>
      <Few items={people} className="mt-1 flex flex-wrap gap-x-5 md:gap-y-1">
        {(p) => (
          <li key={p.id}>
            <Link to={`/hr?${new URLSearchParams({ tab: "employees", q: p.name.slice(0, 100), employee: p.id, at: "last-day" })}`} className={LINK}
                  aria-label={L(`آخر يوم شغل ${p.name}`, `The last day of ${p.name}`)}>{p.name}</Link>
            {p.left_on && <span className="text-xs text-muted max-md:-mt-2 max-md:block md:ms-1.5">{L(`آخر يوم ${dayMonth(p.left_on)}`, `last day ${dayMonth(p.left_on)}`)}</span>}
          </li>
        )}
      </Few>
      <p className="mt-1 text-muted">{noDay ? L("لو اشتغلوا في الشهر ده، دوس على الاسم واكتب آخر يوم، وبعدها احسب الشهر تاني عشان ياخدوا بأيامهم.", "If they worked this month, choose a name to write their last day, then calculate the month again to pay them by days.")
        : L("لو ليهم أيام فيه، رجّعهم واحسب الشهر وبعدها وقّفهم تاني.", "If they are owed days in it, bring them back, calculate the month, then stop them again.")}</p>
    </div>
  );
}

/** How the month is calculated, when it isn't simply from its attendance. */
function PayBasis({ whole, stale, adjustable, attendanceDays, from }: { whole: boolean; stale: boolean; adjustable: boolean; attendanceDays: number; from?: string | null }) {
  const { L } = useText();
  if (stale) {
    return <p role="status" className="mt-3 text-sm">{L("طريقة الحساب اتغيّرت بعد ما الشهر ده اتحسب. أعد الحساب عشان المرتبات تمشي عليها.", "How pay is worked out changed after this month was calculated. Calculate again to apply it.")}</p>;
  }
  if (whole && adjustable && from) {
    return (
      <p className="mt-3 text-sm text-muted">
        <strong className="font-semibold text-ink">{L(`الحضور هيبدأ يتحسب من ${dayMonth(`${from}-01`)}.`, `Attendance counts from ${dayMonth(`${from}-01`)}.`)}</strong>{" "}
        {L("الشهر ده بيتدفع كامل، واللي بدأ أو ساب في نصه بياخد بأيامه.", "This month is paid in full. Whoever joined or left during it is paid by days.")}
      </p>
    );
  }
  if (whole) {
    return (
      <p className="mt-3 text-sm text-muted">
        <strong className="font-semibold text-ink">{L("من غير حضور:", "Without attendance:")}</strong>{" "}
        {L("المحل مابيسجّلش حضور، فكل موظف بياخد مرتبه كامل، واللي بدأ أو ساب في نص الشهر بياخد بأيامه.",
          "you don't record attendance, so everyone gets the full salary. Whoever joined or left during the month is paid by days.")}{" "}
        {adjustable && <ToRule rule="records_attendance">{L("تغيير", "Change")}</ToRule>}
      </p>
    );
  }
  if (!adjustable || attendanceDays > 0) return null;
  return (
    <div role="status" className="mt-3 rounded-xl border border-line p-3 text-sm">
      <p>{L("مفيش حضور متسجل في الشهر ده، فمفيش أيام شغل تتحسب. الحضور لسه ماتسجلش، ولا المحل مابيسجّلش حضور؟",
        "No attendance is recorded in this month, so there are no days to pay. Is it still to be recorded, or don't you record attendance?")}</p>
      <p className="mt-1 flex flex-wrap gap-x-5">
        <Link to="/hr?tab=attendance" className={LINK}>{L("تسجيل الحضور", "Record attendance")}</Link>
        <ToRule rule="records_attendance">{L("المحل مابيسجّلش حضور", "We don't record it")}</ToRule>
      </p>
    </div>
  );
}

const ENTRY_LINES: { key: string; label: string; en: string; sign: "+" | "−" | "" }[] = [
  { key: "base_salary", label: "الراتب الأساسي", en: "Salary", sign: "" },
  { key: "base_pay", label: "المستحق عن ساعات العمل", en: "Earned for the hours worked", sign: "" },
  { key: "overtime_pay", label: "العمل الإضافي", en: "Overtime", sign: "+" },
  { key: "bonus_payment", label: "أيام إضافية", en: "Extra days", sign: "+" },
  { key: "bonus", label: "مكافآت", en: "Bonuses", sign: "+" },
  { key: "drawer_variance", label: "فرق الدرج", en: "Drawer difference", sign: "+" },
  { key: "lateness_deduction", label: "خصم التأخير والانصراف المبكر", en: "Lateness and early leave", sign: "−" },
  { key: "deductions", label: "خصومات", en: "Deductions", sign: "−" },
  { key: "advances", label: "سلف", en: "Advances", sign: "−" },
  { key: "advances_carried", label: "منها يُرحَّل للشهر التالي", en: "Of which carried to next month", sign: "" },
  { key: "net_salary", label: "الصافي", en: "Net", sign: "" },
];

/** What a day adds to its row on a phone: only what isn't a plain full day. */
const dayExtras = (day: Day, L: Say) => [
  day.late_minutes > 0 && L(`تأخير ${day.late_minutes} د`, `${day.late_minutes} min late`),
  !!day.early_minutes && L(`انصراف مبكر ${day.early_minutes} د`, `left ${day.early_minutes} min early`),
  day.overtime_hours > 0 && L(`إضافي ${day.overtime_hours} س`, `${day.overtime_hours} h overtime`),
].filter(Boolean).join(" · ");

function BreakdownModal({ entry, onClose, currency, onAdjust, onPrint }: {
  entry: Entry | null; onClose: () => void; currency: string; onAdjust?: (e: Entry) => void; onPrint: (e: Entry) => void;
}) {
  const { en, L } = useText();
  const q = useQuery({
    queryKey: ["payroll-breakdown", entry?.id],
    queryFn: () => api.get<Breakdown>(`/hr/payroll/${entry!.id}/breakdown`),
    enabled: !!entry,
  });
  const d = q.data;
  const paid = entry?.without_attendance;
  const statusOf = (day: Day) => { const st = ATTENDANCE_STATUS[day.status]; return st ? L(st.label, st.en) : day.status; };
  const wholeMonth = !!paid && paid.days === paid.of;
  const shown = (key: string) => key === "net_salary" || key === "base_salary"
    || (!D(String(d!.entry[key])).isZero() && !(key === "base_pay" && wholeMonth));
  const noShift = (d?.breakdown ?? []).some((day) => day.no_shift && (day.check_in || day.check_out));
  const paidAnyway = noShift || (d?.breakdown ?? []).some((day) => day.credited_hours && !day.no_shift);
  return (
    <Modal open={!!entry} onClose={onClose} title={L(`تفصيل راتب ${entry?.emp_name ?? ""}`, `Pay of ${entry?.emp_name ?? ""}`)} wide>
      {q.isLoading ? <Rows n={4} /> : q.isError ? (
        <ErrorBox message={(q.error as Error).message} onRetry={() => q.refetch()} />
      ) : d && entry ? (
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap gap-2 max-md:[&_button]:h-11">
            {onAdjust && <Button variant="outline" size="sm" onClick={() => onAdjust(entry)}><Pencil size={16} /> {L("تعديل الراتب", "Change pay")}</Button>}
            <Button variant="outline" size="sm" onClick={() => onPrint(entry)}><FileText size={16} /> {L("إيصال المرتب", "Payslip")}</Button>
          </div>
          <table className="w-full text-sm [&_td.num]:whitespace-nowrap">
            <tbody>
              {ENTRY_LINES.filter((l) => d.entry[l.key] != null && shown(l.key)).map((l) => (
                <tr key={l.key} className={`border-b border-line/60 ${l.key === "net_salary" ? "font-black" : ""}`}>
                  <td className="p-2">{paid && l.key === "base_pay" ? paidWords(paid, L) : L(l.label, l.en)}</td>
                  <td className="num p-2 text-end">{l.sign ? `${signedMoney(l.sign, String(d.entry[l.key]))} ${currency}` : moneyIn(String(d.entry[l.key]), currency)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {entry.notes && <p className="text-sm text-muted">{entry.notes}</p>}
          {paid && <p className="text-sm text-muted">{L("محسوب من غير حضور", "Worked out without attendance")}{wholeMonth ? `: ${paidWords(paid, L)}` : ""}.</p>}
          {paidAnyway && (
            <p className="rounded-xl border border-line p-3 text-sm">
              {noShift
                ? L("لا توجد وردية محددة لهذا الموظف، فحُسب كل يوم حضور يومًا كاملًا، من غير إضافي ولا خصم تأخير أو نسيان بصمة. تحددها من بيانات الموظف.",
                  "This employee has no shift, so each day attended is a full day, with no overtime and nothing deducted for lateness or a missed punch. You set one in the employee's details.")
                : L("التأخير والانصراف المبكر يظهران هنا ولم يُخصم شيء مقابلهما، لأن قاعدة الخصم لم تُحدَّد. تحددها من إعدادات الرواتب.",
                  "Lateness and leaving early are shown here, and nothing is deducted for them because no deduction rule is set. You set one in the payroll settings.")}
            </p>
          )}
          {!paid && <ResponsiveList tableFrom={700} table={
          <div className="max-h-96 overflow-auto rounded-xl border border-line">
            <table className="w-full text-xs">
              <thead className="sticky top-0 bg-card">
                <tr className="border-b border-line text-muted">
                  <th className="p-2 text-start">{L("اليوم", "Day")}</th>
                  <th className="p-2 text-start">{L("الحالة", "Status")}</th>
                  <th className="p-2 text-start">{L("حضور", "In")}</th>
                  <th className="p-2 text-start">{L("انصراف", "Out")}</th>
                  <th className="p-2 text-end">{L("ساعات", "Hours")}</th>
                  <th className="p-2 text-end">{L("تأخير (د)", "Late (min)")}</th>
                  <th className="p-2 text-end">{L("انصراف مبكر (د)", "Left early (min)")}</th>
                  <th className="p-2 text-end">{L("إضافي (س)", "Overtime (h)")}</th>
                  <th className="p-2 text-start">{L("ملاحظة", "Note")}</th>
                </tr>
              </thead>
              <tbody>
                {(d.breakdown ?? []).map((day) => {
                  const st = ATTENDANCE_STATUS[day.status] ?? { label: day.status, en: day.status, tone: "muted" as const };
                  return (
                    <tr key={day.date} className="border-b border-line/50 last:border-0">
                      <td className="p-2 whitespace-nowrap">{fmtDate(day.date)}</td>
                      <td className="p-2"><Badge tone={st.tone}>{L(st.label, st.en)}</Badge></td>
                      <td className="num p-2" dir="ltr">{clockOf(day.check_in)}</td>
                      <td className="num p-2" dir="ltr">{clockOf(day.check_out)}</td>
                      <td className="num p-2 text-end">{day.work_hours || "—"}</td>
                      <td className="num p-2 text-end">{day.late_minutes || "—"}</td>
                      <td className="num p-2 text-end">{day.early_minutes || "—"}</td>
                      <td className="num p-2 text-end">{day.overtime_hours || "—"}</td>
                      <td className="p-2 text-muted">{dayNote(day.note, en, day.no_shift)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          }>
            <ListRows label={L("أيام الشهر", "The month's days")}>
              {(d.breakdown ?? []).map((day) => (
                <ListRow key={day.date} title={fmtDate(day.date)}
                         amount={day.status === "present" ? <span className="num">{day.no_shift && !day.work_hours ? "—" : <>{day.work_hours} {L("س", "h")}</>}</span>
                           : <span className={day.status === "absent" ? "text-destructive-ink" : "font-normal text-muted-foreground"}>{statusOf(day)}</span>}
                         details={[day.check_in && <span className="num" dir="ltr">{clockOf(day.check_in)}{day.check_out && ` – ${clockOf(day.check_out)}`}</span>,
                                   day.note !== ATTENDANCE_STATUS[day.status]?.label && dayNote(day.note, en, day.no_shift)]}
                         aside={dayExtras(day, L)} />
              ))}
            </ListRows>
          </ResponsiveList>}
        </div>
      ) : null}
    </Modal>
  );
}
