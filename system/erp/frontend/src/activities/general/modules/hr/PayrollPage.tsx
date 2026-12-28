/**
 * PAGE CONTRACT
 * Page: الرواتب (/hr/payroll)
 * User: مسؤول الرواتب (payroll)، المعتمد (payroll:approve)، الصارف (payroll:pay)
 * Purpose: حساب رواتب الشهر من الحضور، أو المرتب كامل في محل مابيسجّلش حضور (إعداد)، تعديلات كل راتب (مكافأة، خصم، فرق درج) وتفصيل أيامه، ثم
 * التقديم والاعتماد والصرف؛ إعادة فتح شهر معتمد بتأكيد. ما لا يغطيه الصافي من السلف يُرحَّل للشهر التالي.
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Calculator, CheckCircle2, Coins, FileText, ListChecks, LockOpen, Pencil, Send } from "lucide-react";
import { ListRow, ListRows, ResponsiveList } from "@/components/app/list";
import { api } from "@/lib/api";
import { printDocument } from "@app/lib/documents";
import { D, date as fmtDate, dayMonth, readAmount, readSignedAmount } from "@/lib/format";
import { AmountInput, StillNeeded } from "@app/components/AmountInput";
import { amountProblem } from "@app/lib/amount";
import { Badge, Button, Card, ConfirmDialog, ErrorBox, Input, Modal, Spinner, useToast } from "@/components/ui";
import { useAuth } from "@/stores/auth";
import { PaySourceSelect, sourceFields } from "@app/components/PaySourceSelect";
import { moneyIn, useCurrency } from "@app/lib/currency";
import { ATTENDANCE_STATUS, clockOf, currentMonth, PERIOD_STATUS } from "./lib";
import { Rows } from "./components/common";
import { dayNote, type Say, useText } from "./strings";

// A month nobody calculated yet is a draft without an id (reading it creates nothing).
interface Period {
  id: string | null; month: string; status: "draft" | "review" | "approved" | "paid"; approved_amount?: string | null;
  /** What calculating it now goes by: attendance, whole salaries, or `ask`: the shop hasn't said which. */
  basis: "attendance" | "full" | "ask";
  /** Attendance records in the month. */
  attendance_days: number;
}
/** An entry paid without attendance: the days paid of the month's, the first of them when it isn't the 1st, and in words. */
interface Paid { days: number; of: number; from: string | null; words: string }
interface NotCounted { overtime: boolean; lateness: boolean; missed_punches: number }
interface Entry {
  id: string; employee_id: string; emp_name: string; position: string | null; net_salary: string; base_salary: string;
  base_pay: string | null; bonus: string | null; deductions: string | null; advances: string | null; advances_carried: string | null;
  lateness_deduction: string | null; overtime_pay: string | null; bonus_payment: string | null; drawer_variance: string | null;
  working_days: number | null; notes: string | null; without_attendance: Paid | null;
  /** Attended with no shift: what the shop's rules can't count for them. */
  not_counted?: NotCounted | null;
}
const paidWords = (p: Paid, L: Say) => L(p.words, p.from ? `From ${dayMonth(p.from)}: ${p.days} of ${p.of} days` : "The whole month");
/** What an entry needs said beside its pay: the part of the month paid, or that no attendance gave it none. */
const payNote = (e: Entry, attendanceDays: number, L: Say) =>
  e.without_attendance ? (e.without_attendance.from ? paidWords(e.without_attendance, L) : null)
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
  const [month, setMonth] = useState(currentMonth());
  const [paying, setPaying] = useState(false);
  const [paySource, setPaySource] = useState("");
  const [reopening, setReopening] = useState(false);
  const [adjusting, setAdjusting] = useState<{ entry: Entry; bonus: string; deductions: string; drawer_variance: string; notes: string } | null>(null);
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
    mutationFn: (records: boolean) => api.put("/hr/settings", { settings: { records_attendance: records } }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["hr-settings"] }); invalidate(L("حُفظت إجابتك", "Your answer is saved")); },
  });
  const submit = useMutation({ mutationFn: () => api.post(`/hr/payroll/period/submit?month=${month}`), onSuccess: () => invalidate(L("تم تقديم الشهر للمراجعة", "The month is sent for review")) });
  const approve = useMutation({ mutationFn: () => api.post(`/hr/payroll/period/approve?month=${month}`), onSuccess: () => invalidate(L("تم اعتماد الرواتب", "Payroll approved")) });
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
        drawer_variance: readSignedAmount(a.drawer_variance, 2)?.toFixed(2) ?? "0", notes: a.notes || null,
      }),
    onSuccess: () => { setAdjusting(null); invalidate(L("حُفظ تعديل الراتب", "Pay change saved")); },
  });

  const status = period.data?.status;
  const adjustable = !!status && ADJUSTABLE.includes(status);
  const openAdjust = (e: Entry) => {
    setDetail(null);
    setAdjusting({ entry: e, bonus: D(e.bonus ?? 0).toFixed(2), deductions: D(e.deductions ?? 0).toFixed(2),
      drawer_variance: D(e.drawer_variance ?? 0).toFixed(2), notes: e.notes ?? "" });
  };
  const printSlip = (e: Entry) => printDocument(`/hr/payroll/report/employee/${e.employee_id}`, { month, report_type: "ticket" });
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
  const asking = status === "draft" && basis === "ask";
  const stale = status === "draft" && rows.length > 0 && !asking && whole !== (basis === "full");
  const busy = calc.isPending || answer.isPending || submit.isPending || approve.isPending || pay.isPending || reopen.isPending;
  const actionError = (calc.error ?? answer.error ?? submit.error ?? approve.error ?? reopen.error) as Error | null;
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
                 onChange={(e) => { setMonth(e.target.value); [calc, submit, approve, reopen].forEach((m) => m.reset()); }} />
          <Button variant="outline" disabled={!month || asking} onClick={() => printDocument("/hr/payroll/report/monthly", { month })}>
            <FileText size={16} /> {L("تقرير الشهر", "Month's report")}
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
          {adjustable && !asking && !stale && <WithoutShift entries={rows.filter((e) => e.not_counted)} draft={status === "draft"} />}
          <div className="mt-4 max-md:[&_button]:h-11">
            {busy ? (
              <Button disabled><Spinner /> {L("جارٍ التنفيذ…", "Working…")}</Button>
            ) : asking ? (
              <AskAttendance onAnswer={(records) => answer.mutate(records)} />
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
              canApprove ? <Button onClick={() => approve.mutate()}><CheckCircle2 size={16} /> {L("اعتماد", "Approve")}</Button>
                : <Badge tone="warning">{L("بانتظار الاعتماد من صاحب صلاحية اعتماد الرواتب", "Waiting for someone who can approve payroll")}</Badge>
            ) : canPay ? (
              <Button variant="danger" onClick={() => setPaying(true)}><Coins size={16} /> {L("صرف الرواتب", "Pay salaries")}</Button>
            ) : (
              <Badge tone="warning">{L("معتمد — بانتظار الصرف من صاحب صلاحية صرف الرواتب", "Approved. Waiting for someone who can pay salaries")}</Badge>
            )}
          </div>
          {!asking && <PayBasis whole={rows.length ? whole : basis === "full"} stale={stale} adjustable={adjustable} attendanceDays={attendanceDays} />}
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
              <Input id="adj-notes" maxLength={1000} value={adjusting.notes} onChange={(e) => setAdjusting({ ...adjusting, notes: e.target.value })} />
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
                <th className="p-3 text-right">{L("الأساسي", "Salary")}</th>
                <th className="p-3 text-right">{L("المستحق", "Earned")}</th>
                <th className="p-3 text-right">{L("مكافآت وإضافي", "Bonuses and overtime")}</th>
                <th className="p-3 text-right">{L("خصومات وتأخير", "Deductions and lateness")}</th>
                <th className="p-3 text-right">{L("سلف", "Advances")}</th>
                <th className="p-3 text-right">{L("الصافي", "Net")}</th>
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
                          {L("قسيمة", "Payslip")}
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
                <ListRow key={e.id} title={e.emp_name} openLabel={L(`${e.emp_name} · تفصيل الراتب`, `${e.emp_name} · pay details`)} onOpen={() => setDetail(e)}
                         amount={<span className="num">{moneyIn(e.net_salary, cur)}</span>} details={[e.position, payNote(e, attendanceDays, L)]} />
              ))}
            </ListRows>
          </div>
        </ResponsiveList>
      )}
    </div>
  );
}

/** A shop that never said, and has no attendance: a salary of zero or a whole one would each be a guess. */
function AskAttendance({ onAnswer }: { onAnswer: (records: boolean) => void }) {
  const { L } = useText();
  return (
    <div role="group" aria-labelledby="ask-attendance" className="flex flex-col gap-3">
      <div>
        <h2 id="ask-attendance" className="text-base font-semibold">{L("المحل بيسجّل حضور الموظفين؟", "Do you record attendance?")}</h2>
        <p className="mt-1 text-sm text-muted">{L("مفيش حضور متسجل لحد دلوقتي، والمرتبات بتتحسب على أساس إجابتك. تقدر تغيّرها بعدين من إعدادات الرواتب.", "No attendance is recorded so far, and pay is worked out from your answer. You can change it later in the payroll settings.")}</p>
      </div>
      <div className="flex flex-wrap gap-2 max-md:flex-col">
        <Button variant="outline" onClick={() => onAnswer(false)}>{L("لأ، كل موظف بياخد مرتبه كامل", "No, everyone gets the full salary")}</Button>
        <Button variant="outline" onClick={() => onAnswer(true)}>{L("أيوه، المرتب بيتحسب من الحضور", "Yes, pay is worked out from it")}</Button>
      </div>
    </div>
  );
}

const SETTINGS = "/hr?tab=settings";
const LINK = "font-semibold text-ink underline underline-offset-4 max-md:block max-md:w-fit max-md:py-3";

const NAMES_SHOWN = 5;

/** Before the month is approved: what isn't counted, and for whom, as no shift gives the hour it would start from or its price. */
function WithoutShift({ entries, draft }: { entries: Entry[]; draft: boolean }) {
  const { L } = useText();
  const [all, setAll] = useState(false);
  if (!entries.length) return null;
  const more = entries.length - NAMES_SHOWN;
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
        {(all ? names : names.slice(0, NAMES_SHOWN)).map((e) => (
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
        {more > 0 && <Link to={SETTINGS} className={LINK}>{L("وردية واحدة لكل اللي مالهمش", "One shift for everyone without")}</Link>}
      </p>
    </div>
  );
}

/** How the month is calculated, when it isn't simply from its attendance. */
function PayBasis({ whole, stale, adjustable, attendanceDays }: { whole: boolean; stale: boolean; adjustable: boolean; attendanceDays: number }) {
  const { L } = useText();
  if (stale) {
    return <p role="status" className="mt-3 text-sm">{L("طريقة الحساب اتغيّرت بعد ما الشهر ده اتحسب. أعد الحساب عشان المرتبات تمشي عليها.", "How pay is worked out changed after this month was calculated. Calculate again to apply it.")}</p>;
  }
  if (whole) {
    return (
      <p className="mt-3 text-sm text-muted">
        <strong className="font-semibold text-ink">{L("من غير حضور:", "Without attendance:")}</strong>{" "}
        {L("المحل مابيسجّلش حضور، فكل موظف بياخد مرتبه كامل، واللي بدأ في نص الشهر بياخد بأيامه.",
          "you don't record attendance, so everyone gets the full salary. Whoever joined during the month is paid by days.")}{" "}
        {adjustable && <Link to={SETTINGS} className={LINK}>{L("تغيير", "Change")}</Link>}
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
        <Link to={SETTINGS} className={LINK}>{L("المحل مابيسجّلش حضور", "We don't record it")}</Link>
      </p>
    </div>
  );
}

const ENTRY_LINES: { key: string; label: string; en: string; sign: "+" | "-" | "" }[] = [
  { key: "base_salary", label: "الراتب الأساسي", en: "Salary", sign: "" },
  { key: "base_pay", label: "المستحق عن ساعات العمل", en: "Earned for the hours worked", sign: "" },
  { key: "overtime_pay", label: "العمل الإضافي", en: "Overtime", sign: "+" },
  { key: "bonus_payment", label: "أيام إضافية", en: "Extra days", sign: "+" },
  { key: "bonus", label: "مكافآت", en: "Bonuses", sign: "+" },
  { key: "drawer_variance", label: "فرق الدرج", en: "Drawer difference", sign: "+" },
  { key: "lateness_deduction", label: "خصم التأخير والانصراف المبكر", en: "Lateness and early leave", sign: "-" },
  { key: "deductions", label: "خصومات", en: "Deductions", sign: "-" },
  { key: "advances", label: "سلف", en: "Advances", sign: "-" },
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
            <Button variant="outline" size="sm" onClick={() => onPrint(entry)}><FileText size={16} /> {L("قسيمة", "Payslip")}</Button>
          </div>
          <table className="w-full text-sm [&_td.num]:whitespace-nowrap">
            <tbody>
              {ENTRY_LINES.filter((l) => d.entry[l.key] != null && shown(l.key)).map((l) => (
                <tr key={l.key} className={`border-b border-line/60 ${l.key === "net_salary" ? "font-black" : ""}`}>
                  <td className="p-2">{paid && l.key === "base_pay" ? paidWords(paid, L) : L(l.label, l.en)}</td>
                  <td className="num p-2 text-end">{l.sign === "-" ? "−" : l.sign}{moneyIn(String(d.entry[l.key]), currency)}</td>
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
                  <th className="p-2 text-right">{L("ساعات", "Hours")}</th>
                  <th className="p-2 text-right">{L("تأخير (د)", "Late (min)")}</th>
                  <th className="p-2 text-right">{L("انصراف مبكر (د)", "Left early (min)")}</th>
                  <th className="p-2 text-right">{L("إضافي (س)", "Overtime (h)")}</th>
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
                      <td className="p-2 text-muted">{dayNote(day.note, en)}</td>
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
                                   day.note !== ATTENDANCE_STATUS[day.status]?.label && dayNote(day.note, en)]}
                         aside={dayExtras(day, L)} />
              ))}
            </ListRows>
          </ResponsiveList>}
        </div>
      ) : null}
    </Modal>
  );
}
