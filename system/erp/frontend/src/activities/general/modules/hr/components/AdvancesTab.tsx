// Advances (cash paid now, deducted from the salary), deductions and bonuses: paged by month and
// employee; cancelled while the month is open. An advance the month's pay couldn't cover is carried
// to the next month by the payroll (HR-9) and is cancelled only by reopening that month.
import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { HandCoins, Plus } from "lucide-react";
import { ListRow, ListRows, ResponsiveList } from "@/components/app/list";
import { api } from "@/lib/api";
import { date as fmtDate, readAmount } from "@/lib/format";
import { AmountInput, StillNeeded } from "@app/components/AmountInput";
import { sound } from "@/lib/sound";
import { Badge, Button, Empty, ErrorBox, Input, Modal, Select, Spinner, useToast } from "@/components/ui";
import { PaySourceSelect, sourceFields } from "@app/components/PaySourceSelect";
import { moneyIn, useCurrency } from "@app/lib/currency";
import { useFeature } from "@app/lib/nav";
import { TenantLink } from "@app/lib/tenant";
import { useWriteOnce } from "@app/lib/writeOnce";
import { pageCount } from "../../finance/lib";
import { monthName, type Paged, RECORD_TYPE } from "../lib";
import { reasonOf } from "../log";
import { useText } from "../strings";
import { Pager, Rows, useEmployeeOptions } from "./common";
import { shiftOf } from "./Shortages";

interface Advance {
  id: string; employee_id: string; emp_name: string; amount: string; date: string; note: string | null;
  record_type: string | null; status: "active" | "cancelled"; carried_from_period_id: string | null; collected_month: string | null; settled_reason: string | null; cancel_reason: string | null;
  /** The shift, when it is about a shortage in one. */
  shift_id: string | null; shift_on: string | null; shift_at: string | null; shift_branch: string | null;
  /** The month whose salary will count it, until one did. */
  due_month?: string;
}

const PAGE_SIZE = 50;
const emptyForm = { employee_id: "", amount: "", date: "", note: "", record_type: "سلفة", source: "" };

export function AdvancesTab() {
  const { L, en } = useText();
  const cash = useFeature("hr.advances"); // off: what was given is still listed and collected, and no more is given
  const qc = useQueryClient();
  const { toast } = useToast();
  const cur = useCurrency();
  const [month, setMonth] = useState("");
  const [employee, setEmployee] = useState("");
  const [page, setPage] = useState(1);
  const [form, setForm] = useState<typeof emptyForm | null>(null);
  const [cancelling, setCancelling] = useState<Advance | null>(null);
  const [reason, setReason] = useState("");
  const employees = useEmployeeOptions();
  const list = useQuery({
    queryKey: ["hr-advances", month, employee, page],
    queryFn: () => api.get<Paged<Advance>>("/hr/advances", { month: month || undefined, employee_id: employee || undefined, page, page_size: PAGE_SIZE }),
    placeholderData: keepPreviousData,
  });
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["hr-advances"] });
    qc.invalidateQueries({ queryKey: ["payroll-period"] });
    qc.invalidateQueries({ queryKey: ["safes"] });
    qc.invalidateQueries({ queryKey: ["wallets"] });
  };
  const isAdvance = form?.record_type === "سلفة";
  const amountOk = !!form && !!readAmount(form.amount, 2)?.gt(0);
  const create = useWriteOnce({
    mutationFn: (f: typeof emptyForm, once) =>
      once.post("/hr/advances", {
        employee_id: f.employee_id, amount: readAmount(f.amount, 2)?.toFixed(2), date: f.date || undefined, note: f.note || null,
        record_type: f.record_type, ...(f.record_type === "سلفة" ? sourceFields(f.source) : {}),
      }),
    onSuccess: () => {
      sound.success();
      toast("success", L("اتحفظ", "Saved"));
      setForm(null);
      refresh();
    },
    onError: () => sound.error(),
  });
  const cancel = useMutation({
    mutationFn: (a: Advance) => api.post(`/hr/advances/${a.id}/cancel`, { reason: reason || null }),
    onSuccess: () => {
      toast("success", L("اتلغى", "Cancelled"));
      setCancelling(null);
      setReason("");
      refresh();
    },
    onError: (e) => {
      setCancelling(null);
      toast("error", (e as Error).message);
    },
  });

  const rows = list.data?.items ?? [];
  const kind = (a: Advance) => RECORD_TYPE[a.record_type ?? "سلفة"] ?? { label: a.record_type ?? "", en: a.record_type ?? "", tone: "warning" as const };
  /** Its note, and why it was cancelled: the server's own words in the reader's language, and the shop's as typed. */
  const noted = (a: Advance) => {
    if (!a.shift_id && !a.carried_from_period_id) return [a.note, a.cancel_reason];
    const shift = en && a.shift_on && shiftOf({ on: a.shift_on, at: a.shift_at, branch: a.shift_branch }, L);
    return [shift ? `${a.record_type === "مكافأة" ? "Given back: shortage" : "Shortage"}, shift of ${shift}` : reasonOf(a.note, L), reasonOf(a.cancel_reason, L)];
  };
  /** Where a shift's shortage is decided, or with which month's salary what was deducted of it goes back. */
  const ofShortage = (a: Advance) => {
    const month = a.collected_month ?? a.due_month;
    if (!a.shift_id || !month || a.status === "cancelled") return null;
    const named = monthName(Number(month.slice(5)), en);
    if (a.record_type === "مكافأة") return a.collected_month ? L(`رجع مع مرتب ${named}`, `Went back with ${named}'s salary`) : L(`هيرجع مع مرتب ${named}`, `Goes back with ${named}'s salary`);
    return !a.collected_month && (
      <>
        {L("القرار فيه من صفحة", "Decided on the")}{" "}
        <TenantLink to={`/hr/payroll?month=${month}`} className="font-semibold text-ink underline underline-offset-4 max-md:inline-block max-md:min-h-11 max-md:py-3">{L("المرتبات", "payroll page")}</TenantLink>
      </>
    );
  };
  /** What became of it, or the way to cancel it. */
  const standing = (a: Advance, shortage = ofShortage(a)) => (
    a.status === "cancelled" ? <Badge tone="muted">{L("ملغي", "Cancelled")}</Badge> : shortage ? (
      <span className="text-[11px] text-muted">{shortage}</span>
    ) : a.collected_month ? (
      <span className="text-[11px] text-muted">{L("في مرتبات", "In the pay of")} <span className="num" dir="ltr">{a.collected_month}</span></span>
    ) : a.settled_reason ? (
      <span className="text-[11px] text-muted">{L("اتسوّى قبل كده:", "Already settled:")} {a.settled_reason}</span>
    ) : a.carried_from_period_id ? (
      <span className="text-[11px] text-muted">{L("بتتلغي لما تعيد فتح شهرها", "Reopen its month to cancel it")}</span>
    ) : (
      <Button variant="ghost" size="sm" className="h-7 text-xs text-destructive-ink max-md:h-11" aria-label={L(`إلغاء ${kind(a).label}: ${a.emp_name}`, `Cancel ${kind(a).en.toLowerCase()}: ${a.emp_name}`)}
        onClick={() => { setCancelling(a); setReason(""); }}>{L("إلغاء", "Cancel")}</Button>
    )
  );
  const title = cash ? L("سلفة أو خصم أو مكافأة", "Advance, deduction or bonus") : L("خصم أو مكافأة", "Deduction or bonus");
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3 rounded-xl border border-line bg-card p-3">
        <div className="flex flex-wrap items-end gap-3">
          <div>
            <label htmlFor="adv-month" className="mb-1 block text-xs font-medium text-muted">{L("الشهر", "Month")}</label>
            <Input id="adv-month" type="month" className="num w-44" value={month} onChange={(e) => { setMonth(e.target.value); setPage(1); }} />
          </div>
          <div>
            <label htmlFor="adv-emp" className="mb-1 block text-xs font-medium text-muted">{L("الموظف", "Employee")}</label>
            <Select id="adv-emp" className="w-52" value={employee} onChange={(e) => { setEmployee(e.target.value); setPage(1); }}>
              <option value="">{L("كل الموظفين", "All employees")}</option>
              {employees.data?.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
            </Select>
          </div>
        </div>
        <Button onClick={() => { create.reset(); setForm({ ...emptyForm, employee_id: employee, record_type: cash ? "سلفة" : "خصم" }); }}><Plus className="size-4" /> {title}</Button>
      </div>

      {list.isLoading ? <Rows /> : list.isError ? (
        <ErrorBox message={(list.error as Error).message} onRetry={() => list.refetch()} />
      ) : !rows.length ? (
        <Empty text={cash ? L("مفيش سلف ولا خصومات ولا مكافآت", "No advances, deductions or bonuses") : L("مفيش خصومات ولا مكافآت", "No deductions or bonuses")} icon={<HandCoins className="size-10" />} />
      ) : (
        <>
          <ResponsiveList tableFrom={720} table={
            <div className="overflow-x-auto rounded-xl border border-line bg-card">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-line text-xs text-muted">
                    <th className="p-3 text-start">{L("الموظف", "Employee")}</th>
                    <th className="p-3 text-start">{L("النوع", "Kind")}</th>
                    <th className="num p-3 text-end">{L("المبلغ", "Amount")}</th>
                    <th className="p-3 text-start">{L("التاريخ", "Date")}</th>
                    <th className="p-3 text-start">{L("ملاحظة", "Note")}</th>
                    <th className="p-3 text-start">{L("الحالة", "Status")}</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((a) => {
                    const t = kind(a);
                    return (
                      <tr key={a.id} className={`border-b border-line/60 last:border-0 ${a.status === "cancelled" ? "opacity-60" : ""}`}>
                        <td className="p-3 font-bold">{a.emp_name}</td>
                        <td className="p-3">
                          <Badge tone={t.tone}>{L(t.label, t.en)}</Badge> {a.carried_from_period_id && <Badge tone="brand">{L("مرحّلة", "Carried over")}</Badge>}
                        </td>
                        <td className="num p-3 text-end font-bold">{moneyIn(a.amount, cur)}</td>
                        <td className="p-3 text-xs text-muted">{fmtDate(a.date)}</td>
                        <td className="p-3 text-xs text-muted">{noted(a).filter(Boolean).join(" · ") || "—"}</td>
                        <td className="p-3">
                          {standing(a)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          }>
            <ListRows label={L("السلف والخصومات والمكافآت", "Advances, deductions and bonuses")}>
              {rows.map((a) => [a, ofShortage(a)] as const).map(([a, shortage]) => (
                <ListRow key={a.id} wholeName title={a.emp_name} amount={moneyIn(a.amount, cur)} aside={!shortage && standing(a)}
                  details={[<span key="all" className="block whitespace-normal">
                    {[L(kind(a).label, kind(a).en), a.carried_from_period_id && L("مرحّلة", "Carried over"), fmtDate(a.date), ...noted(a)].filter(Boolean).join(" · ")}
                    {shortage && <span className="block">{shortage}</span>}
                  </span>]} />
              ))}
            </ListRows>
          </ResponsiveList>
          <Pager page={page} pages={pageCount(list.data?.total ?? 0, PAGE_SIZE)} total={list.data?.total ?? 0} unit={L("سجل", "records")} busy={list.isFetching} onPage={setPage} />
        </>
      )}

      <Modal open={!!cancelling} onClose={() => setCancelling(null)} title={L(`إلغاء ${RECORD_TYPE[cancelling?.record_type ?? "سلفة"]?.label ?? ""}: ${cancelling?.emp_name ?? ""}`, `Cancel ${cancelling?.emp_name ?? ""}'s ${RECORD_TYPE[cancelling?.record_type ?? "سلفة"]?.en.toLowerCase() ?? "record"}`)}>
        <form className="flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); if (cancelling && !cancel.isPending) cancel.mutate(cancelling); }}>
          <p className="text-xs text-muted leading-relaxed">
            {cancelling?.record_type === "سلفة" || !cancelling?.record_type
              ? L("مبلغ السلفة بيرجع للخزنة أو المحفظة اللي اتصرف منها، وقيدها بيتعكس.", "The amount goes back to the safe or wallet it was paid from, and its entry is reversed.")
              : L("مش هيتحسب في مرتب الشهر.", "It won't count in the month's pay.")} {L("واللي اتحسب في شهر معتمد مابيتلغيش.", "One counted in an approved month can't be cancelled.")}
          </p>
          <div>
            <label htmlFor="adv-reason" className="mb-1 block text-xs font-semibold text-muted">{L("السبب", "Reason")}</label>
            <Input id="adv-reason" maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
          </div>
          <Button type="submit" variant="danger" className="h-10 font-bold" disabled={cancel.isPending}>{cancel.isPending ? <Spinner /> : L("أكّد الإلغاء", "Confirm")}</Button>
        </form>
      </Modal>

      <Modal open={!!form} onClose={() => setForm(null)} title={title}>
        {form && (
          <form className="flex flex-col gap-3"
                onSubmit={(e) => { e.preventDefault(); if (!create.isPending && form.employee_id && amountOk && (!isAdvance || form.source)) create.mutate(form); }}>
            <div>
              <label htmlFor="advf-emp" className="mb-1 block text-xs font-semibold text-muted">{L("الموظف *", "Employee *")}</label>
              <Select id="advf-emp" autoFocus value={form.employee_id} onChange={(e) => setForm({ ...form, employee_id: e.target.value })}>
                <option value="">{L("— اختار الموظف —", "— Choose —")}</option>
                {employees.data?.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
              </Select>
            </div>
            <div>
              <label htmlFor="advf-type" className="mb-1 block text-xs font-semibold text-muted">{L("النوع", "Kind")}</label>
              <Select id="advf-type" value={form.record_type} onChange={(e) => setForm({ ...form, record_type: e.target.value })}>
                {cash && <option value="سلفة">{L("سلفة (بتتصرف دلوقتي وبتتخصم من المرتب)", "Advance (paid now, taken out of the salary)")}</option>}
                <option value="خصم">{L("خصم من المرتب", "Deduction from the salary")}</option>
                <option value="مكافأة">{L("مكافأة بتتضاف للمرتب", "Bonus added to the salary")}</option>
              </Select>
            </div>
            {isAdvance && (
              <div>
                <label htmlFor="advf-source" className="mb-1 block text-xs font-semibold text-muted">{L("بتتصرف من *", "Paid from *")}</label>
                <PaySourceSelect id="advf-source" value={form.source} onChange={(v) => setForm({ ...form, source: v })} />
              </div>
            )}
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="advf-amount" className="mb-1 block text-xs font-semibold text-muted">{L("المبلغ", "Amount")} ({cur}) *</label>
                <AmountInput id="advf-amount" className="font-bold" positive value={form.amount} onChange={(amount) => setForm({ ...form, amount })} />
              </div>
              <div>
                <label htmlFor="advf-date" className="mb-1 block text-xs font-semibold text-muted">{L("التاريخ (بيحدد الشهر)", "Date (sets the month)")}</label>
                <Input id="advf-date" type="date" className="num" value={form.date} onChange={(e) => setForm({ ...form, date: e.target.value })} />
              </div>
            </div>
            <div>
              <label htmlFor="advf-note" className="mb-1 block text-xs font-semibold text-muted">{L("ملاحظة", "Note")}</label>
              <Input id="advf-note" maxLength={1000} value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} />
            </div>
            {isAdvance && <p className="text-[11px] text-muted">{L("اللي صافي مرتب الشهر مايغطيهوش من السلفة بيترحّل للشهر اللي بعده لما المرتبات تتعتمد.", "What the month's net pay doesn't cover of the advance moves to the next month when payroll is approved.")}</p>}
            {create.isError && <ErrorBox message={(create.error as Error).message} />}
            <StillNeeded items={[!form.employee_id && L("الموظف", "the employee"), !amountOk && L("المبلغ", "the amount"), isAdvance && !form.source && L("بتتصرف من", "where it is paid from")]} />
            <Button type="submit" className="w-full h-10 font-bold" disabled={create.isPending || !form.employee_id || !amountOk || (isAdvance && !form.source)}>
              {create.isPending ? <Spinner /> : L("حفظ", "Save")}
            </Button>
          </form>
        )}
      </Modal>
    </div>
  );
}
