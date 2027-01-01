import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/kit/button";
import { ErrorBox, Input, Modal, Spinner, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { cn } from "@/lib/utils";
import { HELP, LINE, PANEL, ROW } from "@app/framework/settings/SettingRow";
import { downloadFile } from "@app/lib/documents";
import { useErpText } from "@app/lib/erpStrings";
import "../marketplaceStrings";

/** What a part of the work that is off left: still there, or deleted with a copy to download. */
export interface LeftData {
  id: string; module: string; name: string; name_en: string; deleted: boolean;
  /** How many it holds, by kind. */
  records: { name: string; name_en: string; many: number }[];
  /** Its files go too, and the copy hasn't got them. */
  not_in_the_copy?: { ar: string; en: string } | null;
}

const PATH = "/modules/left", KEY = ["modules", "left"], DELETE_WORDS = ["delete", "مسح"];

/** On «بياناتك», only when something was left: deleting it. Turning a part off never does. */
export default function Left() {
  const { t, tf, named } = useErpText();
  const { data: left = [] } = useQuery({ queryKey: KEY, queryFn: () => api.get<LeftData[]>(PATH) });
  const { toast } = useToast();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [module, setModule] = useState("");
  const [typed, setTyped] = useState("");
  const there = left.filter((x) => !x.deleted), copies = left.filter((x) => x.deleted);
  const chosen = there.find((x) => x.module === module) ?? (there.length === 1 ? there[0] : undefined);
  const name = (x: LeftData) => named(x.name, x.name_en);
  const close = () => { setOpen(false); setModule(""); setTyped(""); remove.reset(); };
  const remove = useMutation({
    mutationFn: (x: LeftData) => api.post<LeftData[]>(`${PATH}/${x.module}/delete`, { confirm: typed }),
    onSuccess: (now, x) => {
      qc.setQueryData(KEY, now);
      close();
      toast("success", tf("اتمسحت بيانات «{name}»، ومعاك نسخة تنزّلها من هنا.", { name: name(x) }));
    },
  });
  if (!left.length) return null;
  const ready = !!chosen && DELETE_WORDS.includes(typed.trim().toLowerCase()) && !remove.isPending;
  return (
    <div className={cn(PANEL, LINE)}>
      <div className={cn(ROW, "flex flex-wrap items-center justify-between gap-x-6 gap-y-3")}>
        <div className="min-w-0 flex-1 basis-72">
          {there.map((x) => (
            <p key={x.id} className={HELP}>
              {tf("«{name}» مقفول، واللي اتسجّل فيه لسه موجود.", { name: name(x) })}
            </p>
          ))}
          {copies.map((x) => (
            <p key={x.id} className={HELP}>
              {tf("بيانات «{name}» اتمسحت.", { name: name(x) })}{" "}
              <Button variant="link" className="h-11 px-0 underline md:h-8" aria-label={tf("نزّل نسخة منها: «{name}»", { name: name(x) })}
                onClick={() => void downloadFile(`${PATH}/${x.id}/copy`, undefined, `${x.module}-data.json.gz`).catch(() => toast("error", t("النسخة مانزلتش. جرّب تاني.")))}>{t("نزّل نسخة منها")}</Button>
            </p>
          ))}
        </div>
        {there.length > 0 && <Button variant="outline" className="h-11 bg-card max-md:w-full md:h-10" onClick={() => setOpen(true)}>{t("امسحها…")}</Button>}
      </div>
      <Modal open={open} onClose={close} title={t("امسح بيانات جزء مقفول")}>
        <form className="flex flex-col gap-4 text-sm" onSubmit={(e) => { e.preventDefault(); if (ready) remove.mutate(chosen!); }}>
          {there.length > 1 ? (
            <fieldset className="flex flex-col gap-1">
              <legend className="mb-1 font-medium">{t("بيانات إيه؟")}</legend>
              {there.map((x) => (
                <label key={x.id} className="flex min-h-11 items-center gap-2.5"><input type="radio" name="left" className="size-4.5" checked={module === x.module} onChange={() => setModule(x.module)} />{name(x)}</label>
              ))}
            </fieldset>
          ) : null}
          {chosen && (
            <div className="space-y-1.5" aria-live="polite">
              <p>{tf("هيتمسح من «{name}»، ومش هيرجع لو شغّلته تاني:", { name: name(chosen) })}</p>
              <dl className="rounded-lg border border-border">
                {chosen.records.map((r) => (
                  <div key={r.name} className="flex justify-between gap-6 border-b border-border px-3 py-2 last:border-b-0"><dt>{named(r.name, r.name_en)}</dt><dd className="font-medium tabular-nums">{formatNumber(r.many)}</dd></div>
                ))}
              </dl>
            </div>
          )}
          <p className="text-muted-foreground">{t("قبل المسح بناخد نسخة تقدر تنزّلها من الصفحة دي. فواتير البيع والأصناف والعملاء والفلوس مابتتمسحش.")}</p>
          {chosen?.not_in_the_copy && <p className="font-medium">{named(chosen.not_in_the_copy.ar, chosen.not_in_the_copy.en)}</p>}
          <label className="flex flex-col gap-1.5">
            <span>{t("للتأكيد اكتب")} <strong className="rounded bg-secondary px-1.5">{named("مسح", "delete")}</strong></span>
            <Input dir="auto" autoComplete="off" value={typed} onChange={(e) => setTyped(e.target.value)} />
          </label>
          {remove.isError && <ErrorBox message={(remove.error as Error).message} />}
          <div className="flex gap-2">
            <Button type="submit" variant="destructive" className="h-11 md:h-10" disabled={!ready}>{remove.isPending ? <Spinner /> : named("امسح", "Delete")}</Button>
            <Button type="button" variant="outline" className="h-11 md:h-10" onClick={close}>{t("إلغاء")}</Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
