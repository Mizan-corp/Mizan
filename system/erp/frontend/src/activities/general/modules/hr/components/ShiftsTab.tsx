// Work shifts: create, edit, stop (a shift employees or days still name) or delete (an unused one).
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Clock, Pencil, Plus, Power, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { sound } from "@/lib/sound";
import { ListRow, ListRows, ResponsiveList } from "@/components/app/list";
import { Badge, Button, ConfirmDialog, Empty, ErrorBox, Input, Modal, Spinner, useToast } from "@/components/ui";
import { shiftHours } from "../lib";
import { useText } from "../strings";
import { Rows, type Shift, useShifts } from "./common";

type Form = { id?: string; name: string; start_time: string; end_time: string; description: string };

export function ShiftsTab() {
  const { L } = useText();
  const qc = useQueryClient();
  const { toast } = useToast();
  const list = useShifts();
  const [form, setForm] = useState<Form | null>(null);
  const [removing, setRemoving] = useState<Shift | null>(null);
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["hr-shifts"] });
    qc.invalidateQueries({ queryKey: ["hr-employees"] });
    qc.invalidateQueries({ queryKey: ["payroll-period"] });
  };
  const save = useMutation({
    mutationFn: (f: Form) => {
      const body = { name: f.name.trim(), start_time: f.start_time, end_time: f.end_time, description: f.description.trim() };
      return f.id ? api.put(`/hr/shifts/${f.id}`, body) : api.post("/hr/shifts", body);
    },
    onSuccess: (_r, f) => {
      sound.success();
      toast("success", f.id ? L("حُفظت الوردية", "Shift saved") : L("أُضيفت الوردية", "Shift added"));
      setForm(null);
      refresh();
    },
    onError: () => sound.error(),
  });
  const remove = useMutation({
    mutationFn: (s: Shift) => api.del(`/hr/shifts/${s.id}`),
    onSuccess: () => {
      toast("success", L("حُذفت الوردية أو أُوقفت إن كانت مستخدمة", "The shift was deleted, or stopped if it is in use"));
      setRemoving(null);
      refresh();
    },
    onError: (e) => {
      setRemoving(null);
      toast("error", (e as Error).message);
    },
  });
  const activate = useMutation({
    mutationFn: (s: Shift) => api.put(`/hr/shifts/${s.id}`, { is_active: true }),
    onSuccess: () => { toast("success", L("أُعيد تفعيل الوردية", "The shift is back in use")); refresh(); },
    onError: (e) => toast("error", (e as Error).message),
  });
  const valid = (f: Form) => f.name.trim() && /^\d{2}:\d{2}$/.test(f.start_time) && /^\d{2}:\d{2}$/.test(f.end_time);

  const actions = (s: Shift) => (
    <div className="flex justify-end gap-1">
      <Button variant="ghost" size="icon" className="size-8 px-0! max-md:size-11" aria-label={L(`تعديل ${s.name}`, `Edit ${s.name}`)}
              onClick={() => setForm({ id: s.id, name: s.name, start_time: s.start_time.slice(0, 5), end_time: s.end_time.slice(0, 5), description: s.description ?? "" })}>
        <Pencil className="size-4" />
      </Button>
      {s.is_active ? (
        <Button variant="ghost" size="icon" className="size-8 px-0! max-md:size-11 text-danger" aria-label={L(`حذف ${s.name}`, `Delete ${s.name}`)} onClick={() => setRemoving(s)}>
          <Trash2 className="size-4" />
        </Button>
      ) : (
        <Button variant="ghost" size="icon" className="size-8 px-0! max-md:size-11" aria-label={L(`تفعيل ${s.name}`, `Bring back ${s.name}`)} disabled={activate.isPending}
                onClick={() => activate.mutate(s)}>
          <Power className="size-4" />
        </Button>
      )}
    </div>
  );

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-muted">{L("مواعيد الدوام التي يُحسب منها التأخير والانصراف المبكر والإضافي.", "The working hours that lateness, leaving early and overtime are counted from.")}</p>
        <Button onClick={() => setForm({ name: "", start_time: "09:00", end_time: "17:00", description: "" })}><Plus className="size-4" /> {L("وردية", "Shift")}</Button>
      </div>
      {list.isLoading ? <Rows n={3} /> : list.isError ? (
        <ErrorBox message={(list.error as Error).message} onRetry={() => list.refetch()} />
      ) : !list.data?.length ? (
        <Empty text={L("لا توجد ورديات", "No shifts yet")}
               hint={L("موظف من غير وردية يُحسب على الوردية الافتراضية لو محددة في الإعدادات، وإلا فكل يوم حضور يوم كامل من غير إضافي",
                 "An employee without a shift follows the default one, if the settings have it. Otherwise each day attended is a full day with no overtime.")} icon={<Clock className="size-10" />} />
      ) : (
        <ResponsiveList tableFrom={640} table={
        <div className="overflow-x-auto rounded-xl border border-line bg-card">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line text-xs text-muted">
                <th className="p-3 text-start">{L("الوردية", "Shift")}</th>
                <th className="p-3 text-start">{L("من", "From")}</th>
                <th className="p-3 text-start">{L("إلى", "To")}</th>
                <th className="num p-3 text-end">{L("الساعات", "Hours")}</th>
                <th className="num p-3 text-end">{L("الموظفون", "Employees")}</th>
                <th className="p-3 text-start">{L("الحالة", "Status")}</th>
                <th className="p-3"><span className="sr-only">{L("إجراءات", "Actions")}</span></th>
              </tr>
            </thead>
            <tbody>
              {list.data.map((s) => (
                <tr key={s.id} className={`border-b border-line/60 last:border-0 ${s.is_active ? "" : "opacity-60"}`}>
                  <td className="p-3 font-bold">{s.name}{s.description ? <div className="text-[11px] font-normal text-muted">{s.description}</div> : null}</td>
                  <td className="num p-3" dir="ltr">{s.start_time}</td>
                  <td className="num p-3" dir="ltr">{s.end_time}</td>
                  <td className="num p-3 text-end">{shiftHours(s.start_time, s.end_time)}</td>
                  <td className="num p-3 text-end">{s.employees}</td>
                  <td className="p-3">{s.is_active ? <Badge tone="success">{L("نشطة", "In use")}</Badge> : <Badge tone="muted">{L("موقوفة", "Stopped")}</Badge>}</td>
                  <td className="p-3">
                    {actions(s)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        }>
          <ListRows label={L("الورديات", "Shifts")}>
            {list.data.map((s) => (
              <ListRow key={s.id} title={s.name} amount={<span className="num" dir="ltr">{s.start_time} – {s.end_time}</span>} aside={actions(s)}
                details={[!s.is_active && L("موقوفة", "Stopped"), L(`الساعات: ${shiftHours(s.start_time, s.end_time)}`, `${shiftHours(s.start_time, s.end_time)} hours`),
                  L(`الموظفون: ${s.employees}`, `${s.employees} ${s.employees === 1 ? "employee" : "employees"}`), s.description]} />
            ))}
          </ListRows>
        </ResponsiveList>
      )}
      <Modal open={!!form} onClose={() => setForm(null)} title={form?.id ? L("تعديل الوردية", "Edit the shift") : L("وردية جديدة", "New shift")}>
        {form && (
          <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); if (!save.isPending && valid(form)) save.mutate(form); }}>
            <div>
              <label htmlFor="sh-name" className="mb-1 block text-xs font-semibold text-muted">{L("الاسم", "Name")} *</label>
              <Input id="sh-name" autoFocus maxLength={128} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="sh-start" className="mb-1 block text-xs font-semibold text-muted">{L("من", "From")} *</label>
                <Input id="sh-start" type="time" className="num" value={form.start_time} onChange={(e) => setForm({ ...form, start_time: e.target.value })} />
              </div>
              <div>
                <label htmlFor="sh-end" className="mb-1 block text-xs font-semibold text-muted">{L("إلى", "To")} *</label>
                <Input id="sh-end" type="time" className="num" value={form.end_time} onChange={(e) => setForm({ ...form, end_time: e.target.value })} />
              </div>
            </div>
            {valid(form) && <p className="text-xs text-muted">{L("مدة الوردية:", "Length:")} <span className="num">{shiftHours(form.start_time, form.end_time)}</span> {L("ساعة", "hours")}{form.end_time <= form.start_time ? L(" (تنتهي في اليوم التالي)", " (ends the next day)") : ""}</p>}
            <div>
              <label htmlFor="sh-desc" className="mb-1 block text-xs font-semibold text-muted">{L("وصف", "Note")}</label>
              <Input id="sh-desc" maxLength={1000} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
            </div>
            {save.isError && <ErrorBox message={(save.error as Error).message} />}
            <Button type="submit" className="w-full h-10 font-bold" disabled={save.isPending || !valid(form)}>{save.isPending ? <Spinner /> : L("حفظ", "Save")}</Button>
          </form>
        )}
      </Modal>
      <ConfirmDialog
        open={!!removing}
        onClose={() => setRemoving(null)}
        onConfirm={() => removing && !remove.isPending && remove.mutate(removing)}
        title={L(`حذف الوردية ${removing?.name ?? ""}`, `Delete the shift ${removing?.name ?? ""}`)}
        message={L("إن كان موظفون أو أيام حضور يحملون هذه الوردية تُوقف ولا تُحذف، وتبقى لهم كما هي.", "If employees or days of attendance have this shift, it is stopped, not deleted, and stays theirs as it is.")}
        confirmLabel={L("حذف أو إيقاف", "Delete or stop")}
      />
    </div>
  );
}
