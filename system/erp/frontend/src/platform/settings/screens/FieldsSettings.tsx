/**
 * Settings › Extra fields (ERP-GAPS G4): the fields a record's form shows beyond its built-in ones.
 * The activity's fields (from its variants) can be renamed, hidden and flagged; the workspace's
 * own can also be deleted (values already saved stay on the records).
 */
import { Plus } from "lucide-react";
import { useId, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { ErrorBox, useToast } from "@/components/ui";
import { Button } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { Textarea } from "@/components/kit/textarea";
import { Editor } from "@app/framework/settings/Editor";
import { FIELD } from "@app/framework/settings/SettingRow";
import type { SettingsViewProps } from "@app/framework/settings/types";
import { useErpText } from "@app/lib/erpStrings";
import { optionLabel, type FieldDef, type FieldType } from "@app/lib/workspace";
import { type RecordName, RecordRow, RecordTabs, Tick } from "./records";

export interface EditorField extends FieldDef { own: boolean; changed: boolean }
export interface FieldRecord extends RecordName { fields: EditorField[] }

export const useFieldRecords = () => useQuery({ queryKey: ["settings-fields"], queryFn: () => api.get<{ types: FieldType[]; records: FieldRecord[] }>("/settings/fields") });

const TYPES: Record<FieldType, string> = {
  text: "كلام قصير", long_text: "كلام طويل", number: "رقم", money: "مبلغ", date: "تاريخ", bool: "أيوه أو لأ",
  choice: "اختيار من قايمة", multi_choice: "أكتر من اختيار", reference: "مربوطة بسجل تاني", structured: "بيانات متجمّعة",
};
/** What an empty record suggests, by its name. */
const SUCH_AS: Record<string, string> = {
  customer: "زي عيد ميلاد العميل أو اسم اللي رشّحه لك.", supplier: "زي رقم الحساب البنكي للمورد.",
};

export default function FieldsSettings({ path }: Pick<SettingsViewProps, "path">) {
  const { t, tf, named } = useErpText();
  const q = useFieldRecords();
  const [open, setOpen] = useState(false);
  // The last one opened stays drawn while the editor closes.
  const [shown, setShown] = useState<EditorField>();
  const edit = (field?: EditorField) => { setShown(field); setOpen(true); };

  if (q.isPending) return <div className="max-w-[47.5rem] space-y-4" role="status" aria-label={t("جاري التحميل")}><Skeleton className="h-10 w-80 max-w-full" /><Skeleton className="h-60 w-full rounded-lg" /></div>;
  const { records = [], types = [] } = q.data ?? {};
  const current = records.find((r) => r.record === path) ?? records[0];
  if (!current) return <div className="max-w-[47.5rem]"><ErrorBox message={t("الخانات ماتحمّلتش.")} onRetry={() => q.refetch()} /></div>;
  const name = (f: EditorField) => named(f.label || f.key, f.label_en), record = named(current.label, current.label_en);
  const says = (f: EditorField) => [t(TYPES[f.type]), f.required && t("لازم تتكتب"), f.sensitive && t("سرّية"), f.public && t("بتظهر في الموقع"), f.hidden && t("مخفية")].filter(Boolean).join(" · ");

  return (
    <div className="max-w-[47.5rem] space-y-5">
      <RecordTabs page="fields" records={records} current={current.record} count={(r) => records.find((x) => x.record === r)!.fields.length} />
      {current.fields.length > 0 ? (
        <ul className="overflow-hidden rounded-lg border border-border bg-card">
          {current.fields.map((f) => <RecordRow key={f.key} name={name(f)} says={says(f)} off={f.hidden} onClick={() => edit(f)} />)}
        </ul>
      ) : (
        <div className="rounded-lg border border-dashed border-border px-5 py-8 text-center text-sm">
          <p className="font-medium">{t("مفيش خانات زيادة هنا")}</p>
          {SUCH_AS[current.record] && <p className="mt-1 text-muted-foreground">{t(SUCH_AS[current.record])}</p>}
        </div>
      )}
      <Button variant={current.fields.length ? "outline" : "default"} className={cn("h-11 px-4 md:h-10", current.fields.length > 0 && "bg-card")} onClick={() => edit()}><Plus className="size-4" aria-hidden />{tf("ضيف خانة على {record}", { record })}</Button>
      <Editor title={shown ? name(shown) : tf("خانة جديدة على {record}", { record })} open={open} onClose={() => setOpen(false)}>
        <FieldForm key={`${current.record}/${shown?.key ?? "new"}`} record={current.record} field={shown} types={types} onDone={() => setOpen(false)} />
      </Editor>
    </div>
  );
}

interface Draft { label: string; label_en: string; type: FieldType; options: string; required: boolean; sensitive: boolean; public: boolean; searchable: boolean; hidden: boolean }
const BLANK: Draft = { label: "", label_en: "", type: "text", options: "", required: false, sensitive: false, public: false, searchable: false, hidden: false };

function toDraft(f: EditorField): Draft {
  return { label: f.label ?? "", label_en: f.label_en ?? "", type: f.type, options: (f.options ?? []).map((o) => optionLabel(o)).join("\n"),
           required: !!f.required, sensitive: !!f.sensitive, public: !!f.public, searchable: !!f.searchable, hidden: !!f.hidden };
}

const listed = (type: FieldType) => type === "choice" || type === "multi_choice";

/** What PUT/POST take. An activity's choices that weren't touched aren't sent: they keep their
 * English names, which this form doesn't edit. */
function body(d: Draft, field?: EditorField) {
  const untouched = !!field && !field.own && d.options === toDraft(field).options;
  return { ...d, options: listed(d.type) && !untouched ? d.options.split("\n").map((o) => o.trim()).filter(Boolean) : undefined };
}

function FieldForm({ record, field, types, onDone }: { record: string; field?: EditorField; types: FieldType[]; onDone: () => void }) {
  const { t, tf } = useErpText();
  const { toast } = useToast();
  const qc = useQueryClient();
  const id = useId();
  const [d, setDraft] = useState<Draft>(field ? toDraft(field) : BLANK);
  const [problem, setProblem] = useState<"" | "label" | "options">("");
  const [sure, setSure] = useState(false);
  const set = (patch: Partial<Draft>) => { setDraft((old) => ({ ...old, ...patch })); setProblem(""); };
  const at = `/settings/fields/${record}`;
  const write = useMutation({
    mutationFn: (next: Draft | "remove"): Promise<unknown> => (next === "remove" ? api.del(`${at}/${field!.key}`) : field ? api.put(`${at}/${field.key}`, body(next, field)) : api.post(at, body(next))),
    onSuccess: (_, next) => {
      toast("success", next === "remove" && field!.own ? tf("«{name}» اتمسحت.", { name: field!.label || field!.key }) : t("اتحفظ"));
      void qc.invalidateQueries(); // every form and list that shows the record's fields
      onDone();
    },
  });
  const busy = write.isPending;
  const save = () => {
    const wrong = (!field || field.own) && !d.label.trim() ? "label" : listed(d.type) && !d.options.trim() ? "options" : "";
    setProblem(wrong);
    if (wrong) document.getElementById(`${id}-${wrong}`)?.focus(); else if (!busy) write.mutate(d);
  };
  const why = (key: "label" | "options", text: string) => problem === key && <p id={`${id}-${key}-why`} role="alert" className="mt-1.5 text-[13px] text-destructive-ink">{t(text)}</p>;

  return (
    <form noValidate className="space-y-4" onSubmit={(e) => { e.preventDefault(); save(); }}>
      <div>
        <label htmlFor={`${id}-label`} className="mb-1.5 block text-sm font-medium">{t("اسم الخانة")}</label>
        <input id={`${id}-label`} dir="auto" autoComplete="off" autoFocus={!field} maxLength={128} value={d.label} onChange={(e) => set({ label: e.target.value })} className={cn(FIELD, "h-11 md:h-10")}
          aria-invalid={problem === "label" || undefined} aria-describedby={problem === "label" ? `${id}-label-why` : undefined} />
        {why("label", "اكتب اسم الخانة.")}
      </div>
      <div>
        <label htmlFor={`${id}-en`} className="mb-1.5 block text-sm font-medium">{t("الاسم بالإنجليزي (اختياري)")}</label>
        <input id={`${id}-en`} dir="ltr" autoComplete="off" maxLength={128} value={d.label_en} onChange={(e) => set({ label_en: e.target.value })} className={cn(FIELD, "h-11 rtl:text-right md:h-10")} />
      </div>
      <div>
        <label htmlFor={`${id}-type`} className="mb-1.5 block text-sm font-medium">{t("بيتكتب فيها إيه")}</label>
        <select id={`${id}-type`} value={d.type} disabled={!!field} onChange={(e) => set({ type: e.target.value as FieldType })} aria-describedby={field ? `${id}-fixed` : undefined} className={cn(FIELD, "h-11 md:h-10")}>
          {(field ? [d.type] : types).map((k) => <option key={k} value={k}>{t(TYPES[k])}</option>)}
        </select>
        {field && <p id={`${id}-fixed`} className="mt-1.5 text-[13px] text-muted-foreground">{t("النوع مابيتغيّرش بعد ما الخانة تتضاف.")}</p>}
      </div>
      {listed(d.type) && (
        <div>
          <label htmlFor={`${id}-options`} className="mb-1.5 block text-sm font-medium">{t("الاختيارات، كل واحد في سطر")}</label>
          <Textarea id={`${id}-options`} dir="auto" rows={4} value={d.options} onChange={(e) => set({ options: e.target.value })} className={cn(FIELD, "min-h-24 py-2")}
            aria-invalid={problem === "options" || undefined} aria-describedby={problem === "options" ? `${id}-options-why` : undefined} />
          {why("options", "اكتب اختيار واحد على الأقل.")}
        </div>
      )}
      <div>
        <Tick label={t("لازم تتكتب")} checked={d.required} onChange={(required) => set({ required })} />
        <Tick label={t("البحث يلاقي بيها")} checked={d.searchable} onChange={(searchable) => set({ searchable })} />
        <Tick label={t("سرّية")} help={t("بتظهر •••• للي مالوش صلاحية البيانات السرية، ومابتتطبعش ولا بتنزل في Excel.")} checked={d.sensitive} disabled={!!field?.sensitive && !field.own}
          onChange={(sensitive) => set(sensitive ? { sensitive, public: false } : { sensitive })} />
        <Tick label={t("تظهر للعميل في الموقع")} help={d.sensitive ? t("الخانة السرّية مابتظهرش في الموقع.") : undefined} checked={d.public} disabled={d.sensitive} onChange={(shown) => set({ public: shown })} />
      </div>
      {write.isError && <p role="alert" className="text-[13px] text-destructive-ink">{(write.error as Error).message || t("ماتحفظش. جرّب تاني.")}</p>}
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" className="h-11 min-w-24 px-7 md:h-10 md:px-4" disabled={busy}>{t(busy ? "بنحفظ…" : "احفظ")}</Button>
        <Button type="button" variant="outline" className="h-11 bg-card px-6 md:h-10 md:px-4" onClick={onDone}>{t("إلغاء")}</Button>
        {field && (field.own ? (
          <Button type="button" variant="ghost" disabled={busy} className="ms-auto h-11 text-destructive-ink hover:text-destructive-ink md:h-10" onClick={() => (sure ? write.mutate("remove") : setSure(true))}>{t(sure ? "أيوه، امسحها" : "امسحها")}</Button>
        ) : (
          <Button type="button" variant="ghost" disabled={busy} className={cn("ms-auto h-11 md:h-10", !field.hidden && "text-destructive-ink hover:text-destructive-ink")} onClick={() => write.mutate({ ...d, hidden: !field.hidden })}>{t(field.hidden ? "اظهرها" : "اخفيها")}</Button>
        ))}
      </div>
      {sure && <p role="status" className="text-[13px] leading-relaxed text-muted-foreground">{t("هتختفي من كل الشاشات. اللي اتكتب فيها قبل كده بيفضل محفوظ.")}</p>}
      {field && !field.own && (
        <p className="text-[13px] leading-relaxed text-muted-foreground">
          {t("جاية مع نشاطك، فبتتخفي ومابتتمسحش.")}
          {field.changed && <>{" "}<button type="button" disabled={busy} onClick={() => write.mutate("remove")} className="text-primary underline underline-offset-3 max-md:inline-block max-md:py-2.5">{t("رجّعها زي ما كانت مع نشاطك")}</button></>}
        </p>
      )}
    </form>
  );
}
