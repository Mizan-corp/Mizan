/**
 * Settings › Fields (ERP-GAPS G4): the fields a record's form shows beyond its built-in ones.
 * The activity's fields (from its variants) can be renamed, hidden and flagged; the workspace's
 * own can also be removed (values already saved stay on the records). /settings/fields.
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api";
import { Badge, Button, ConfirmDialog, Empty, ErrorBox, Input, Modal, Select } from "@/components/ui";
import { Textarea } from "@/components/kit/textarea";
import { Skeleton } from "@/components/kit/skeleton";
import { useTranslation } from "@/i18n";
import { optionLabel, type FieldDef, type FieldType } from "@app/lib/workspace";
import { dataLang } from "@app/lib/erpStrings";

interface EditorField extends FieldDef { own: boolean; changed: boolean }
interface EditorRecord { record: string; label: string; label_en: string; builtin: { key: string; label: string; label_en?: string | null }[]; fields: EditorField[] }
interface Draft { label: string; label_en: string; type: FieldType; options: string; required: boolean; sensitive: boolean; public: boolean; searchable: boolean; hidden: boolean }

const S = {
  ar: {
    title: "الحقول", intro: "حقول تضيفها لنماذج السجلات فوق الحقول الأساسية. حقول نشاطك تظهر هنا كمان: تقدر تغيّر اسمها أو تخفيها.",
    builtin: "الحقول الأساسية", none: "لا توجد حقول إضافية بعد", noneHint: "أضف حقلًا ليظهر في نموذج", add: "أضف حقلًا",
    edit: "تعديل", hide: "إخفاء", show: "إظهار", remove: "حذف", reset: "رجّعه زي النشاط", fromActivity: "من نشاطك", own: "من مساحة العمل",
    required: "مطلوب", sensitive: "حساس", public: "يظهر في الموقع", searchable: "للبحث", hidden: "مخفي",
    name: "اسم الحقل", nameEn: "الاسم بالإنجليزي", type: "النوع", options: "الاختيارات (اختيار في كل سطر)", save: "حفظ", cancel: "إلغاء",
    sensitiveHint: "يظهر •••• في القوائم والتصدير لمن ليس لديه صلاحية «رؤية البيانات الحساسة».",
    publicHint: "يمكن عرضه للعميل في الموقع (مثلاً موديل الجهاز في صفحة المتابعة).", typeFixed: "النوع لا يتغير بعد الإضافة.",
    removeTitle: "حذف الحقل؟", removeBody: "الحقل يختفي من النماذج. القيم المحفوظة على السجلات تفضل كما هي.",
    resetTitle: "رجوع لإعداد النشاط؟", resetBody: "الاسم والإعدادات ترجع كما يحددها نشاطك.", error: "تعذر تحميل الحقول.",
    types: { text: "نص قصير", long_text: "نص طويل", number: "رقم", money: "مبلغ", date: "تاريخ", bool: "نعم / لا", choice: "اختيار واحد",
             multi_choice: "اختيارات متعددة", reference: "ربط بسجل", structured: "بيانات منظمة" },
  },
  en: {
    title: "Fields", intro: "Fields you add to record forms on top of the built-in ones. Your activity's fields show here too: you can rename or hide them.",
    builtin: "Built-in fields", none: "No extra fields yet", noneHint: "Add a field to show it in the form of", add: "Add a field",
    edit: "Edit", hide: "Hide", show: "Show", remove: "Remove", reset: "Reset to the activity's", fromActivity: "From your activity", own: "Workspace",
    required: "Required", sensitive: "Sensitive", public: "On the site", searchable: "Searchable", hidden: "Hidden",
    name: "Field name", nameEn: "English name", type: "Type", options: "Choices (one per line)", save: "Save", cancel: "Cancel",
    sensitiveHint: "Shows •••• in lists and exports to anyone without the «See sensitive fields» permission.",
    publicHint: "May be shown to the customer on the site (e.g. the device model on the tracking page).", typeFixed: "The type can't change once added.",
    removeTitle: "Remove the field?", removeBody: "It leaves the forms. Values already saved on records stay as they are.",
    resetTitle: "Back to the activity's setup?", resetBody: "Its name and settings go back to what your activity defines.", error: "Could not load the fields.",
    types: { text: "Short text", long_text: "Long text", number: "Number", money: "Amount", date: "Date", bool: "Yes / no", choice: "One choice",
             multi_choice: "Several choices", reference: "Link to a record", structured: "Structured data" },
  },
};

const blank: Draft = { label: "", label_en: "", type: "text", options: "", required: false, sensitive: false, public: false, searchable: false, hidden: false };

function toDraft(f: EditorField): Draft {
  return { label: f.label ?? "", label_en: f.label_en ?? "", type: f.type, options: (f.options ?? []).map((o) => optionLabel(o)).join("\n"),
           required: !!f.required, sensitive: !!f.sensitive, public: !!f.public, searchable: !!f.searchable, hidden: !!f.hidden };
}

/** What PUT/POST take. An activity's choices that weren't touched aren't sent: they keep their
 * English names, which this form doesn't edit. */
function body(d: Draft, field?: EditorField) {
  const typed = d.type === "choice" || d.type === "multi_choice";
  const untouched = !!field && !field.own && d.options === toDraft(field).options;
  return { ...d, options: typed && !untouched ? d.options.split("\n").map((o) => o.trim()).filter(Boolean) : undefined };
}

export default function FieldsSettings() {
  const { locale } = useTranslation();
  const t = S[locale];
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["settings-fields"], queryFn: () => api.get<{ types: FieldType[]; records: EditorRecord[] }>("/settings/fields") });
  const [record, setRecord] = useState("");
  const [editing, setEditing] = useState<{ field: EditorField | null; draft: Draft } | null>(null);
  const [confirm, setConfirm] = useState<EditorField | null>(null);
  const [error, setError] = useState("");
  const records = q.data?.records ?? [];
  const current = records.find((r) => r.record === record) ?? records[0];

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["settings-fields"] });
    qc.invalidateQueries({ queryKey: ["record-form"] });
    qc.invalidateQueries({ queryKey: ["workspace-profile"] });
  };
  const save = useMutation({
    mutationFn: ({ field, draft }: { field: EditorField | null; draft: Draft }) => field
      ? api.put(`/settings/fields/${current!.record}/${field.key}`, body(draft, field))
      : api.post(`/settings/fields/${current!.record}`, body(draft)),
    onSuccess: () => { setEditing(null); setError(""); refresh(); },
    onError: (e) => setError(e instanceof ApiError ? e.message : String(e)),
  });
  const toggle = useMutation({
    mutationFn: (f: EditorField) => api.put(`/settings/fields/${current!.record}/${f.key}`, body({ ...toDraft(f), hidden: !f.hidden }, f)),
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: (f: EditorField) => api.del(`/settings/fields/${current!.record}/${f.key}`),
    onSuccess: () => { setConfirm(null); refresh(); },
  });

  if (q.isPending) return <div className="space-y-3" aria-busy="true"><Skeleton className="h-10 w-1/3" /><Skeleton className="h-24 w-full" /></div>;
  if (q.isError || !current) return <ErrorBox message={t.error} onRetry={() => q.refetch()} />;
  const name = (f: FieldDef) => (locale === "en" && f.label_en) || f.label || f.key;
  const d = editing?.draft;
  const set = (patch: Partial<Draft>) => editing && setEditing({ ...editing, draft: { ...editing.draft, ...patch } });

  return (
    <section dir={locale === "ar" ? "rtl" : "ltr"} lang={locale} className="space-y-4 rounded-2xl border border-border bg-card p-4 sm:p-5">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-xl font-bold">{t.title}</h2>
          <p className="mt-1 max-w-2xl text-sm text-muted-foreground">{t.intro}</p>
        </div>
        <Button onClick={() => { setError(""); setEditing({ field: null, draft: blank }); }}>{t.add}</Button>
      </header>
      <div role="tablist" aria-label={t.title} className="flex flex-wrap gap-1.5">
        {records.map((r) => (
          <button key={r.record} type="button" role="tab" aria-selected={r.record === current.record} onClick={() => setRecord(r.record)}
                  className={"rounded-lg px-3 py-1.5 text-sm " + (r.record === current.record ? "bg-primary text-primary-foreground" : "bg-secondary hover:bg-accent")}>
            {locale === "en" ? r.label_en : r.label} <span className="opacity-70">({r.fields.length})</span>
          </button>
        ))}
      </div>
      <p className="text-xs text-muted-foreground"><span className="font-semibold">{t.builtin}:</span> {((names) => <span lang={dataLang(locale, names)}>{names}</span>)(current.builtin.map((b) => (locale === "en" && b.label_en) || b.label).join(locale === "en" ? ", " : "، "))}</p>
      {current.fields.length === 0 ? <Empty text={t.none} hint={`${t.noneHint} «${locale === "en" ? current.label_en : current.label}».`} /> : (
        <ul className="divide-y divide-border rounded-xl border border-border">
          {current.fields.map((f) => (
            <li key={f.key} className={"flex flex-col gap-2 p-3 sm:flex-row sm:items-center sm:justify-between " + (f.hidden ? "opacity-60" : "")}>
              <div className="min-w-0">
                <p className="font-semibold">{dataLang(locale, name(f)) ? <span lang="ar">{name(f)}</span> : name(f)} <span className="text-xs font-normal text-muted-foreground">· {t.types[f.type]}</span></p>
                <div className="mt-1 flex flex-wrap gap-1">
                  <Badge tone={f.own ? "muted" : "brand"}>{f.own ? t.own : t.fromActivity}</Badge>
                  {f.required && <Badge tone="warning">{t.required}</Badge>}
                  {f.sensitive && <Badge tone="danger">{t.sensitive}</Badge>}
                  {f.public && <Badge tone="success">{t.public}</Badge>}
                  {f.searchable && <Badge>{t.searchable}</Badge>}
                  {f.hidden && <Badge>{t.hidden}</Badge>}
                </div>
              </div>
              <div className="flex shrink-0 flex-wrap gap-1.5">
                <Button size="sm" variant="outline" onClick={() => { setError(""); setEditing({ field: f, draft: toDraft(f) }); }}>{t.edit}</Button>
                <Button size="sm" variant="outline" disabled={toggle.isPending} onClick={() => toggle.mutate(f)}>{f.hidden ? t.show : t.hide}</Button>
                {(f.own || f.changed) && <Button size="sm" variant="ghost" onClick={() => setConfirm(f)}>{f.own ? t.remove : t.reset}</Button>}
              </div>
            </li>
          ))}
        </ul>
      )}

      <Modal open={!!editing} onClose={() => setEditing(null)} title={editing?.field ? `${t.edit}: ${name(editing.field)}` : t.add}>
        {d && (
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); save.mutate({ field: editing!.field, draft: d }); }}>
            <label className="block text-sm font-semibold">{t.name}
              <Input className="mt-1" required={!editing?.field || editing.field.own} maxLength={128} value={d.label} onChange={(e) => set({ label: e.target.value })} />
            </label>
            <label className="block text-sm font-semibold">{t.nameEn}
              <Input className="mt-1" dir="ltr" maxLength={128} value={d.label_en} onChange={(e) => set({ label_en: e.target.value })} />
            </label>
            <label className="block text-sm font-semibold">{t.type}
              <Select className="mt-1" value={d.type} disabled={!!editing?.field} onChange={(e) => set({ type: e.target.value as FieldType })}>
                {(editing?.field ? [d.type] : q.data!.types).map((k) => <option key={k} value={k}>{t.types[k]}</option>)}
              </Select>
              {editing?.field && <span className="mt-1 block text-xs font-normal text-muted-foreground">{t.typeFixed}</span>}
            </label>
            {(d.type === "choice" || d.type === "multi_choice") && (
              <label className="block text-sm font-semibold">{t.options}
                <Textarea className="mt-1" rows={4} value={d.options} onChange={(e) => set({ options: e.target.value })} />
              </label>
            )}
            <fieldset className="space-y-2 rounded-xl border border-border p-3">
              {(["required", "searchable", "sensitive", "public"] as const).map((flag) => (
                <label key={flag} className="flex items-start gap-2 text-sm">
                  <input type="checkbox" className="mt-0.5 size-4 accent-primary" checked={d[flag]}
                         disabled={(flag === "public" && d.sensitive) || (flag === "sensitive" && !!editing?.field?.sensitive && !editing.field.own)}
                         onChange={(e) => set(flag === "sensitive" && e.target.checked ? { sensitive: true, public: false } : { [flag]: e.target.checked } as Partial<Draft>)} />
                  <span>{t[flag]}{flag === "sensitive" && <span className="block text-xs text-muted-foreground">{t.sensitiveHint}</span>}
                    {flag === "public" && <span className="block text-xs text-muted-foreground">{t.publicHint}</span>}</span>
                </label>
              ))}
            </fieldset>
            {error && <p role="alert" className="text-sm text-destructive-ink">{error}</p>}
            <div className="flex gap-2 pt-1">
              <Button type="submit" disabled={save.isPending}>{t.save}</Button>
              <Button type="button" variant="ghost" onClick={() => setEditing(null)}>{t.cancel}</Button>
            </div>
          </form>
        )}
      </Modal>
      <ConfirmDialog open={!!confirm} onClose={() => setConfirm(null)} onConfirm={() => confirm && remove.mutate(confirm)}
                     title={confirm?.own ? t.removeTitle : t.resetTitle} message={confirm?.own ? t.removeBody : t.resetBody}
                     confirmLabel={confirm?.own ? t.remove : t.reset} />
    </section>
  );
}
