/**
 * Turning a module off (ADR-006 D2): what goes with it and what happens to the data. A general module's data
 * is never deleted (`data_kept_always`), so that is a plain yes. Where some can be deleted, the owner chooses to
 * keep it hidden (reinstalling restores it) or to delete it now after an export, and types the word.
 */
import { Suspense, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { AlertTriangle } from "lucide-react";
import { api } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { Button, ErrorBox, Input, Modal, Spinner } from "@/components/ui";
import { Skeleton } from "@/components/kit/skeleton";
import { moduleDefinitions } from "@app/framework/registry";
import { useErpText } from "@app/lib/erpStrings";
import "../marketplaceStrings";

interface Preview {
  module: string;
  removed: { id: string; name: string; name_en?: string | null }[];
  roles: { name: string; name_en: string | null }[];
  data_kept_always: string[];
  /** Of those that go, the ones the shop's activity is built on: none goes. */
  blocked_by: { id: string; name: string; name_en?: string | null }[];
  /** What is unfinished in them, each in both languages; `{at}` in it is its `at`. */
  open_work?: { module: string; text: string; text_en: string; at: string }[];
}

const DELETE_WORDS = ["delete", "مسح"];

export function UninstallDialog({ module, onClose, onDone }: {
  module: { id: string; name: string; name_en?: string | null } | null;
  onClose: () => void;
  onDone: (message: string) => void;
}) {
  const { t, tf, named } = useErpText();
  const [mode, setMode] = useState<"keep" | "delete">("keep");
  const [typed, setTyped] = useState("");
  const preview = useQuery({
    queryKey: ["uninstall-preview", module?.id],
    queryFn: () => api.get<Preview>(`/modules/${module!.id}/uninstall-preview`),
    enabled: !!module,
    retry: false,
  });
  const remove = useMutation({
    mutationFn: (sent: { confirm: string; data: "keep" | "delete" }) => api.post<{ removed: string[]; mode: "keep" | "delete" }>(`/modules/${module!.id}/uninstall`, sent),
    onSuccess: (r) => {
      setTyped(""); setMode("keep");
      onDone(t(r.mode === "delete" ? "اتشالت الوحدة واتمسحت بياناتها، ومعاك نسخة تقدر تنزّلها."
        : r.removed.length > 1 ? "الوحدات وقفت، وبياناتها محفوظة." : "الوحدة وقفت، وبياناتها محفوظة."));
    },
  });
  const p = preview.data;
  const blocked = !!p?.blocked_by.length;
  const ends = p?.removed.filter((m) => !p.data_kept_always.includes(m.id)) ?? [];  // whose data can be deleted
  const stays = p?.removed.filter((m) => p.data_kept_always.includes(m.id)) ?? [];
  const several = (p?.removed.length ?? 0) > 1;
  const ready = !!p && !blocked && (!ends.length || DELETE_WORDS.includes(typed.trim().toLowerCase()));
  const names = (list: { name: string; name_en?: string | null }[]) => list.map((m) => named(m.name, m.name_en)).join(t("، "));

  return (
    <Modal open={!!module} onClose={onClose} title={tf(ends.length ? "إزالة وحدة «{name}»" : "إيقاف وحدة «{name}»", { name: module ? named(module.name, module.name_en) : "" })}>
      {preview.isLoading ? (
        <div className="flex flex-col gap-2" aria-busy="true">{[1, 2, 3].map((i) => <Skeleton key={i} className="h-8 w-full" />)}</div>
      ) : preview.isError ? (
        <ErrorBox message={(preview.error as Error).message} />
      ) : p ? (
        <form className="flex flex-col gap-4 text-sm" onSubmit={(e) => { e.preventDefault(); if (ready) remove.mutate({ confirm: typed, data: ends.length ? mode : "keep" }); }}>
          {blocked ? (
            <ErrorBox message={p.blocked_by.some((m) => m.id === module?.id) ? t("مينفعش توقّفها، لأن نشاط المنشأة بيعتمد عليها.")
              : tf("مينفعش توقّفها، لأن «{names}» هتقف معاها، ونشاط المنشأة بيعتمد عليها.", { names: names(p.blocked_by) })} />
          ) : (
            <>
              {!!p.open_work?.length && (
                <div role="alert" className="flex gap-2 rounded-lg border border-warning/40 bg-warning/5 p-3">
                  <AlertTriangle size={18} className="mt-0.5 shrink-0 text-warning-ink" aria-hidden />
                  <div className="flex min-w-0 flex-col gap-1">
                    <p>{t("فيه حاجة لسه ما خلصتش:")}</p>
                    <ul className="flex max-h-40 list-disc flex-col gap-1 overflow-y-auto ps-5">
                      {p.open_work.map((w, i) => <li key={i} className="font-semibold">{named(w.text, w.text_en).replace("{at}", dateTime(w.at))}</li>)}
                    </ul>
                  </div>
                </div>
              )}
              {moduleDefinitions.map(({ id, openWork: Here }) => Here && p.removed.some((m) => m.id === id)
                ? <Suspense key={id} fallback={null}><Here /></Suspense> : null)}
              {several && (
                <div className="flex gap-2 rounded-lg border border-warning/40 bg-warning/5 p-3">
                  <AlertTriangle size={18} className="mt-0.5 shrink-0 text-warning-ink" aria-hidden />
                  <div className="flex flex-col gap-1">
                    <p>{t(ends.length ? "هتتشال معاها كمان، لأنها بتعتمد عليها:" : "هتقف معاها كمان، لأنها بتعتمد عليها:")}</p>
                    <ul className="flex list-disc flex-col gap-1 ps-5">
                      {p.removed.slice(1).map((m) => <li key={m.id} className="font-semibold">{named(m.name, m.name_en)}</li>)}
                    </ul>
                  </div>
                </div>
              )}
              {ends.length === 0 ? (
                <p>{t(several
                  ? "مفيش بيانات هتتمسح. كل اللي سجّلته بيفضل محفوظ، ولو شغّلت أي وحدة منهم تاني هتلاقي بياناتها زي ما هي."
                  : "مفيش بيانات هتتمسح. كل اللي سجّلته بيفضل محفوظ، ولو شغّلت الوحدة تاني هتلاقيه زي ما هو.")}</p>
              ) : (
                <>
                  {stays.length > 0 && <p>{tf("بيانات {names} بتفضل محفوظة ومش بتتمسح.", { names: names(stays) })}</p>}
                  <fieldset className="flex flex-col gap-2">
                    <legend className="mb-1 font-medium">{tf("نعمل إيه في بيانات {names}؟", { names: names(ends) })}</legend>
                    <label className="flex items-start gap-2 rounded-lg border border-line p-2.5">
                      <input type="radio" name="data" checked={mode === "keep"} onChange={() => setMode("keep")} className="mt-1" />
                      <span><strong>{t("خلّيها محفوظة ومخفية")}</strong><br />
                        {t("وترجع زي ما كانت لو شغّلت الوحدة تاني.")}</span>
                    </label>
                    <label className="flex items-start gap-2 rounded-lg border border-line p-2.5">
                      <input type="radio" name="data" checked={mode === "delete"} onChange={() => setMode("delete")} className="mt-1" />
                      <span><strong>{t("امسحها دلوقتي")}</strong><br />
                        {t("بعد ما ناخد نسخة، تنزّلها من عند اسم الوحدة هنا.")}</span>
                    </label>
                  </fieldset>
                </>
              )}
              {p.roles.length > 0 && <p className="text-muted-foreground">{tf("الأدوار دي مش هتشوفها: {names}", { names: names(p.roles) })}</p>}
              {ends.length > 0 && (
                <label className="flex flex-col gap-1">
                  <span>{t("للتأكيد اكتب")} <strong className="rounded bg-secondary px-1.5">{named("مسح", "delete")}</strong></span>
                  <Input dir="auto" autoComplete="off" value={typed} onChange={(e) => setTyped(e.target.value)} />
                </label>
              )}
            </>
          )}
          {remove.isError && <ErrorBox message={(remove.error as Error).message} />}
          <div className="flex gap-2">
            <Button type="submit" variant={ends.length ? "danger" : "default"} disabled={!ready || remove.isPending}>
              {remove.isPending ? <Spinner /> : t(ends.length ? (several ? "إزالة الوحدات" : "إزالة الوحدة") : several ? "وقّف الوحدات" : "وقّف الوحدة")}
            </Button>
            <Button type="button" variant="outline" onClick={onClose}>{t("إلغاء")}</Button>
          </div>
        </form>
      ) : null}
    </Modal>
  );
}
