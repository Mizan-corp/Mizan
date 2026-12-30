import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Pencil, Plus } from "lucide-react";
import { useEffect, useId, useState } from "react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { Switch } from "@/components/kit/switch";
import { ErrorBox, useToast } from "@/components/ui";
import { Editor } from "@app/framework/settings/Editor";
import { FIELD, SWITCH } from "@app/framework/settings/SettingRow";
import { AmountInput } from "@app/components/AmountInput";
import { amountProblem } from "@app/lib/amount";
import { useErpText } from "@app/lib/erpStrings";
import { moneyIn, useCurrency } from "@app/lib/currency";
import { createDeliveryClient, EMPTY_ZONE, type CountryProfile, type DeliveryZone, type ZoneDraft, zoneDraft, zoneProblem } from "@app/platform/site/simple/deliveryModel";
import { syncUILang } from "@app/platform/site/studio/uiStrings";
import { API_BASE } from "../api";
import "./strings";

const client = createDeliveryClient({ baseUrl: API_BASE });

/** «بيوصل في 1–2 أيام»: how long an area takes, "" when it isn't said. */
function useArrives() {
  const { t, tf } = useErpText();
  return ({ days_min, days_max }: DeliveryZone) => {
    const from = days_min ?? days_max, to = days_max ?? days_min;
    if (from == null || to == null) return "";
    if (to === 0) return t("بيوصل في نفس اليوم");
    if (from === to && to <= 2) return t(to === 1 ? "بيوصل في يوم" : "بيوصل في يومين");
    const days = from === to ? String(to) : `\u2066${from}–${to}\u2069`;
    return tf(to <= 10 ? "بيوصل في {days} أيام" : "بيوصل في {days} يوم", { days });
  };
}

/** Where the shop delivers: what each area costs and how long it takes, in the order customers see them. */
export default function Zones() {
  const { t, tf, en } = useErpText();
  const cur = useCurrency();
  const arrives = useArrives();
  // What is wrong with an area is said by the Studio's own check, in the Studio's language.
  useEffect(() => syncUILang(en ? "en" : "ar"), [en]);
  const list = useQuery({ queryKey: ["website", "delivery"], queryFn: () => client.get() });
  const [open, setOpen] = useState(false);
  // The last one opened stays drawn while the editor closes.
  const [shown, setShown] = useState<{ zone?: DeliveryZone }>({});
  const edit = (zone?: DeliveryZone) => { setShown({ zone }); setOpen(true); };

  if (list.isPending) return <div role="status" aria-label={t("جاري التحميل")}><Skeleton className="h-36 w-full rounded-lg" /></div>;
  if (list.isError) return <ErrorBox message={t("مناطق التوصيل ماتحمّلتش.")} onRetry={() => list.refetch()} />;
  const { zones } = list.data;
  const price = (value: string) => moneyIn(value, cur).replace(/\.00(?= |$)/, "");
  const named = (z: DeliveryZone) => (en && z.name_en) || z.name;

  return (
    <div>
      {zones.length > 0 ? (
        <ul className="overflow-hidden rounded-lg border border-border bg-card">
          {zones.map((z) => (
            <li key={z.id} className="border-t border-border first:border-t-0">
              <button type="button" onClick={() => edit(z)}
                className="flex min-h-15 w-full items-center gap-4 px-4 py-3 text-start text-sm transition-colors hover:bg-secondary/40 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring sm:px-5">
                <span className="min-w-0 flex-1">
                  <bdi className={cn("block font-medium", !z.active && "text-muted-foreground")}>{named(z)}</bdi>
                  <span className="block text-[13px] leading-relaxed text-muted-foreground">
                    {z.active ? [arrives(z), Number(z.fee) > 0 && z.free_above && tf("مجاني من {above}", { above: price(z.free_above) })].filter(Boolean).join(" · ")
                      : t("مقفولة، مابتظهرش للعميل")}
                  </span>
                </span>
                <span className={cn("shrink-0 font-medium", !z.active && "text-muted-foreground")}>{Number(z.fee) > 0 ? price(z.fee) : t("مجاني")}</span>
                <Pencil className="size-4 shrink-0 text-muted-foreground" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="rounded-lg border border-dashed border-border px-5 py-8 text-center text-sm text-muted-foreground">{t("لسه مفيش مناطق. من غيرها العميل بيطلب، وبتتفقوا على التوصيل بعدها.")}</p>
      )}
      <Button variant={zones.length ? "outline" : "default"} className={cn("mt-3.5 h-11 px-4 md:h-10", zones.length > 0 && "bg-card")} onClick={() => edit()}><Plus className="size-4" aria-hidden />{t("ضيف منطقة")}</Button>
      <Editor title={shown.zone ? named(shown.zone) : t("منطقة جديدة")} open={open} onClose={() => setOpen(false)}>
        <ZoneForm key={shown.zone?.id ?? "new"} zone={shown.zone} ids={zones.map((z) => z.id)} onDone={() => setOpen(false)} />
      </Editor>
    </div>
  );
}

function ZoneForm({ zone, ids, onDone }: { zone?: DeliveryZone; ids: string[]; onDone: () => void }) {
  const { t, tf, en } = useErpText();
  const { toast } = useToast();
  const qc = useQueryClient();
  const id = useId();
  const [form, setForm] = useState<ZoneDraft>(zone ? zoneDraft(zone) : EMPTY_ZONE);
  const [problem, setProblem] = useState("");
  const [sure, setSure] = useState(false);
  const country: CountryProfile | undefined = useQuery({ queryKey: ["settings", "country"], queryFn: () => client.country(), staleTime: Infinity }).data;
  const change = (next: Partial<ZoneDraft>) => { setForm((old) => ({ ...old, ...next })); setProblem(""); };

  const write = useMutation({
    mutationFn: (todo: ZoneDraft | "delete" | -1 | 1) => {
      if (typeof todo === "object") return zone ? client.updateZone(zone.id, todo) : client.addZone(todo);
      if (todo === "delete") return client.deleteZone(zone!.id);
      const next = ids.filter((x) => x !== zone!.id);
      next.splice(ids.indexOf(zone!.id) + todo, 0, zone!.id);
      return client.orderZones(next);
    },
    onSuccess: (view, todo) => {
      qc.setQueryData(["website", "delivery"], view);
      void qc.invalidateQueries(); // the preview, the settings' first page and the site's own screens count them
      if (typeof todo === "number") return;
      toast("success", todo === "delete" ? tf("«{name}» اتمسحت.", { name: zone!.name }) : t("اتحفظ"));
      onDone();
    },
  });
  // A governorate names the area, unless the shop wrote a name of its own.
  const pickRegion = (region: string) => {
    const was = country?.regions.find((r) => r.id === form.region), now = country?.regions.find((r) => r.id === region);
    const fill = (name: string, before?: string, next?: string) => (!name.trim() || name === before ? next ?? "" : name);
    change({ region, name: fill(form.name, was?.ar, now?.ar), name_en: fill(form.name_en, was?.en, now?.en) });
  };
  const field = (key: "name" | "name_en" | "days_min" | "days_max", label: string, more: React.ComponentProps<"input"> = {}) => (
    <div>
      <label htmlFor={`${id}-${key}`} className="mb-1.5 block text-sm font-medium">{label}</label>
      <input id={`${id}-${key}`} autoComplete="off" value={form[key] ?? ""} onChange={(e) => change({ [key]: e.target.value })}
        className={cn(FIELD, "h-11 md:h-10", more.dir === "ltr" && "rtl:text-right")} aria-describedby={problem ? `${id}-problem` : undefined} {...more} />
    </div>
  );
  // An amount that can't be read is said under its own box as it is typed.
  const unread = (["fee", "free_above"] as const).find((key) => amountProblem(form[key], { positive: key === "free_above" }));
  const amount = (key: "fee" | "free_above", label: string) => (
    <div>
      <label htmlFor={`${id}-${key}`} className="mb-1.5 block text-sm font-medium">{label}</label>
      <AmountInput id={`${id}-${key}`} autoComplete="off" dir="ltr" positive={key === "free_above"} value={form[key]} onChange={(typed) => change({ [key]: typed })}
        className={cn(FIELD, "h-11 md:h-10 rtl:text-right")} aria-describedby={problem ? `${id}-problem` : undefined} />
    </div>
  );
  const at = zone ? ids.indexOf(zone.id) : -1;

  return (
    <form noValidate className="space-y-4" onSubmit={(e) => {
      e.preventDefault();
      if (unread) { document.getElementById(`${id}-${unread}`)?.focus(); return; }
      const wrong = zoneProblem(form);
      if (wrong) { setProblem(wrong); if (!form.name.trim()) document.getElementById(`${id}-name`)?.focus(); } else if (!write.isPending) write.mutate(form);
    }}>
      {!!country?.regions.length && (
        <div>
          <label htmlFor={`${id}-region`} className="mb-1.5 block text-sm font-medium">{country.regions_label[en ? "en" : "ar"]}</label>
          <select id={`${id}-region`} value={form.region ?? ""} onChange={(e) => pickRegion(e.target.value)} className={cn(FIELD, "h-11 md:h-10")}>
            <option value="">{t("منطقة من عندك")}</option>
            {country.regions.map((r) => <option key={r.id} value={r.id}>{r[en ? "en" : "ar"]}</option>)}
          </select>
        </div>
      )}
      {field("name", t("اسم المنطقة"), { maxLength: 128, dir: "auto" })}
      {field("name_en", t("الاسم بالإنجليزي (اختياري)"), { maxLength: 128, dir: "ltr" })}
      <div className="grid grid-cols-2 gap-3">
        {amount("fee", t("مصاريف التوصيل"))}
        {amount("free_above", t("مجاني من (اختياري)"))}
        {field("days_min", t("بيوصل في (أيام)"), { dir: "ltr", inputMode: "numeric" })}
        {field("days_max", t("لحد (أيام)"), { dir: "ltr", inputMode: "numeric" })}
      </div>
      <div className="flex items-center justify-between gap-6 text-sm">
        <label htmlFor={`${id}-active`} className="font-medium">{t("العميل يقدر يختارها")}</label>
        <Switch id={`${id}-active`} checked={form.active} onCheckedChange={(active) => change({ active })} className={SWITCH} />
      </div>
      {zone && ids.length > 1 && (
        <div role="group" aria-labelledby={`${id}-place`} className="flex items-center justify-between gap-3 text-sm">
          <span id={`${id}-place`} className="font-medium">{t("ترتيبها عند العميل")} <span className="font-normal text-muted-foreground">{tf("{n} من {all}", { n: at + 1, all: ids.length })}</span></span>
          <span className="flex gap-2">
            <Button type="button" variant="outline" className="h-11 bg-card md:h-9" disabled={at === 0 || write.isPending} onClick={() => write.mutate(-1)}><ArrowUp className="size-4" aria-hidden />{t("لفوق")}</Button>
            <Button type="button" variant="outline" className="h-11 bg-card md:h-9" disabled={at === ids.length - 1 || write.isPending} onClick={() => write.mutate(1)}><ArrowDown className="size-4" aria-hidden />{t("لتحت")}</Button>
          </span>
        </div>
      )}
      {(problem || write.isError) && <p id={`${id}-problem`} role="alert" className="text-[13px] text-destructive-ink">{problem || (write.error as Error).message || t("ماتحفظش. جرّب تاني.")}</p>}
      <div className="flex flex-wrap items-center gap-2 pt-1">
        <Button type="submit" className="h-11 min-w-24 px-7 md:h-10 md:px-4" disabled={write.isPending}>{t(write.isPending ? "بنحفظ…" : "احفظ")}</Button>
        <Button type="button" variant="outline" className="h-11 bg-card px-6 md:h-10 md:px-4" onClick={onDone}>{t("إلغاء")}</Button>
        {zone && <Button type="button" variant="ghost" className="ms-auto h-11 text-destructive-ink hover:text-destructive-ink md:h-10" disabled={write.isPending} onClick={() => (sure ? write.mutate("delete") : setSure(true))}>{t(sure ? "أيوه، امسحها" : "امسحها")}</Button>}
      </div>
      {sure && <p role="status" className="text-[13px] text-muted-foreground">{t("الطلبات اللي اتعملت عليها بتفضل زي ما هي.")}</p>}
    </form>
  );
}
