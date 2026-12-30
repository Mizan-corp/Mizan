/**
 * Settings › Stages (ERP-GAPS G3): the stages a record moves through come with the activity; the
 * owner renames them, hides the ones that aren't required and chooses which ones customers see on
 * the site; a closed one (done, cancelled) they always see. The order and the moves allowed stay
 * the activity's.
 */
import { useId, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { ErrorBox, useToast } from "@/components/ui";
import { Button } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { Editor } from "@app/framework/settings/Editor";
import { FIELD } from "@app/framework/settings/SettingRow";
import type { SettingsViewProps } from "@app/framework/settings/types";
import { useErpText } from "@app/lib/erpStrings";
import { type RecordName, RecordRow, RecordTabs, Tick } from "./records";

type Kind = "open" | "active" | "waiting" | "done" | "cancelled";
export interface Stage {
  id: string; name: string; name_en: string | null;
  /** What customers read for it, when the activity words it for them. */
  customer_name?: string | null; customer_name_en?: string | null;
  kind: Kind; public: number | null; notify: boolean;
  required: boolean; hidden: boolean; changed: boolean;
  declared: { name: string; name_en: string | null; public: number | null };
}
export interface StageRecord extends RecordName { stages: Stage[]; /** What a customer reads of them, in order. */ steps: { name: string; name_en: string | null }[] }

/** Customers always see a closed stage: it's how they learn how things ended (Wirya acceptance of #497). */
const closed = (st: Stage) => st.kind === "done" || st.kind === "cancelled";

/** What customers read for a stage they see, when it isn't the name the team reads. */
const forCustomers = (st: Stage, named: (ar: string, en?: string | null) => string) => {
  const theirs = named(st.customer_name || st.name, st.customer_name_en || st.name_en);
  return st.public !== null && theirs !== named(st.name, st.name_en) ? theirs : "";
};

export const useStageRecords = () => useQuery({ queryKey: ["settings-stages"], queryFn: () => api.get<{ records: StageRecord[] }>("/settings/stages") });

/** What customers read as their order or device moves on. */
export function CustomerSteps({ steps }: { steps: StageRecord["steps"] }) {
  const { named, lang } = useErpText();
  return (
    <ol className="flex flex-wrap gap-x-5 gap-y-2.5 text-sm">
      {steps.map((s, i) => (
        <li key={i} className="flex items-center gap-2">
          <span aria-hidden className="grid size-6 shrink-0 place-items-center rounded-full bg-secondary text-xs font-medium">{i + 1}</span>
          <span lang={lang(named(s.name, s.name_en))}>{named(s.name, s.name_en)}</span>
        </li>
      ))}
    </ol>
  );
}

export default function StagesSettings({ path }: Pick<SettingsViewProps, "path">) {
  const { t, tf, named } = useErpText();
  const q = useStageRecords();
  const [open, setOpen] = useState(false);
  // The last one opened stays drawn while the editor closes.
  const [shown, setShown] = useState<Stage>();

  if (q.isPending) return <div className="max-w-[47.5rem] space-y-4" role="status" aria-label={t("جاري التحميل")}><Skeleton className="h-10 w-64 max-w-full" /><Skeleton className="h-72 w-full rounded-lg" /></div>;
  if (q.isError) return <div className="max-w-[47.5rem]"><ErrorBox message={t("المراحل ماتحمّلتش.")} onRetry={() => q.refetch()} /></div>;
  const { records } = q.data;
  const current = records.find((r) => r.record === path) ?? records[0];
  if (!current) return <p className="max-w-[47.5rem] rounded-lg border border-dashed border-border px-5 py-8 text-center text-sm text-muted-foreground">{t("مفيش مراحل في نشاطك.")}</p>;
  const number = (st: Stage) => (st.kind === "cancelled" ? "×" : current.stages.filter((s) => s.kind !== "cancelled").indexOf(st) + 1);

  return (
    <div className="max-w-[47.5rem] space-y-5">
      <RecordTabs page="stages" records={records} current={current.record} />
      <div>
        <ol className="overflow-hidden rounded-lg border border-border bg-card">
          {current.stages.map((st) => (
            <RecordRow key={st.id} name={named(st.name, st.name_en)} off={st.hidden} onClick={() => { setShown(st); setOpen(true); }}
              mark={<span aria-hidden className={cn("grid size-7 shrink-0 place-items-center rounded-full bg-secondary text-[13px] font-medium", st.hidden && "text-muted-foreground")}>{number(st)}</span>}
              says={!st.hidden && forCustomers(st, named) ? tf("العميل بيقراها: «{name}»", { name: forCustomers(st, named) })
                : t(st.hidden ? "مخفية" : st.public !== null || closed(st) ? "العميل بيشوفها" : "للفريق بس")} />
          ))}
        </ol>
        <p className="mt-3 text-[13px] leading-relaxed text-muted-foreground">{t("المراحل جاية مع نشاطك. تقدر تغيّر اسمها أو تخفي اللي مش محتاجه.")}</p>
      </div>
      {current.steps.length > 0 && (
        <section aria-labelledby="customer-steps" className="rounded-lg border border-border bg-card px-4 py-4 sm:px-5">
          <h2 id="customer-steps" className="mb-3 text-base font-semibold">{t("اللي العميل بيشوفه")}</h2>
          <CustomerSteps steps={current.steps} />
        </section>
      )}
      <Editor title={shown ? named(shown.name, shown.name_en) : ""} open={open} onClose={() => setOpen(false)}>
        {shown && <StageForm key={`${current.record}/${shown.id}`} record={current.record} stage={shown} onDone={() => setOpen(false)} />}
      </Editor>
    </div>
  );
}

interface Draft { name: string; name_en: string; hidden: boolean; customer_sees: boolean }

/** What PUT takes: the names only when they differ from the activity's, so a reset stays a reset. */
function body(st: Stage, d: Draft) {
  return {
    name: d.name.trim() === st.declared.name ? "" : d.name.trim(),
    name_en: d.name_en.trim() === (st.declared.name_en ?? "") ? "" : d.name_en.trim(),
    hidden: d.hidden,
    customer_sees: d.customer_sees === (st.declared.public !== null) ? null : d.customer_sees,
  };
}

function StageForm({ record, stage, onDone }: { record: string; stage: Stage; onDone: () => void }) {
  const { t, tf, named } = useErpText();
  const { toast } = useToast();
  const qc = useQueryClient();
  const id = useId();
  const [d, setDraft] = useState<Draft>({ name: stage.name, name_en: stage.name_en ?? "", hidden: stage.hidden, customer_sees: stage.public !== null });
  const [nameless, setNameless] = useState(false);
  const set = (patch: Partial<Draft>) => { setDraft((old) => ({ ...old, ...patch })); setNameless(false); };
  const at = `/settings/stages/${record}/${stage.id}`;
  const write = useMutation({
    mutationFn: (next: Draft | "reset") => (next === "reset" ? api.del(at) : api.put(at, body(stage, next))),
    onSuccess: () => {
      toast("success", t("اتحفظ"));
      void qc.invalidateQueries(); // the orders, the tickets and the settings' first page all name them
      onDone();
    },
  });
  const busy = write.isPending;

  return (
    <form noValidate className="space-y-4" onSubmit={(e) => {
      e.preventDefault();
      if (!d.name.trim()) { setNameless(true); document.getElementById(`${id}-name`)?.focus(); } else if (!busy) write.mutate(d);
    }}>
      <div>
        <label htmlFor={`${id}-name`} className="mb-1.5 block text-sm font-medium">{t("اسمها")}</label>
        <input id={`${id}-name`} dir="auto" autoComplete="off" maxLength={64} value={d.name} onChange={(e) => set({ name: e.target.value })} className={cn(FIELD, "h-11 md:h-10")}
          aria-invalid={nameless || undefined} aria-describedby={nameless ? `${id}-why` : stage.name !== stage.declared.name ? `${id}-was` : undefined} />
        {nameless && <p id={`${id}-why`} role="alert" className="mt-1.5 text-[13px] text-destructive-ink">{t("اكتب اسم المرحلة.")}</p>}
        {!nameless && stage.name !== stage.declared.name && <p id={`${id}-was`} className="mt-1.5 text-[13px] text-muted-foreground">{tf("اسمها الأصلي «{name}»", { name: named(stage.declared.name, stage.declared.name_en) })}</p>}
      </div>
      <div>
        <label htmlFor={`${id}-en`} className="mb-1.5 block text-sm font-medium">{t("بالإنجليزي")}</label>
        <input id={`${id}-en`} dir="ltr" autoComplete="off" maxLength={64} value={d.name_en} onChange={(e) => set({ name_en: e.target.value })} className={cn(FIELD, "h-11 rtl:text-right md:h-10")} />
        {forCustomers(stage, named) && <p className="mt-1.5 text-[13px] text-muted-foreground">{t("العميل بيقرا للمرحلة دي كلام مكتوبله هو. لو غيّرت اسمها، هيقرا الاسم الجديد.")}</p>}
      </div>
      <Tick label={t("العميل يشوفها")} checked={closed(stage) || d.customer_sees} disabled={closed(stage)} onChange={(customer_sees) => set({ customer_sees })}
        help={t(closed(stage) ? "العميل بيشوفها دايمًا، عشان يعرف إن الموضوع خلص أو اتلغى." : "لو لأ، العميل بيفضل شايف المرحلة اللي قبلها.")} />
      {write.isError && <p role="alert" className="text-[13px] text-destructive-ink">{(write.error as Error).message || t("ماتحفظش. جرّب تاني.")}</p>}
      <div className="flex flex-wrap items-center gap-2">
        <Button type="submit" className="h-11 min-w-24 px-7 md:h-10 md:px-4" disabled={busy}>{t(busy ? "بنحفظ…" : "احفظ")}</Button>
        <Button type="button" variant="outline" className="h-11 bg-card px-6 md:h-10 md:px-4" onClick={onDone}>{t("إلغاء")}</Button>
        {!stage.required && (
          <Button type="button" variant="ghost" disabled={busy} className={cn("ms-auto h-11 md:h-10", !stage.hidden && "text-destructive-ink hover:text-destructive-ink")}
            onClick={() => write.mutate({ ...d, name: d.name.trim() || stage.name, hidden: !stage.hidden })}>{t(stage.hidden ? "اظهرها" : "اخفيها")}</Button>
        )}
      </div>
      <p className="text-[13px] leading-relaxed text-muted-foreground">
        {t(stage.required ? "مرحلة أساسية، فماينفعش تتخفي." : stage.hidden ? "محدش يقدر ينقل حاجة ليها وهي مخفية." : "لو خفيتها، الشغل بيعدّيها ومحدش يقدر ينقل حاجة ليها.")}
        {stage.changed && <>{" "}<button type="button" disabled={busy} onClick={() => write.mutate("reset")} className="text-primary underline underline-offset-3 max-md:inline-block max-md:py-2.5">{t("رجّعها زي ما كانت مع نشاطك")}</button></>}
      </p>
    </form>
  );
}
