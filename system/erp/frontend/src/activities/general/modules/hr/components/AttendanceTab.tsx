// Attendance: the month's days, paged and filtered by employee; a day entered or corrected by hand
// (kept by later imports); the fingerprint device's file, or one like the sample; the month's attendance report.
// The server answers with the days of the reader's branches, and refuses the rest (hr/services/employee_branches.py).
import { useId, useRef, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Download, FileText, Pencil, Plus, Upload } from "lucide-react";
import { api, downloadExport } from "@/lib/api";
import { date as fmtDate, today } from "@/lib/format";
import { DateField } from "@/components/app/date-field";
import { called } from "@app/components/BranchNote";
import { useAuth } from "@/stores/auth";
import { sound } from "@/lib/sound";
import { cn } from "@/lib/utils";
import { Button, Empty, ErrorBox, Input, Modal, Select, Spinner, useToast } from "@/components/ui";
import { printDocument, receiptParams, showDocumentError } from "@app/lib/documents";
import { newClientId } from "../../finance/api";
import { pageCount } from "../../finance/lib";
import { ATTENDANCE_STATUS, clockOf, currentMonth, monthName, type Paged } from "../lib";
import { useText } from "../strings";
import { Pager, Rows } from "./common";
import { DayRead } from "./DayRead";
import { type Person, PersonPicker } from "./PersonPicker";

export interface Day {
  id: string; employee_id: string; emp_name: string; work_date: string; check_in: string | null; check_out: string | null;
  status: string; edited: boolean | null; edit_reason: string | null; notes: string | null; shift_override: string | null;
  excuse_no_late: boolean | null; excuse_no_early: boolean | null; excuse_allow_overtime: boolean | null;
  /** The branch they were in on it, and whether it is the reader's own, which somebody else changes. */
  branch?: string | null; own?: boolean;
}
interface ImportResult { saved: boolean; added: number; updated: number; skipped: number; total: number; errors: string[]; kept?: string[]; not_yours?: string[] }
interface Choices { people: Person[]; shifts: { id: string; name: string; start_time: string; end_time: string }[] }

const PAGE_SIZE = 50;
const NO_REASON = "تعديل يدوي"; // what the server writes when no reason was given
const emptyForm = { employee_id: "", name: "", work_date: "", check_in: "", check_out: "", status: "present", edit_reason: "", notes: "",
  shift_override: "", excuse_no_late: false, excuse_no_early: false, excuse_allow_overtime: false };
type Form = typeof emptyForm;

/** `branches`: a branch manager's page, with the branches they choose from: none in a shop of one. */
export function AttendanceTab({ branches }: { branches?: { id: string; name: string }[] }) {
  const qc = useQueryClient();
  const { toast } = useToast();
  const { en, L } = useText();
  const [month, setMonth] = useState(currentMonth());
  const [branch, setBranch] = useState("");
  const [employee, setEmployee] = useState("");
  const [page, setPage] = useState(1);
  const [form, setForm] = useState<Form | null>(null);
  const [reading, setReading] = useState<Day | null>(null);
  const [importing, setImporting] = useState(false);
  const keptId = useId();
  const [result, setResult] = useState<(ImportResult & { of: File; attempt: string }) | null>(null);
  const file = useRef<HTMLInputElement>(null);
  const sending = useRef(false);

  const everyBranch = useAuth((s) => s.user?.all_branches !== false), doesPay = useAuth((s) => s.can)("payroll");
  const choices = useQuery({
    queryKey: ["hr-employees", "attendance", month, branch],
    queryFn: () => api.get<Choices>("/hr/attendance/choices", { month, branch: branch || undefined }),
    placeholderData: keepPreviousData,
    enabled: !!month,
  });
  const people = choices.data?.people ?? [];
  const att = useQuery({
    queryKey: ["hr-attendance", month, branch, employee, page],
    queryFn: () => api.get<Paged<Day> & { closed: boolean }>("/hr/attendance", { month, branch: branch || undefined, employee_id: employee || undefined, page, page_size: PAGE_SIZE }),
    placeholderData: keepPreviousData,
    enabled: !!month,
  });
  const save = useMutation({
    mutationFn: (f: Form) =>
      api.post("/hr/attendance", {
        employee_id: f.employee_id, work_date: f.work_date, check_in: f.check_in || null, check_out: f.check_out || null,
        status: f.status, edit_reason: f.edit_reason || null, notes: f.notes || null, shift_override: f.shift_override || null,
        excuse_no_late: f.excuse_no_late, excuse_no_early: f.excuse_no_early, excuse_allow_overtime: f.excuse_allow_overtime,
      }),
    onSuccess: () => {
      sound.success();
      toast("success", L("حُفظ يوم الحضور", "The day is saved"));
      setForm(null);
      qc.invalidateQueries({ queryKey: ["hr-attendance"] });
      qc.invalidateQueries({ queryKey: ["payroll-period"] });
    },
    onError: () => sound.error(),
  });
  const upload = useMutation({
    // Read first: a file with a row that can't be imported is saved only once whoever chose it has seen which.
    mutationFn: async ({ of, attempt, seen }: { of: File; attempt: string; seen: boolean }) => {
      const send = (check: boolean) => {
        const data = new FormData();
        data.append("file", of);
        data.append("client_id", attempt);
        return api.postForm<ImportResult>(`/hr/attendance/import-csv?lang=${en ? "en" : "ar"}${check ? "&check=true" : ""}`, data);
      };
      const read = seen ? null : await send(true);
      return { ...(read?.errors.length ? read : await send(false)), of, attempt };
    },
    onSuccess: (r) => {
      setResult(r);
      if (!r.saved) return;
      sound.success();
      qc.invalidateQueries({ queryKey: ["hr-attendance"] });
      qc.invalidateQueries({ queryKey: ["payroll-period"] });
    },
    onError: () => sound.error(),
    onSettled: () => { sending.current = false; },
  });
  // The second press of a double click comes before the button is drawn as disabled.
  const importFile = (file: Parameters<typeof upload.mutate>[0]) => {
    if (sending.current) return;
    sending.current = true;
    upload.mutate(file);
  };

  const rows = att.data?.items ?? [];
  const pages = pageCount(att.data?.total ?? 0, PAGE_SIZE);
  const closed = !!att.data?.closed, several = (branches?.length ?? 0) > 1;
  const nobody = !!branches?.length && !everyBranch && !branch && !employee && choices.isSuccess && !people.length && att.isSuccess && !rows.length;
  const monthOf = (day: string) => monthName(Number(day.slice(5, 7)), en);
  const editOf = (a: Day): Form => ({
    employee_id: a.employee_id, name: a.emp_name, work_date: a.work_date, check_in: clockOf(a.check_in).replace("—", ""), check_out: clockOf(a.check_out).replace("—", ""),
    status: a.status, edit_reason: "", notes: a.notes ?? "", shift_override: a.shift_override ?? "",
    excuse_no_late: !!a.excuse_no_late, excuse_no_early: !!a.excuse_no_early, excuse_allow_overtime: !!a.excuse_allow_overtime,
  });

  /** What the file did, without the counts that are 0. */
  const imported = (r: ImportResult): string => {
    const counts = (r.saved ? [[r.added, "اتضافت", "added"], [r.updated, "اتحدّثت", "updated"], [r.skipped, "اتسابت", "left out"]] as const
      : [[r.added, "هتتضاف", "to add"], [r.updated, "هتتحدّث", "to update"], [r.skipped, "هتتساب", "to leave out"]] as const).filter(([n]) => n > 0);
    if (!counts.length) return L("الملف مفيهوش أيام.", "The file has no days in it.");
    return L(`أيام ${counts.map(([n, ar]) => `${ar}: ${n}`).join("، و")}.`, `Days ${counts.map(([n, , en]) => `${en}: ${n}`).join(", ")}.`);
  };

  /** What a day has beside its times: another status than present, and the words of whoever typed it. */
  const note = (a: Day): string => {
    const st = ATTENDANCE_STATUS[a.status];
    return [a.status !== "present" && (st ? L(st.label, st.en) : a.status), a.edited && L("يدوي", "By hand"), a.edit_reason !== NO_REASON && a.edit_reason, a.notes].filter(Boolean).join(" · ");
  };

  const OWN = L("ده يومك إنت، فحد تاني اللي يعدّله.", "This day is yours, so someone else changes it.");
  const readOnly = (a: Day) => closed || !!a.own;
  const why = (a: Day): string => (a.own && !closed ? OWN
    : `${L(`مرتبات ${monthOf(a.work_date)} اعتمدت، فاليوم ده للقراية بس.`, `${monthOf(a.work_date)}'s salaries are approved, so this day can only be read.`)}${
      doesPay ? "" : L(" لو فيه غلط، كلّم اللي بيعمل المرتبات.", " If it's wrong, tell whoever does the salaries.")}`);
  const open = (a: Day) => { if (readOnly(a)) setReading(a); else { save.reset(); setForm(editOf(a)); } };

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3 rounded-xl border border-line bg-card p-3">
        <div className={cn("flex flex-wrap items-end gap-3", several && "max-md:grid max-md:w-full max-md:grid-cols-[minmax(0,5fr)_minmax(0,4fr)] max-md:[&_input]:px-2.5 max-md:[&>:last-child]:col-span-2 max-md:[&_input]:w-full max-md:[&_select]:w-full")}>
          <div>
            <label htmlFor="att-month" className="mb-1 block text-xs font-medium text-muted">{L("الشهر", "Month")}</label>
            <Input id="att-month" type="month" className="num w-44" value={month} onChange={(e) => { setMonth(e.target.value); setEmployee(""); setPage(1); }} />
          </div>
          {several && (
            <div>
              <label htmlFor="att-branch" className="mb-1 block text-xs font-medium text-muted">{L("الفرع", "Branch")}</label>
              <Select id="att-branch" className="w-44" value={branch} onChange={(e) => { setBranch(e.target.value); setEmployee(""); setPage(1); }}>
                <option value="">{everyBranch ? L("كل الفروع", "All branches") : L("فروعك كلها", "Your branches")}</option>
                {branches!.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
              </Select>
            </div>
          )}
          {!nobody && <div>
            <label htmlFor="att-emp" className="mb-1 block text-xs font-medium text-muted">{L("الموظف", "Employee")}</label>
            <Select id="att-emp" className="w-52" value={employee} onChange={(e) => { setEmployee(e.target.value); setPage(1); }}>
              <option value="">{L("كل الموظفين", "All employees")}</option>
              {people.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
            </Select>
          </div>}
        </div>
        {!nobody && <div className="flex flex-wrap gap-2 max-md:[&_button]:h-11">
          <Button variant="outline" disabled={!month} onClick={() => printDocument("/hr/attendance/report", { month, ...(branch && { branch }), ...receiptParams() })}>
            <FileText className="size-4" /> {L("تقرير الحضور", "Attendance report")}
          </Button>
          {!closed && <>
            <Button variant="outline" onClick={() => { setResult(null); setImporting(true); }}><Upload className="size-4" /> {L("استيراد ملف البصمة", "Import the attendance file")}</Button>
            <Button onClick={() => { save.reset(); setForm({ ...emptyForm, employee_id: people.some((p) => p.id === employee && !p.own) ? employee : "", work_date: month === currentMonth() ? today() : "" }); }}>
              <Plus className="size-4" /> {L("تسجيل يوم", "Record a day")}
            </Button>
          </>}
        </div>}
      </div>

      {closed && <p className="rounded-xl bg-secondary px-4 py-3 text-sm leading-relaxed">{L(`مرتبات ${monthOf(`${month}-01`)} اعتمدت، فأيامه للقراية بس.`, `${monthOf(`${month}-01`)}'s salaries are approved, so its days can only be read.`)}</p>}

      {att.isLoading ? <Rows /> : att.isError ? (
        <ErrorBox message={(att.error as Error).message} onRetry={() => att.refetch()} />
      ) : nobody ? (
        <div className="rounded-xl border border-line bg-card px-5 py-10 text-center">
          <p className="font-semibold">{branches!.length > 1 ? L("مفيش موظفين على فروعك لسه", "No employees in your branches yet")
            : L(`مفيش موظفين على ${called(branches![0].name)} لسه`, `No employees in \u2068${branches![0].name}\u2069 yet`)}</p>
          <p className="mx-auto mt-1 max-w-[26rem] text-balance text-sm leading-relaxed text-muted">{L("الفرع بيتحدد من صفحة كل موظف. اطلبها من صاحب المحل أو اللي معاه «كل الفروع».", "The branch is set on each employee's page. Ask the owner, or someone with “All branches”.")}</p>
        </div>
      ) : !rows.length ? (
        <Empty text={L("لا توجد سجلات حضور في هذا الشهر", "No attendance recorded this month")} hint={L("استورد ملف جهاز البصمة أو سجّل الأيام يدوياً", "Import the fingerprint device's file, or record the days by hand")} icon={<CalendarClock className="size-10" />} />
      ) : (
        <>
          <ul className="divide-y divide-line rounded-xl border border-line bg-card md:hidden">
            {rows.map((a) => (
              <li key={a.id}>
                <button type="button" className="flex min-h-14 w-full items-start justify-between gap-3 px-4 py-3 text-start" onClick={() => open(a)}>
                  <span className="min-w-0">
                    <span className="block font-semibold"><bdi>{a.emp_name}</bdi></span>
                    <span className="block text-sm text-muted">{fmtDate(a.work_date)}{several && a.branch && <> · <bdi>{a.branch}</bdi></>}{note(a) && <> · <bdi>{note(a)}</bdi></>}</span>
                    {a.own && !closed && <span className="block text-sm text-muted">{OWN}</span>}
                  </span>
                  <span className="num shrink-0" dir="ltr">{a.check_in || a.check_out ? `${clockOf(a.check_in)} – ${clockOf(a.check_out)}` : ""}</span>
                </button>
              </li>
            ))}
          </ul>
          <div className="overflow-x-auto rounded-xl border border-line bg-card max-md:hidden">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-line text-xs text-muted">
                  <th className="p-3 text-start">{L("الموظف", "Employee")}</th>
                  <th className="p-3 text-start">{L("اليوم", "Day")}</th>
                  <th className="p-3 text-start">{L("الحضور", "In")}</th>
                  <th className="p-3 text-start">{L("الانصراف", "Out")}</th>
                  <th className="p-3 text-start">{L("ملاحظات", "Notes")}</th>
                  <th className="p-3"><span className="sr-only">{L("إجراءات", "Actions")}</span></th>
                </tr>
              </thead>
              <tbody>
                {rows.map((a) => (
                  <tr key={a.id} className="border-b border-line/60 last:border-0 hover:bg-elevated/40">
                    <td className="p-3">
                      {/* No pencil where nothing is changed: the name opens the day to read. */}
                      {readOnly(a) ? <button type="button" className="min-h-6 text-start font-semibold underline-offset-4 hover:underline focus-visible:outline-2 focus-visible:outline-ring" onClick={() => open(a)}><bdi>{a.emp_name}</bdi></button>
                        : <span className="block font-semibold"><bdi>{a.emp_name}</bdi></span>}
                      {several && a.branch && <span className="block text-[13px] text-muted"><bdi>{a.branch}</bdi></span>}
                    </td>
                    <td className="whitespace-nowrap p-3 text-muted">{fmtDate(a.work_date)}</td>
                    <td className="p-3"><span className="num" dir="ltr">{clockOf(a.check_in)}</span></td>
                    <td className="p-3"><span className="num" dir="ltr">{clockOf(a.check_out)}</span></td>
                    <td className="p-3 text-muted">{note(a) && <bdi>{note(a)}</bdi>}{a.own && !closed && <span className="block">{OWN}</span>}</td>
                    <td className="p-3 text-end">
                      {!readOnly(a) && <Button variant="ghost" size="icon" className="size-9 px-0!" aria-label={L(`تعديل يوم ${a.emp_name}`, `Change the day of ${a.emp_name}`)} onClick={() => open(a)}>
                        <Pencil className="size-4" />
                      </Button>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pager page={page} pages={pages} total={att.data?.total ?? 0} unit={(n) => L(n === 1 ? "يوم حضور واحد" : n === 2 ? "يومين حضور" : `${n} ${n <= 10 ? "أيام" : "يوم"} حضور`, `${n} ${n === 1 ? "day" : "days"}`)} busy={att.isFetching} onPage={setPage} />
        </>
      )}

      <DayRead day={reading} note={reading ? note(reading) : ""} why={reading ? why(reading) : ""} onClose={() => setReading(null)} />

      <Modal open={!!form} onClose={() => setForm(null)} title={L("تسجيل حضور", "Record attendance")}>
        {form && (
          <form className="flex flex-col gap-3 max-md:[&_input:not([type=checkbox])]:h-11 max-md:[&_select]:h-11" onSubmit={(e) => { e.preventDefault(); if (!save.isPending && form.employee_id && form.work_date) save.mutate(form); }}>
            <div>
              <label htmlFor="af-emp" className="mb-1 block text-xs font-semibold text-muted">{L("الموظف", "Employee")}</label>
              {form.name ? <Input id="af-emp" dir="auto" readOnly value={form.name} />
                : <PersonPicker id="af-emp" autoFocus people={people.filter((p) => !p.own)} value={form.employee_id} onPick={(employee_id) => setForm({ ...form, employee_id })} />}
              {choices.isError && <ErrorBox message={(choices.error as Error).message} onRetry={() => choices.refetch()} />}
            </div>
            <div>
              <label htmlFor="af-day" className="mb-1 block text-xs font-semibold text-muted">{L("اليوم", "Day")}</label>
              {form.name ? <Input id="af-day" readOnly value={fmtDate(form.work_date)} /> : <DateField id="af-day" className="max-md:h-11" value={form.work_date} onChange={(work_date) => setForm({ ...form, work_date })} />}
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="af-in" className="mb-1 block text-xs font-semibold text-muted">{L("الحضور", "In")}</label>
                <Input id="af-in" type="time" className="num" value={form.check_in} onChange={(e) => setForm({ ...form, check_in: e.target.value })} />
              </div>
              <div>
                <label htmlFor="af-out" className="mb-1 block text-xs font-semibold text-muted">{L("الانصراف", "Out")}</label>
                <Input id="af-out" type="time" className="num" value={form.check_out} onChange={(e) => setForm({ ...form, check_out: e.target.value })} />
              </div>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="af-status" className="mb-1 block text-xs font-semibold text-muted">{L("الحالة", "Status")}</label>
                <Select id="af-status" value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
                  {["present", "absent", "leave", "mission", "excuse"].map((k) => <option key={k} value={k}>{L(ATTENDANCE_STATUS[k].label, ATTENDANCE_STATUS[k].en)}</option>)}
                </Select>
              </div>
              <div>
                <label htmlFor="af-shift" className="mb-1 block text-xs font-semibold text-muted">{L("وردية مختلفة لهذا اليوم", "Another shift for this day")}</label>
                <Select id="af-shift" value={form.shift_override} onChange={(e) => setForm({ ...form, shift_override: e.target.value })}>
                  <option value="">{L("— ورديته المعتادة —", "— Their usual shift —")}</option>
                  {choices.data?.shifts.map((s) => <option key={s.id} value={s.id}>{`${s.name} (${s.start_time}–${s.end_time})`}</option>)}
                </Select>
              </div>
            </div>
            {form.status === "excuse" && (
              <div className="flex flex-wrap gap-4 text-xs">
                <label className="flex items-center gap-1.5"><input type="checkbox" checked={form.excuse_no_late} onChange={(e) => setForm({ ...form, excuse_no_late: e.target.checked })} /> {L("بلا خصم تأخير", "No deduction for lateness")}</label>
                <label className="flex items-center gap-1.5"><input type="checkbox" checked={form.excuse_no_early} onChange={(e) => setForm({ ...form, excuse_no_early: e.target.checked })} /> {L("بلا خصم انصراف مبكر", "No deduction for leaving early")}</label>
                <label className="flex items-center gap-1.5"><input type="checkbox" checked={form.excuse_allow_overtime} onChange={(e) => setForm({ ...form, excuse_allow_overtime: e.target.checked })} /> {L("يُحتسب الإضافي", "Overtime counts")}</label>
              </div>
            )}
            <div>
              <label htmlFor="af-reason" className="mb-1 block text-xs font-semibold text-muted">{L("سبب الإدخال اليدوي", "Why it is entered by hand")}</label>
              <Input id="af-reason" maxLength={500} value={form.edit_reason} placeholder={L("مثلاً: نسي البصمة", "e.g. forgot to punch")}
                     onChange={(e) => setForm({ ...form, edit_reason: e.target.value })} />
            </div>
            <p className="text-xs text-muted">{L("اليوم المسجّل يدويًا لا يستبدله استيراد ملف الحضور لاحقًا. لا يُسجّل حضور في شهر رواتبه معتمدة أو مصروفة.", "A day recorded by hand isn't replaced by a file imported later. No attendance is recorded in a month whose salaries are approved or paid.")}</p>
            {save.isError && <ErrorBox message={(save.error as Error).message} />}
            <div className="flex gap-2.5 max-md:[&_button]:h-11">
              <Button type="submit" className="h-10 min-w-24 font-bold" disabled={save.isPending || !form.employee_id || !form.work_date}>
                {save.isPending ? <Spinner /> : L("حفظ", "Save")}
              </Button>
              <Button type="button" variant="outline" className="h-10" onClick={() => setForm(null)}>{L("رجوع", "Back")}</Button>
            </div>
          </form>
        )}
      </Modal>

      <Modal open={importing} onClose={() => setImporting(false)} title={L("استيراد ملف البصمة", "Import the attendance file")}>
        <div className="flex flex-col gap-4">
          <p className="text-sm leading-relaxed text-muted">
            {L("ملف جهاز البصمة زي ما هو، أو ملف Excel أو CSV فيه كود الموظف أو اسمه، والتاريخ، ووقت الحضور والانصراف. اليوم المسجّل يدويًا وأيام الشهر المعتمد بيفضلوا زي ما هم.",
              "The fingerprint device's file as it is, or an Excel or CSV file with the employee's code or name, the date, and the check-in and check-out times. Days recorded by hand, and those of an approved month, stay as they are.")}
          </p>
          <input ref={file} type="file" hidden accept=".dat,.csv,.txt,.xlsx,.xls" aria-label={L("ملف الحضور", "Attendance file")}
                 onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) { setResult(null); importFile({ of: f, attempt: newClientId(), seen: false }); } }} />
          <div className="flex flex-wrap gap-2">
            <Button className="h-11" disabled={upload.isPending} onClick={() => file.current?.click()}>
              {upload.isPending ? <Spinner /> : <Upload className="size-4" />} {L("اختار الملف", "Choose the file")}
            </Button>
            <Button variant="outline" className="h-11" onClick={() => void downloadExport("/hr/attendance/sample-file", undefined, "attendance-sample.xlsx").catch(showDocumentError)}>
              <Download className="size-4" /> {L("نزّل ملف مثال", "Download a sample")}
            </Button>
          </div>
          {upload.isError && <ErrorBox message={(upload.error as Error).message} />}
          {result && (
            <div role="status" className="rounded-xl border border-line bg-elevated/40 p-3 text-sm">
              <p className="font-semibold">{result.saved ? imported(result) : L("في سطور مش هتدخل. لسه ما اتحفظش حاجة.", "Some rows can't be imported. Nothing is saved yet.")}</p>
              {!!result.errors.length && (
                <ul className="mt-2 list-disc ps-5 text-xs text-destructive-ink">{result.errors.map((e, i) => <li key={i}>{e}</li>)}</ul>
              )}
              {!!result.kept?.length && (
                <div className="mt-3">
                  <p id={keptId}>{L("أيام المسجّل فيها غير اللي في الملف، وبتفضل زي ما هي. لو الملف هو الصح، عدّل اليوم بإيدك:", "Days recorded differently from the file. They stay as they are; if the file is right, change the day by hand:")}</p>
                  <ul aria-labelledby={keptId} className="mt-2 list-disc ps-5 text-xs text-muted">{result.kept.map((e) => <li key={e}>{e}</li>)}</ul>
                </div>
              )}
              {!!result.not_yours?.length && <ul className="mt-2 list-disc ps-5 text-[13px] leading-relaxed text-muted">{result.not_yours.map((e) => <li key={e}>{e}</li>)}</ul>}
              {!result.saved && <p className="mt-3">{imported(result)}</p>}
              {!result.saved && result.added + result.updated > 0 && (
                <Button className="mt-3 h-11" disabled={upload.isPending} onClick={() => importFile({ of: result.of, attempt: result.attempt, seen: true })}>{L("استورد الباقي", "Import the rest")}</Button>
              )}
            </div>
          )}
        </div>
      </Modal>
    </div>
  );
}
