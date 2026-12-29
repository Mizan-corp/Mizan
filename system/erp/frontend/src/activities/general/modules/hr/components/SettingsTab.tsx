// The payroll rules (HR-12): typed settings; a deduction rule stays empty until the shop sets it. They apply
// from the next calculation; an approved month keeps what it was approved with.
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Save } from "lucide-react";
import { api } from "@/lib/api";
import { sound } from "@/lib/sound";
import { Button, ErrorBox, Input, Select, Spinner, useToast } from "@/components/ui";
import { AmountInput } from "@app/components/AmountInput";
import { amountProblem } from "@app/lib/amount";
import { type HrSettings, NUMBER_SETTINGS, type SettingsForm, settingsForm, settingsPayload, WEEKDAYS, WEEKDAYS_EN } from "../lib";
import { useText } from "../strings";
import { Rows } from "./common";

const FLAGS: { key: keyof HrSettings; label: string; en: string }[] = [
  { key: "weekend_paid", label: "يوم العطلة الأسبوعية مدفوع (لا يُحسب غياباً)", en: "The weekly day off is paid (not counted as absence)" },
  { key: "overtime_enabled", label: "احتساب العمل الإضافي", en: "Count overtime" },
];

const HINTS: Record<string, [ar: string, en: string]> = {
  "": ["لحد ما تختار، المرتبات بتتحسب من الحضور لو فيه حضور متسجل، ولو مفيش هنسألك قبل الحساب.",
    "Until you choose, pay is worked out from attendance if any is recorded. If there is none, we ask before calculating."],
  yes: ["الموظف بياخد عن أيامه وساعاته المسجلة، بالقواعد اللي تحت.", "Each employee is paid for the days and hours recorded, by the rules below."],
  no: ["المرتب الشهري كامل، ناقص السلف والخصومات. واللي بدأ أو ساب في نص الشهر بياخد بأيامه.",
    "The whole monthly salary, less advances and deductions. Whoever joined or left during the month is paid by days."],
};

export function SettingsTab() {
  const qc = useQueryClient();
  const { toast } = useToast();
  const { en, L } = useText();
  const q = useQuery({ queryKey: ["hr-settings"], queryFn: () => api.get<HrSettings>("/hr/settings") });
  const [form, setForm] = useState<SettingsForm | null>(null);
  useEffect(() => {
    if (q.data && !form) setForm(settingsForm(q.data));
  }, [q.data, form]);
  const payload = form ? settingsPayload(form) : null;
  const save = useMutation({
    mutationFn: () => api.put<HrSettings>("/hr/settings", { settings: payload }),
    onSuccess: (s) => {
      sound.success();
      toast("success", L("حُفظت إعدادات الرواتب", "Payroll settings saved"));
      setForm(settingsForm(s));
      qc.setQueryData(["hr-settings"], s);
      qc.invalidateQueries({ queryKey: ["payroll-period"] });
    },
    onError: () => sound.error(),
  });

  if (q.isLoading || (!form && !q.isError)) return <Rows n={4} />;
  if (q.isError) return <ErrorBox message={(q.error as Error).message} onRetry={() => q.refetch()} />;
  const f = form!;
  const rule = (s: (typeof NUMBER_SETTINGS)[number]) => ({ places: s.step ? 2 : 0, min: s.min, max: s.max });
  // An answer given is changed, never emptied; one not given yet is the payroll's to ask for.
  const needed = (s: (typeof NUMBER_SETTINGS)[number]) => !s.rule && !(s.answer && q.data?.[s.key] == null);
  const wrong = f.records_attendance === "no" ? [] : NUMBER_SETTINGS.filter((s) => { const v = String(f[s.key] ?? ""); return v.trim() ? !s.clock && amountProblem(v, rule(s)) : needed(s); });
  const ready = payload && !wrong.length;
  return (
    <form className="flex max-w-3xl flex-col gap-5 max-md:[&_button]:h-11 max-md:[&_input:not([type=checkbox])]:h-11 max-md:[&_select]:h-11" onSubmit={(e) => { e.preventDefault(); if (ready && !save.isPending) save.mutate(); }}>
      <p className="text-xs text-muted">{L("تُطبق من الحساب التالي للرواتب؛ الشهر المعتمد يبقى كما اعتُمد.", "They apply from the next payroll calculation. An approved month stays as it was approved.")}</p>
      <div className="sm:max-w-[calc(50%-0.5rem)]">
        <label htmlFor="set-attendance" className="mb-1 block text-xs font-semibold text-muted">{L("المحل بيسجّل حضور الموظفين؟", "Do you record attendance?")}</label>
        <Select id="set-attendance" value={String(f.records_attendance)} aria-describedby="set-attendance-hint"
                onChange={(e) => setForm({ ...f, records_attendance: e.target.value })}>
          {q.data?.records_attendance == null && <option value="">{L("اختار", "Choose")}</option>}
          <option value="yes">{L("أيوه، والمرتب بيتحسب من الحضور", "Yes, and pay is worked out from it")}</option>
          <option value="no">{L("لأ، وكل موظف بياخد مرتبه كامل", "No, everyone gets the full salary")}</option>
        </Select>
        <p id="set-attendance-hint" className="mt-1 text-[11px] text-muted">{L(...HINTS[String(f.records_attendance)])}</p>
      </div>
      {f.records_attendance !== "no" && (
        <>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="set-weekend" className="mb-1 block text-xs font-semibold text-muted">{L("يوم العطلة الأسبوعية", "Weekly day off")}</label>
              <Select id="set-weekend" value={String(f.weekend_day)} onChange={(e) => setForm({ ...f, weekend_day: e.target.value })}>
                {(en ? WEEKDAYS_EN : WEEKDAYS).map((d, i) => <option key={i} value={i}>{d}</option>)}
              </Select>
            </div>
            {NUMBER_SETTINGS.map((s) => (
              <div key={s.key}>
                <label htmlFor={`set-${s.key}`} className="mb-1 block text-xs font-semibold text-muted">{L(s.label, s.en[0])}</label>
                {s.clock
                  ? <Input id={`set-${s.key}`} type="time" className="num" value={String(f[s.key] ?? "")} onChange={(e) => setForm({ ...f, [s.key]: e.target.value })} />
                  : <AmountInput id={`set-${s.key}`} {...rule(s)} value={String(f[s.key] ?? "")} onChange={(v) => setForm({ ...f, [s.key]: v })} />}
                <p className="mt-1 text-[11px] text-muted">{L(s.hint, s.en[1])}</p>
              </div>
            ))}
          </div>
          <div className="flex flex-col gap-2">
            {FLAGS.map((x) => (
              <label key={x.key} className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={Boolean(f[x.key])} onChange={(e) => setForm({ ...f, [x.key]: e.target.checked })} /> {L(x.label, x.en)}
              </label>
            ))}
          </div>
        </>
      )}
      {!ready && <ErrorBox message={wrong.length
        ? `${L("راجع:", "Check:")} ${wrong.map((s) => L(s.label, s.en[0])).join(L("، ", ", "))}`
        : L("الوردية الافتراضية محتاجة بدايتها ونهايتها.", "A default shift needs both its start and its end.")} />}
      {save.isError && <ErrorBox message={(save.error as Error).message} />}
      <div>
        <Button type="submit" disabled={!ready || save.isPending}>{save.isPending ? <Spinner /> : <><Save className="size-4" /> {L("حفظ الإعدادات", "Save settings")}</>}</Button>
      </div>
    </form>
  );
}
