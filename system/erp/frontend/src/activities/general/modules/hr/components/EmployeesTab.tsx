// Employees: create, edit (hire date, shift, salary…), stop and bring back; an employee's detailed
// report or payslip for a month (opened with a print token).
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileText, Pencil, Power, UserPlus, Users } from "lucide-react";
import { api } from "@/lib/api";
import { date as fmtDate, dayMonth, readAmount } from "@/lib/format";
import { DateField } from "@/components/app/date-field";
import { AmountInput, StillNeeded } from "@app/components/AmountInput";
import { amountProblem } from "@app/lib/amount";
import { sound } from "@/lib/sound";
import { ListRow, ListRows, ResponsiveList } from "@/components/app/list";
import { Badge, Button, Empty, ErrorBox, Input, Modal, Select, Spinner, useToast } from "@/components/ui";
import { printDocument, receiptParams } from "@app/lib/documents";
import { moneyIn, useCurrency } from "@app/lib/currency";
import { useFeature } from "@app/lib/nav";
import { pageCount } from "../../finance/lib";
import { currentMonth, type HrSettings, lastDayOf, today, monthName } from "../lib";
import { useText } from "../strings";
import { RecordedDays } from "./RecordedDays";
import { EMPLOYEES_PAGE, type Employee, Pager, Rows, useEmployees, useShifts, uncut } from "./common";

interface Form {
  id?: string;
  name: string;
  emp_code: string;
  position: string;
  monthly_salary: string;
  hire_date: string;
  /** Of a stopped employee only: null for whoever still works here. */
  left_on: string | null;
  shift_id: string;
  shift_schedule: string;
  user_id: string;
  ignore_lateness: boolean;
  max_lateness: string;
  branch_id: string;
  /** The day they moved to it. */
  branch_from: string;
}

/** Minutes late, as the server takes them. */
const LATENESS = { places: 0, min: 0, max: 1440 };
const empty: Form = { name: "", emp_code: "", position: "", monthly_salary: "", hire_date: "", left_on: null, shift_id: "", shift_schedule: "", user_id: "",
  ignore_lateness: false, max_lateness: "", branch_id: "", branch_from: "" };

const formOf = (e: Employee): Form => ({
  id: e.id, name: e.name, emp_code: e.emp_code ?? "", position: e.position ?? "", monthly_salary: String(e.monthly_salary ?? ""),
  hire_date: e.hire_date ?? "", left_on: e.is_active ? null : e.left_on ?? "", shift_id: e.shift_id ?? "", shift_schedule: e.shift_schedule ?? "", user_id: e.user_id ?? "",
  ignore_lateness: !!e.ignore_lateness, max_lateness: String(e.max_lateness_before_overtime_cancellation ?? ""),
  branch_id: e.branch_id ?? "", branch_from: e.branch_from ?? "",
});

const LABEL = "mb-1 block text-xs font-semibold text-muted";

interface Accounts {
  items: { id: string; name: string; username: string; active: boolean; employee_id: string | null }[];
  /** An account linked now: the shortages of its shifts from this day on. */
  counts_from: string;
  /** None in a shop of one, which isn't asked. */
  branches?: { id: string; name: string }[];
}

/** The branch whose manager records their attendance. A move has a day, and the days before it stay where they were. */
function Branch({ form, was, branches, onChange }: { form: Form; was?: Employee; branches: { id: string; name: string }[]; onChange: (to: Pick<Form, "branch_id" | "branch_from">) => void }) {
  const { L } = useText();
  const moved = form.branch_id !== (was?.branch_id ?? "");
  const before = moved ? was?.branch_name : was?.branch_before, asksDay = moved ? !!(was?.branch_id || was?.branch_from) : !!was?.branch_from;
  const choose = (branch_id: string) => onChange({ branch_id, branch_from: branch_id === (was?.branch_id ?? "") ? was?.branch_from ?? "" : was?.branch_id || was?.branch_from ? today() : "" });
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <div>
        <label htmlFor="emp-branch" className={LABEL}>{L("الفرع", "Branch")}</label>
        <Select id="emp-branch" aria-describedby="emp-branch-says" value={form.branch_id} onChange={(e) => choose(e.target.value)}>
          <option value="">{L("من غير فرع", "No branch")}</option>
          {was?.branch_id && !branches.some((b) => b.id === was.branch_id) && <option value={was.branch_id}>{was.branch_name}</option>}
          {branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
        </Select>
        {!form.branch_id && <p id="emp-branch-says" className="mt-1 text-[13px] leading-relaxed text-muted">{L("لحد ما تختاره، حضوره مايشوفوش غير اللي معاه «كل الفروع».", "Until you choose, only people with “All branches” see their attendance.")}</p>}
      </div>
      {asksDay && (
        <div>
          <label htmlFor="emp-branch-from" className={LABEL}>{L("من يوم", "From")}</label>
          <DateField id="emp-branch-from" className="h-10 max-md:h-11" value={form.branch_from} onChange={(branch_from) => onChange({ branch_id: form.branch_id, branch_from })} />
          <p className="mt-1 text-[13px] leading-relaxed text-muted">{before
            ? L(`أيامه قبل ${dayMonth(form.branch_from)} بتفضل عند ${before}.`, `Their days before ${dayMonth(form.branch_from)} stay with \u2068${before}\u2069.`)
            : L(`أيامه قبل ${dayMonth(form.branch_from)} بتفضل من غير فرع.`, `Their days before ${dayMonth(form.branch_from)} stay in no branch.`)}</p>
        </div>
      )}
    </div>
  );
}

/** Their sign-in account. One of the same name is only suggested. */
function Account({ form, was, accounts, error, onChange }: { form: Form; was?: Employee; accounts?: Accounts; error: Error | null; onChange: (id: string) => void }) {
  const { en, L } = useText();
  const taken = (a: Accounts["items"][number]) => !!a.employee_id && a.employee_id !== form.id;
  const same = form.user_id || !form.name.trim() ? undefined : accounts?.items.find((a) => a.active && !taken(a) && a.name.trim() === form.name.trim());
  const from = (form.user_id && form.user_id === was?.user_id ? was.drawer_from : null) ?? accounts?.counts_from;
  const month = from && monthName(Number(from.slice(5, 7)), en);
  return (
    <div>
      <label htmlFor="emp-account" className={LABEL}>{L("حساب دخوله على البرنامج", "Their sign-in account")}</label>
      <Select id="emp-account" aria-describedby="emp-account-says" value={form.user_id} disabled={!accounts} onChange={(e) => onChange(e.target.value)}>
        <option value="">{L("من غير حساب", "No account")}</option>
        {accounts?.items.filter((a) => a.active || a.id === form.user_id).map((a) => (
          <option key={a.id} value={a.id} disabled={taken(a)}>{`${a.name} (${a.username})`}{taken(a) ? L(" · متسجّل لموظف تاني", " · linked to another employee") : ""}</option>
        ))}
      </Select>
      {error && <p role="alert" className="mt-1 text-xs text-destructive-ink">{error.message}</p>}
      {same && (
        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-dashed border-line px-3 py-2">
          <p className="text-xs">{L(`فيه حساب بنفس الاسم: ${same.name} (${same.username}). ده حسابه؟`, `An account has the same name: \u2068${same.name}\u2069 (${same.username}). Is it theirs?`)}</p>
          <Button type="button" variant="outline" size="sm" className="max-md:h-11" onClick={() => onChange(same.id)}>{L("أيوه، ده حسابه", "Yes, it's theirs")}</Button>
        </div>
      )}
      {month && (
        <p id="emp-account-says" className="mt-1 text-[11px] text-muted">
          {L(`لو درج ورديته طلع ناقص، من شهر ${month}، هتشوفه وإنت بتعمل المرتبات وتقرر. مفيش حاجة بتتخصم لوحدها.`,
            `If their shift's drawer comes up short, from ${month} on, you see it when you prepare the payroll and decide. Nothing is deducted by itself.`)}
        </p>
      )}
    </div>
  );
}

export function EmployeesTab() {
  const { L } = useText();
  const qc = useQueryClient();
  const { toast } = useToast();
  const cur = useCurrency();
  const [form, setForm] = useState<Form | null>(null);
  const [at, setAt] = useState(""); // opened to set this field
  const [stopping, setStopping] = useState<{ emp: Employee; lastDay: string } | null>(null);
  const [report, setReport] = useState<{ emp: Employee; month: string } | null>(null);
  const [page, setPage] = useState(1);
  const [params, setParams] = useSearchParams();
  const [all, setAll] = useState(params.get("at") === "last-day"); // only someone stopped has one
  const [q, setQ] = useState(params.get("q") ?? "");
  const [noBranch, setNoBranch] = useState(false);
  const list = useEmployees(all, page, q, noBranch);
  const shifts = useShifts();
  const attendance = useFeature("hr.attendance");
  const accounts = useQuery({ queryKey: ["hr-employees", "accounts"], queryFn: () => api.get<Accounts>("/hr/employees/accounts"), enabled: !!form });
  const settings = useQuery({ queryKey: ["hr-settings"], queryFn: () => api.get<HrSettings>("/hr/settings") });
  const noShift = !settings.data ? "—" : settings.data.default_shift_start_hour == null ? L("مش محددة", "Not set") : L("الافتراضية", "Default");
  // Whether stopping someone pays them by days is the month's to say (attendance pays by what is recorded).
  const month = useQuery({ queryKey: ["payroll-period", currentMonth()], queryFn: () => api.get<{ basis: string }>("/hr/payroll/period", { month: currentMonth() }), enabled: !!stopping });
  const refresh = () => ["hr-employees", "payroll-period"].forEach((key) => void qc.invalidateQueries({ queryKey: [key] }));
  // A link to one employee (from the payroll run, about their shift or last day) opens their form at it, once.
  const linked = list.data?.items.find((e) => e.id === params.get("employee"));
  useEffect(() => {
    if (!linked) return;
    setForm(formOf(linked));
    setAt(params.get("at") === "last-day" && !linked.is_active ? "emp-left" : params.get("at") === "account" ? "emp-account" : "emp-shift");
    setParams((p) => { ["employee", "q", "at"].forEach((k) => p.delete(k)); return p; }, { replace: true });
  }, [linked, params, setParams]);
  useEffect(() => {
    if (!at) return;
    const field = document.getElementById(at);
    field?.focus({ preventScroll: true });
    field?.scrollIntoView?.({ block: "center" });
  }, [at]);
  const [told, setTold] = useState(false); // what is wrong with a last day is said once its box is left, or on saving
  const refuseDay = (box: string) => { setTold(true); document.getElementById(box)?.focus(); };
  const closeForm = () => { setForm(null); setAt(""); setTold(false); };

  const salaryOk = (f: Form) => !f.monthly_salary.trim() || !!readAmount(f.monthly_salary, 2);
  const latenessOk = (f: Form) => !amountProblem(f.max_lateness, LATENESS);
  const save = useMutation({
    mutationFn: (f: Form) => {
      const body = {
        name: f.name.trim(), position: f.position.trim() || null,
        monthly_salary: readAmount(f.monthly_salary, 2)?.toFixed(2) ?? "0",
        hire_date: f.hire_date || null, ...(f.left_on ? { left_on: f.left_on } : {}), user_id: f.user_id || null,
        ...((f.branch_id !== (editing?.branch_id ?? "") || f.branch_from !== (editing?.branch_from ?? "")) && { branch_id: f.branch_id || null, ...(f.id && f.branch_from && { branch_from: f.branch_from }) }),
        ...(attendance && { // else what was kept stays, for when it is on again
          shift_id: f.shift_id || null, shift_schedule: f.shift_id ? null : f.shift_schedule.trim() || null, ignore_lateness: f.ignore_lateness,
          max_lateness_before_overtime_cancellation: readAmount(f.max_lateness, 0)?.toNumber() ?? null,
        }),
      };
      return f.id ? api.put(`/hr/employees/${f.id}`, body) : api.post("/hr/employees", { ...body, emp_code: f.emp_code.trim() || null });
    },
    onSuccess: (_r, f) => {
      sound.success();
      toast("success", f.id ? L("حُفظ الموظف", "Employee saved") : L("أُضيف الموظف", "Employee added"));
      closeForm();
      refresh();
    },
    onError: () => sound.error(),
  });
  // Stopped with their last day, or brought back without one.
  const setActive = useMutation({
    mutationFn: ({ e, lastDay }: { e: Employee; lastDay?: string }) =>
      lastDay ? api.del(`/hr/employees/${e.id}?last_day=${lastDay}`) : api.put(`/hr/employees/${e.id}`, { is_active: true }),
    onSuccess: (_r, { lastDay }) => {
      toast("success", lastDay ? L("أُوقف الموظف", "Employee stopped") : L("أُعيد تفعيل الموظف", "Employee is back"));
      setStopping(null);
      refresh();
    },
    onError: (err, { lastDay }) => { if (!lastDay) toast("error", (err as Error).message); }, // the dialog shows its own
  });

  const activeShifts = (shifts.data ?? []).filter((s) => s.is_active || s.id === form?.shift_id);
  const rows = list.data?.items ?? [], placeless = (attendance && list.data?.without_branch) || 0;
  useEffect(() => { if (noBranch && list.isSuccess && !list.isPlaceholderData && !placeless) setNoBranch(false); }, [noBranch, list.isSuccess, list.isPlaceholderData, placeless]); // the last of them has one now
  const total = list.data?.total ?? 0;
  const stop = (e: Employee) => {
    setActive.reset();
    setTold(false);
    if (e.is_active) setStopping({ emp: e, lastDay: today() });
    else setActive.mutate({ e });
  };
  const editing = form?.id ? rows.find((e) => e.id === form.id) : undefined;
  const changed = !!editing && JSON.stringify(form) !== JSON.stringify(formOf(editing));
  // Bringing someone back takes their last day away: a change of that day alone doesn't hold it back.
  const onlyTheDay = !!editing && !!form && JSON.stringify({ ...form, left_on: "" }) === JSON.stringify({ ...formOf(editing), left_on: "" });
  const wrongDay = (day: string, hired: string | null): string | null => (
    hired && day && day < hired ? L("آخر يوم شغل قبل تاريخ التعيين.", "The last day is before the start date.")
      : day > lastDayOf(currentMonth()) ? L("آخر يوم شغل مايزيدش عن آخر الشهر ده.", "The last day can't be after the end of this month.") : null
  );
  /** One that was written can't be left empty; someone who never had one is saved as they were. */
  const dayWrong = ({ left_on, hire_date }: Form): string | null => (
    left_on === null ? null : !left_on && editing?.left_on ? L("اكتب آخر يوم شغل. لو رجع الشغل، دوس «تفعيل» فوق.", "Write the last day worked. If they are back at work, press “Bring back” above.")
      : wrongDay(left_on, hire_date)
  );

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <Input className="w-56" type="search" maxLength={100} aria-label={L("بحث بالاسم أو الكود", "Search by name or code")} placeholder={L("بحث بالاسم أو الكود", "Search by name or code")}
                 value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
          <label className="flex items-center gap-2 text-xs text-muted">
            <input type="checkbox" checked={all} onChange={(e) => { setAll(e.target.checked); setPage(1); }} /> {L("إظهار الموظفين الموقوفين", "Show stopped employees")}
          </label>
        </div>
        {(list.isLoading || list.isError || rows.length > 0) && <Button onClick={() => setForm({ ...empty })}><UserPlus className="size-4" /> {L("موظف جديد", "New employee")}</Button>}
      </div>
      {placeless > 0 && (
        <p className="rounded-xl bg-secondary px-4 py-3 text-sm leading-relaxed">
          {L(placeless === 1 ? "موظف واحد من غير فرع، فمديرين الفروع مش شايفين حضوره." : `${placeless === 2 ? "موظفين اتنين" : `${placeless} ${placeless <= 10 ? "موظفين" : "موظف"}`} من غير فرع، فمديرين الفروع مش شايفين حضورهم.`,
            `${placeless} ${placeless === 1 ? "employee has" : "employees have"} no branch, so branch managers don't see their attendance.`)}{" "}
          <button type="button" className="font-semibold underline underline-offset-4 max-md:min-h-11" onClick={() => { setNoBranch(!noBranch); setQ(""); setPage(1); }}>
            {noBranch ? L("كل الموظفين", "All employees") : placeless === 1 ? L("شوفه", "See them") : L("شوفهم", "See them")}
          </button>
        </p>
      )}
      {list.isLoading ? <Rows /> : list.isError ? (
        <ErrorBox message={(list.error as Error).message} onRetry={() => list.refetch()} />
      ) : !rows.length ? (
        <Empty text={q.trim() ? L("لا يوجد موظف بهذا الاسم أو الكود", "No employee has this name or code") : L("لسه مفيش موظفين", "No employees yet")}
               hint={L("أضف الموظفين برواتبهم عشان تحسب رواتب الشهر", "Add your employees with their salaries to calculate the month's payroll")} icon={<Users className="size-10" />}
               action={<Button onClick={() => setForm({ ...empty })}><UserPlus className="size-4" /> {L("موظف جديد", "New employee")}</Button>} />
      ) : (
        <>
          <ResponsiveList tableFrom={820} table={
          <div className="overflow-x-auto rounded-xl border border-line bg-card">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line text-xs text-muted">
                <th className="p-3 text-start">{L("الكود", "Code")}</th>
                <th className="p-3 text-start">{L("الاسم", "Name")}</th>
                <th className="p-3 text-start">{L("الوظيفة", "Job")}</th>
                {attendance && <th className="p-3 text-start">{L("الوردية", "Shift")}</th>}
                <th className="p-3 text-start">{L("تاريخ التعيين", "Start date")}</th>
                <th className="num p-3 text-end">{L("الراتب الشهري", "Monthly salary")}</th>
                <th className="p-3 text-start">{L("الحالة", "Status")}</th>
                <th className="p-3"><span className="sr-only">{L("إجراءات", "Actions")}</span></th>
              </tr>
            </thead>
            <tbody>
              {rows.map((e) => (
                <tr key={e.id} className="border-b border-line/60 last:border-0 hover:bg-elevated/40">
                  <td className="num p-3 text-muted" dir="ltr">{e.emp_code ?? "—"}</td>
                  <td className="p-3 font-bold">{e.name}</td>
                  <td className="p-3">{e.position || "—"}</td>
                  {attendance && <td className="p-3 text-xs">{e.shift_name ?? (e.shift_schedule ? <span className="num" dir="ltr">{e.shift_schedule}</span> : noShift)}</td>}
                  <td className="p-3 text-xs text-muted">{e.hire_date ? fmtDate(e.hire_date) : "—"}</td>
                  <td className="num p-3 text-end font-bold">{moneyIn(e.monthly_salary, cur)}</td>
                  <td className="p-3"><Badge tone={e.is_active ? "success" : "muted"}>{e.is_active ? L("نشط", "Active") : L("موقوف", "Stopped")}</Badge>
                    {e.left_on && <span className="mt-1 block whitespace-nowrap text-xs text-muted">{L("آخر يوم", "Last day")} {fmtDate(e.left_on)}</span>}</td>
                  <td className="p-3">
                    <div className="flex justify-end gap-1">
                      <Button variant="ghost" size="icon" className="size-8 px-0!" aria-label={L(`تقرير ${e.name}`, `Report of ${e.name}`)}
                              onClick={() => setReport({ emp: e, month: currentMonth() })}>
                        <FileText className="size-4" />
                      </Button>
                      <Button variant="ghost" size="icon" className="size-8 px-0!" aria-label={L(`تعديل ${e.name}`, `Edit ${e.name}`)} onClick={() => setForm(formOf(e))}>
                        <Pencil className="size-4" />
                      </Button>
                      <Button variant="ghost" size="icon" className="size-8 px-0!" aria-label={e.is_active ? L(`إيقاف ${e.name}`, `Stop ${e.name}`) : L(`تفعيل ${e.name}`, `Bring back ${e.name}`)}
                              disabled={setActive.isPending}
                              onClick={() => stop(e)}>
                        <Power className="size-4" />
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
          }>
            <ListRows label={L("الموظفون", "Employees")}>
              {rows.map((e) => (
                <ListRow key={e.id} wholeName title={e.name} openLabel={L(`بيانات ${e.name}`, `Details of ${e.name}`)} onOpen={() => setForm(formOf(e))}
                         amount={<span className="num">{moneyIn(e.monthly_salary, cur)}</span>}
                         details={uncut(e.position, (attendance && e.shift_name) || (attendance && e.shift_schedule ? <span className="num" dir="ltr">{e.shift_schedule}</span> : e.emp_code && <span className="num" dir="ltr">{e.emp_code}</span>))}
                         aside={!e.is_active && (e.left_on ? `${L("آخر يوم", "Last day")} ${fmtDate(e.left_on)}` : L("موقوف", "Stopped"))} />
              ))}
            </ListRows>
          </ResponsiveList>
          <Pager page={page} pages={pageCount(total, EMPLOYEES_PAGE)} total={total} unit={L("موظف", total === 1 ? "employee" : "employees")} busy={list.isFetching} onPage={setPage} />
        </>
      )}

      <Modal open={!!form} onClose={closeForm} title={form?.id ? L(`تعديل ${form.name}`, `Edit ${form.name}`) : L("موظف جديد", "New employee")} wide>
        {form && (
          <form noValidate className="flex flex-col gap-4" onSubmit={(e) => {
            e.preventDefault();
            if (dayWrong(form)) return refuseDay("emp-left");
            if (!save.isPending && form.name.trim() && salaryOk(form)) save.mutate(form);
          }}>
            {editing && (
              <div className="flex flex-wrap gap-2 max-md:[&_button]:h-11">
                <Button type="button" variant="outline" size="sm" disabled={changed} onClick={() => { closeForm(); setReport({ emp: editing, month: currentMonth() }); }}>
                  <FileText className="size-4" /> {L("إيصال المرتب والتقرير", "Payslip and report")}
                </Button>
                <Button type="button" variant="outline" size="sm" disabled={(changed && !onlyTheDay) || setActive.isPending} onClick={() => { closeForm(); stop(editing); }}>
                  <Power className="size-4" /> {editing.is_active ? L("إيقاف", "Stop") : L("تفعيل", "Bring back")}
                </Button>
              </div>
            )}
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="sm:col-span-2">
                <label htmlFor="emp-name" className={LABEL}>{L("الاسم *", "Name *")}</label>
                <Input id="emp-name" autoFocus={!at} maxLength={128} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
              </div>
              <div>
                <label htmlFor="emp-code" className={LABEL}>{attendance ? L("الكود (جهاز البصمة)", "Code (fingerprint device)") : L("الكود", "Code")}</label>
                <Input id="emp-code" dir="ltr" maxLength={32} disabled={!!form.id} value={form.emp_code}
                       onChange={(e) => setForm({ ...form, emp_code: e.target.value })} />
              </div>
            </div>
            <div className="grid gap-3 sm:grid-cols-3">
              <div>
                <label htmlFor="emp-pos" className={LABEL}>{L("الوظيفة", "Job")}</label>
                <Input id="emp-pos" maxLength={64} value={form.position} onChange={(e) => setForm({ ...form, position: e.target.value })} />
              </div>
              <div>
                <label htmlFor="emp-salary" className={LABEL}>{L("الراتب الشهري", "Monthly salary")} ({cur})</label>
                <AmountInput id="emp-salary" value={form.monthly_salary} onChange={(monthly_salary) => setForm({ ...form, monthly_salary })} />
              </div>
              <div>
                <label htmlFor="emp-hire" className={LABEL}>{L("تاريخ التعيين", "Start date")}</label>
                <Input id="emp-hire" type="date" className="num" value={form.hire_date} onChange={(e) => setForm({ ...form, hire_date: e.target.value })} />
              </div>
              {form.left_on !== null && (
                <LastDay id="emp-left" value={form.left_on} hired={form.hire_date} wrong={told ? dayWrong(form) : null} onBlur={() => setTold(true)}
                         onChange={(left_on) => setForm({ ...form, left_on })} />
              )}
            </div>
            {attendance && <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="emp-shift" className={LABEL}>{L("الوردية", "Shift")}</label>
                <Select id="emp-shift" value={form.shift_id} onChange={(e) => setForm({ ...form, shift_id: e.target.value })}>
                  <option value="">{L("— بلا وردية من القائمة —", "No shift from the list")}</option>
                  {activeShifts.map((s) => <option key={s.id} value={s.id}>{`${s.name} (${s.start_time}–${s.end_time})`}</option>)}
                </Select>
              </div>
              {!form.shift_id && (
                <div>
                  <label htmlFor="emp-schedule" className={LABEL}>{L("أو مواعيد مكتوبة", "Or written hours")}</label>
                  <Input id="emp-schedule" dir="ltr" className="num" maxLength={64} placeholder="09:00-17:00" value={form.shift_schedule}
                         onChange={(e) => setForm({ ...form, shift_schedule: e.target.value })} />
                  <p className="mt-1 text-[11px] text-muted">{L("فارغ: الوردية الافتراضية إن حفظتها في إعدادات الرواتب، وإلا فكل يوم حضور يوم كامل من غير إضافي.", "Empty: the default shift, if you saved one in the payroll settings. Without one, each day attended is a full day with no overtime.")}</p>
                </div>
              )}
            </div>}
            {attendance && <div className="grid gap-3 sm:grid-cols-2">
              <label className="flex items-center gap-2 text-xs font-medium">
                <input type="checkbox" checked={form.ignore_lateness} onChange={(e) => setForm({ ...form, ignore_lateness: e.target.checked })} />
                {L("لا يُخصم منه تأخير", "Don't deduct lateness")}
              </label>
              <div>
                <label htmlFor="emp-maxlate" className={LABEL}>{L("تأخير يلغي الإضافي (دقائق)", "Lateness that cancels overtime (minutes)")}</label>
                <AmountInput id="emp-maxlate" {...LATENESS} value={form.max_lateness} onChange={(max_lateness) => setForm({ ...form, max_lateness })} />
                <p className="mt-1 text-[11px] text-muted">{L("فارغ: التأخير لا يلغي الإضافي.", "Empty: lateness doesn't cancel overtime.")}</p>
              </div>
            </div>}
            {attendance && !!accounts.data?.branches?.length && <Branch form={form} was={editing} branches={accounts.data.branches} onChange={(to) => setForm({ ...form, ...to })} />}
            <Account form={form} was={editing} accounts={accounts.data} error={accounts.error as Error | null} onChange={(user_id) => setForm({ ...form, user_id })} />
            <p className="text-[11px] text-muted">{L(`${attendance ? "المرتب والوردية الجداد بيتطبقوا" : "المرتب الجديد بيتطبق"} من الحساب الجاي، والشهر المعتمد بيفضل زي ما اعتمدته. وكل تعديل بيتسجّل في سجل التدقيق.`, `A new salary${attendance ? " or shift" : ""} applies from the next calculation. An approved month stays as it was approved. Every change is kept in the audit log.`)}</p>
            {save.isError && <ErrorBox message={(save.error as Error).message} />}
            <StillNeeded items={[!form.name.trim() && L("الاسم", "the name"), !salaryOk(form) && L("الراتب", "the salary"), !latenessOk(form) && L("تأخير يلغي الإضافي (دقائق)", "Lateness that cancels overtime (minutes)")]} />
            <Button type="submit" className="w-full h-10 font-bold" disabled={save.isPending || !form.name.trim() || !salaryOk(form) || !latenessOk(form)}>
              {save.isPending ? <Spinner /> : L("حفظ", "Save")}
            </Button>
          </form>
        )}
      </Modal>

      <Modal open={!!report} onClose={() => setReport(null)} title={L(`تقرير ${report?.emp.name ?? ""}`, `Report of ${report?.emp.name ?? ""}`)}>
        {report && (
          <div className="flex flex-col gap-4">
            <div>
              <label htmlFor="rep-month" className={LABEL}>{L("الشهر", "Month")}</label>
              <Input id="rep-month" type="month" className="num w-44" value={report.month} onChange={(e) => setReport({ ...report, month: e.target.value })} />
            </div>
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" disabled={!report.month}
                      onClick={() => printDocument(`/hr/payroll/report/employee/${report.emp.id}`, { month: report.month, report_type: "detailed", ...receiptParams() })}>
                <FileText className="size-4" /> {L("تقرير المرتب بالتفصيل", "Detailed salary report")}
              </Button>
              <Button variant="outline" disabled={!report.month}
                      onClick={() => printDocument(`/hr/payroll/report/employee/${report.emp.id}`, { month: report.month, report_type: "ticket", ...receiptParams() })}>
                <FileText className="size-4" /> {L("إيصال المرتب", "Payslip")}
              </Button>
            </div>
            <p className="text-[11px] text-muted">{L("الشهر المعتمد بيظهر زي ما اعتمدته، واللي لسه ما اتحسبش بيظهر تقديره من البيانات الحالية.", "An approved month shows as it was approved. A month not calculated yet shows an estimate from today's records.")}</p>
            {!attendance && <RecordedDays employee={report.emp.id} month={report.month} />}
          </div>
        )}
      </Modal>

      <Modal open={!!stopping} onClose={() => setStopping(null)} title={L(`إيقاف ${stopping?.emp.name ?? ""}`, `Stop ${stopping?.emp.name ?? ""}`)}>
        {stopping && (
          <form noValidate className="flex flex-col gap-4 max-md:[&_button]:h-11 max-md:[&_input]:h-11" onSubmit={(e) => {
            e.preventDefault();
            if (wrongDay(stopping.lastDay, stopping.emp.hire_date)) return refuseDay("stop-day");
            if (stopping.lastDay && !setActive.isPending) setActive.mutate({ e: stopping.emp, lastDay: stopping.lastDay });
          }}>
            <div>
              <LastDay id="stop-day" value={stopping.lastDay} hired={stopping.emp.hire_date} wrong={told ? wrongDay(stopping.lastDay, stopping.emp.hire_date) : null} onBlur={() => setTold(true)}
                       about="stop-pay" onChange={(lastDay) => setStopping({ ...stopping, lastDay })} />
              <p id="stop-pay" className="mt-1.5 min-h-10 text-[13px] leading-relaxed text-muted">
                {month.data?.basis === "full" ? L("آخر مرتب بيتحسب بالأيام لحد اليوم ده.", "Their last salary is paid by days, up to this day.")
                  : month.data?.basis === "attendance" && L("المرتبات عندك بتتحسب من الحضور، واللي اتوقف مابيدخلش في حساب الشهر. لو له أيام الشهر ده، احسب الشهر قبل ما توقفه.",
                    "Your salaries go by attendance, and someone stopped isn't in the month's calculation. If they are owed days this month, calculate it before you stop them.")}
              </p>
            </div>
            <p className="text-sm leading-relaxed">{L(`بعد كده مايتختارش في ${attendance ? "الحضور والسلف" : "السلف والخصومات"}. سجله ومرتباته اللي فاتت بيفضلوا، وتقدر ترجّعه في أي وقت.`,
              `After that you can't choose them in ${attendance ? "attendance and advances" : "advances and deductions"}. Their record and past salaries stay, and you can bring them back at any time.`)}</p>
            {setActive.isError && <ErrorBox message={(setActive.error as Error).message} />}
            <div className="flex gap-2.5">
              <Button type="submit" variant="danger" className="h-10 flex-1 font-bold" disabled={!stopping.lastDay || setActive.isPending}>{setActive.isPending ? <Spinner /> : L("إيقاف", "Stop")}</Button>
              <Button type="button" variant="outline" className="h-10 flex-1" onClick={() => setStopping(null)}>{L("إلغاء", "Cancel")}</Button>
            </div>
          </form>
        )}
      </Modal>
    </div>
  );
}

/** The last day someone worked, with what is wrong with it under its box. */
function LastDay({ id, value, hired, wrong, about, onChange, onBlur }: {
  id: string; value: string; hired: string | null; wrong: string | null; about?: string; onChange: (day: string) => void; onBlur: () => void;
}) {
  const { L } = useText();
  return (
    <div>
      <label htmlFor={id} className={LABEL}>{L("آخر يوم شغل", "Last day worked")}</label>
      <Input id={id} type="date" className="num" min={hired || undefined} max={lastDayOf(currentMonth())} value={value} aria-invalid={!!wrong}
             aria-describedby={[wrong && `${id}-wrong`, about].filter(Boolean).join(" ") || undefined} onChange={(e) => onChange(e.target.value)} onBlur={onBlur} />
      {wrong && <p id={`${id}-wrong`} role="alert" className="mt-1 text-xs leading-relaxed text-destructive-ink">{wrong}</p>}
    </div>
  );
}
