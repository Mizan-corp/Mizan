/**
 * Settings › Stages (ERP-GAPS G3): the stages a record moves through come with the activity; the
 * owner renames them (Arabic and English), hides the ones that aren't required and chooses which
 * ones customers see on the site; a closed one (done, cancelled) they always see. The order and the
 * moves allowed stay the activity's.
 * /settings/stages.
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api";
import { Badge, Button, ConfirmDialog, Empty, ErrorBox, Input, Modal } from "@/components/ui";
import { Skeleton } from "@/components/kit/skeleton";
import { useTranslation } from "@/i18n";
import { dataLang } from "@app/lib/erpStrings";

type Kind = "open" | "active" | "waiting" | "done" | "cancelled";
export interface Stage {
  id: string; name: string; name_en: string | null; kind: Kind; public: number | null; notify: boolean;
  /** What customers read for it, when the activity words it for them. */
  customer_name?: string | null; customer_name_en?: string | null;
  required: boolean; hidden: boolean; changed: boolean;
  declared: { name: string; name_en: string | null; public: number | null };
}
interface StageRecord { record: string; label: string; label_en: string; stages: Stage[] }
interface Draft { name: string; name_en: string; hidden: boolean; customer_sees: boolean }

const S = {
  ar: {
    title: "المراحل", intro: "المراحل جاية مع نشاطك. تقدر تغيّر أسماءها، تخفي اللي مش أساسي، وتختار العميل يشوف إيه في الموقع.",
    rename: "تغيير الاسم", hide: "إخفاء", show: "إظهار", reset: "رجّعها زي النشاط", required: "أساسية", hidden: "مخفية",
    seen: "العميل يشوفها", notSeen: "مش ظاهرة للعميل", notify: "بنبلّغ العميل", was: "اسمها في النشاط:", theyRead: "العميل بيقراها: «{name}»", renameBoth: "العميل بيقرا للمرحلة دي كلام مكتوبله هو. لو غيّرت اسمها، هيقرا الاسم الجديد.",
    name: "الاسم", nameEn: "الاسم بالإنجليزي", customerSees: "العميل يشوف المرحلة دي في صفحة طلبه",
    customerHint: "لو مش ظاهرة، العميل يفضل شايف آخر مرحلة قبلها.", alwaysSeen: "العميل بيشوفها دايمًا، عشان يعرف إن الموضوع خلص أو اتلغى.", hideIt: "إخفاء المرحلة من الشاشات",
    requiredHint: "مرحلة أساسية في نشاطك: ماينفعش تتخفى.", hiddenHint: "الطلبات بتعدّيها، وماحدش يقدر ينقل طلب ليها.",
    save: "حفظ", cancel: "إلغاء", resetTitle: "رجوع لإعداد النشاط؟", resetBody: "الاسم والظهور يرجعوا زي ما نشاطك محددهم.",
    error: "تعذر تحميل المراحل.", none: "مفيش مراحل في نشاطك لسه",
    kinds: { open: "بداية", active: "شغّال", waiting: "مستني", done: "خلص", cancelled: "ملغي" },
  },
  en: {
    title: "Stages", intro: "They come with your activity. You can rename them, hide the ones that aren't required, and choose what customers see on the site.",
    rename: "Rename", hide: "Hide", show: "Show", reset: "Reset to the activity's", required: "Required", hidden: "Hidden",
    seen: "Customers see it", notSeen: "Not shown to customers", notify: "Customer is told", was: "Activity's name:", theyRead: "Customers read: “{name}”", renameBoth: "This stage is worded for customers separately. If you rename it, they read the new name.",
    name: "Name", nameEn: "English name", customerSees: "Customers see this stage on their order page",
    customerHint: "When it's not shown, customers keep seeing the last stage before it.", alwaysSeen: "Customers always see it, so they know it's done or cancelled.", hideIt: "Hide the stage from the screens",
    requiredHint: "A required stage of your activity: it can't be hidden.", hiddenHint: "Records skip it, and nobody can move a record to it.",
    save: "Save", cancel: "Cancel", resetTitle: "Back to the activity's setup?", resetBody: "Its names and visibility go back to what your activity defines.",
    error: "Could not load the stages.", none: "Your activity has no stages yet",
    kinds: { open: "Start", active: "In progress", waiting: "Waiting", done: "Done", cancelled: "Cancelled" },
  },
};

/** Customers always see a closed stage: it's how they learn how things ended (Wirya acceptance of #497). */
const closed = (st: Stage) => st.kind === "done" || st.kind === "cancelled";

/** What customers read for a stage they see, when it isn't the name the team reads. */
const forCustomers = (st: Stage, locale: "ar" | "en"): string => {
  const [team, theirs] = locale === "en" ? [st.name_en || st.name, st.customer_name_en || st.customer_name] : [st.name, st.customer_name];
  return st.public !== null && theirs && theirs !== team ? theirs : "";
};

const KIND_TONE: Record<Kind, "muted" | "brand" | "warning" | "success" | "danger"> = {
  open: "muted", active: "brand", waiting: "warning", done: "success", cancelled: "danger",
};

/** What PUT takes: the names only when they differ from the activity's, so a reset stays a reset. */
function body(st: Stage, d: Draft) {
  return {
    name: d.name.trim() === st.declared.name ? "" : d.name.trim(),
    name_en: d.name_en.trim() === (st.declared.name_en ?? "") ? "" : d.name_en.trim(),
    hidden: d.hidden,
    customer_sees: d.customer_sees === (st.declared.public !== null) ? null : d.customer_sees,
  };
}

const toDraft = (st: Stage): Draft => ({ name: st.name, name_en: st.name_en ?? "", hidden: st.hidden, customer_sees: st.public !== null });

export default function StagesSettings() {
  const { locale } = useTranslation();
  const t = S[locale];
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["settings-stages"], queryFn: () => api.get<{ records: StageRecord[] }>("/settings/stages") });
  const [record, setRecord] = useState("");
  const [editing, setEditing] = useState<{ stage: Stage; draft: Draft } | null>(null);
  const [confirm, setConfirm] = useState<Stage | null>(null);
  const [error, setError] = useState("");
  const records = q.data?.records ?? [];
  const current = records.find((r) => r.record === record) ?? records[0];

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["settings-stages"] });
    qc.invalidateQueries({ queryKey: ["site-orders"] });
  };
  const save = useMutation({
    mutationFn: ({ stage, draft }: { stage: Stage; draft: Draft }) =>
      api.put(`/settings/stages/${current!.record}/${stage.id}`, body(stage, draft)),
    onSuccess: () => { setEditing(null); setError(""); refresh(); },
    onError: (e) => setError(e instanceof ApiError ? e.message : String(e)),
  });
  const reset = useMutation({
    mutationFn: (st: Stage) => api.del(`/settings/stages/${current!.record}/${st.id}`),
    onSuccess: () => { setConfirm(null); refresh(); },
  });

  if (q.isPending) return <div className="space-y-3" aria-busy="true"><Skeleton className="h-10 w-1/3" /><Skeleton className="h-24 w-full" /></div>;
  if (q.isError) return <ErrorBox message={t.error} onRetry={() => q.refetch()} />;
  const name = (st: Stage) => (locale === "en" && st.name_en) || st.name;
  const d = editing?.draft;
  const set = (patch: Partial<Draft>) => editing && setEditing({ ...editing, draft: { ...editing.draft, ...patch } });

  return (
    <section dir={locale === "ar" ? "rtl" : "ltr"} lang={locale} className="max-w-[47.5rem] space-y-4 rounded-lg border border-border bg-card p-4 sm:p-5">
      <header className="min-w-0">
        <p className="max-w-2xl text-sm text-muted-foreground">{t.intro}</p>
      </header>
      {!current ? <Empty text={t.none} /> : (<>
        {records.length > 1 && (
          <div role="tablist" aria-label={t.title} className="flex flex-wrap gap-1.5">
            {records.map((r) => (
              <button key={r.record} type="button" role="tab" aria-selected={r.record === current.record} onClick={() => setRecord(r.record)}
                      className={"rounded-lg px-3 py-1.5 text-sm " + (r.record === current.record ? "bg-primary text-primary-foreground" : "bg-secondary hover:bg-accent")}>
                {locale === "en" ? r.label_en : r.label}
              </button>
            ))}
          </div>
        )}
        {records.length === 1 && <h2 className="text-base font-semibold">{locale === "en" ? current.label_en : current.label}</h2>}
        <ol className="divide-y divide-border rounded-xl border border-border">
          {current.stages.map((st, i) => (
            <li key={st.id} className={"flex flex-col gap-2 p-3 sm:flex-row sm:items-center sm:justify-between " + (st.hidden ? "opacity-60" : "")}>
              <div className="flex min-w-0 items-start gap-3">
                <span aria-hidden className="mt-0.5 grid size-6 shrink-0 place-items-center rounded-full bg-secondary text-xs font-semibold">{i + 1}</span>
                <div className="min-w-0">
                  <p className="font-semibold">{dataLang(locale, name(st)) ? <span lang="ar">{name(st)}</span> : name(st)}
                    {st.name !== st.declared.name && <span className="ms-2 text-xs font-normal text-muted-foreground">{t.was} {locale === "en" && st.declared.name_en ? st.declared.name_en : st.declared.name}</span>}
                  </p>
                  {forCustomers(st, locale) && <p className="text-xs text-muted-foreground">{t.theyRead.replace("{name}", forCustomers(st, locale))}</p>}
                  <div className="mt-1 flex flex-wrap gap-1">
                    <Badge tone={KIND_TONE[st.kind]}>{t.kinds[st.kind]}</Badge>
                    {st.required && <Badge>{t.required}</Badge>}
                    {st.hidden && <Badge tone="warning">{t.hidden}</Badge>}
                    <Badge tone={st.public !== null ? "success" : "muted"}>{st.public !== null ? t.seen : t.notSeen}</Badge>
                    {st.notify && <Badge tone="muted">{t.notify}</Badge>}
                  </div>
                </div>
              </div>
              <div className="flex shrink-0 flex-wrap gap-1.5">
                <Button size="sm" variant="outline" onClick={() => { setError(""); setEditing({ stage: st, draft: toDraft(st) }); }}>{t.rename}</Button>
                {!st.required && (
                  <Button size="sm" variant="outline" disabled={save.isPending}
                          onClick={() => save.mutate({ stage: st, draft: { ...toDraft(st), hidden: !st.hidden } })}>{st.hidden ? t.show : t.hide}</Button>
                )}
                {st.changed && <Button size="sm" variant="ghost" onClick={() => setConfirm(st)}>{t.reset}</Button>}
              </div>
            </li>
          ))}
        </ol>
      </>)}

      <Modal open={!!editing} onClose={() => setEditing(null)} title={editing ? `${t.rename}: ${name(editing.stage)}` : ""}>
        {d && editing && (
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); save.mutate({ stage: editing.stage, draft: d }); }}>
            <label className="block text-sm font-semibold">{t.name}
              <Input className="mt-1" required maxLength={64} value={d.name} onChange={(e) => set({ name: e.target.value })} />
            </label>
            <label className="block text-sm font-semibold">{t.nameEn}
              <Input className="mt-1" dir="ltr" maxLength={64} value={d.name_en} onChange={(e) => set({ name_en: e.target.value })} />
            </label>
            {forCustomers(editing.stage, locale) && <p className="text-xs text-muted-foreground">{t.renameBoth}</p>}
            <fieldset className="space-y-2 rounded-xl border border-border p-3">
              {closed(editing.stage) ? (
                <p className="flex items-start gap-2 text-sm">
                  <input type="checkbox" aria-labelledby="stage-sees" className="mt-0.5 size-4 accent-primary" checked disabled readOnly />
                  <span id="stage-sees">{t.customerSees}<span className="block text-xs text-muted-foreground">{t.alwaysSeen}</span></span>
                </p>
              ) : (
                <label className="flex items-start gap-2 text-sm">
                  <input type="checkbox" className="mt-0.5 size-4 accent-primary" checked={d.customer_sees} onChange={(e) => set({ customer_sees: e.target.checked })} />
                  <span>{t.customerSees}<span className="block text-xs text-muted-foreground">{t.customerHint}</span></span>
                </label>
              )}
              <label className="flex items-start gap-2 text-sm">
                <input type="checkbox" className="mt-0.5 size-4 accent-primary" checked={d.hidden} disabled={editing.stage.required}
                       onChange={(e) => set({ hidden: e.target.checked })} />
                <span>{t.hideIt}<span className="block text-xs text-muted-foreground">{editing.stage.required ? t.requiredHint : t.hiddenHint}</span></span>
              </label>
            </fieldset>
            {error && <p role="alert" className="text-sm text-destructive-ink">{error}</p>}
            <div className="flex gap-2 pt-1">
              <Button type="submit" disabled={save.isPending}>{t.save}</Button>
              <Button type="button" variant="ghost" onClick={() => setEditing(null)}>{t.cancel}</Button>
            </div>
          </form>
        )}
      </Modal>
      <ConfirmDialog open={!!confirm} onClose={() => setConfirm(null)} onConfirm={() => confirm && reset.mutate(confirm)}
                     title={t.resetTitle} message={t.resetBody} confirmLabel={t.reset} />
    </section>
  );
}
