import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useHref } from "react-router-dom";
import { Plus } from "lucide-react";
import { Badge, Button, ErrorBox, Spinner, useToast } from "@/components/ui";
import { cn } from "@/lib/utils";
import { StillNeeded } from "@app/components/AmountInput";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import { onPaper, onScreen } from "../ordersApi";
import { type How, keys, type Menu, setupApi, type Station } from "../setupApi";
import { Panel, type PanelProps, TextField, Tick } from "./setupParts";

const HOWS: { id: How; name: string; why?: string }[] = [
  { id: "screen", name: "على شاشة", why: "تابلت أو شاشة مفتوحة قدام اللي بيجهز" },
  { id: "paper", name: "ورقة من الطابعة", why: "ورقة لكل طلب" },
  { id: "both", name: "شاشة وورقة" },
  { id: "none", name: "مش محتاج", why: "اللي بياخد الطلب هو اللي بيجهزه" },
];
/** The branch's first station before anyone saves it: the server has no row yet. */
export const FIRST = "main";
export const withFirst = (stations: Station[], name: string): Station[] => (stations.some((s) => s.main) ? stations : [{ id: FIRST, name, how: null, main: true, sections: [] }, ...stations]);

export function StationsTab({ stations, menu, more, picked, onPick }: {
  stations: Station[]; menu: Menu;
  /** More than one place is a feature of its own. */
  more: boolean; picked: string | null; onPick: (id: string) => void;
}) {
  const { t, named } = useErpText();
  const makes = (s: Station) => {
    if (s.main) return t(stations.length === 1 ? "كل المنيو" : "كل اللي مش في مكان تاني");
    return menu.sections.filter((x) => s.sections.includes(x.id)).map((x) => named(x.name, x.name_en)).join(t("، ")) || t("لسه ما اخترتش أقسامه");
  };
  return (
    <>
      <ul className="divide-y divide-border">
        {stations.map((s) => {
          const how = HOWS.find((h) => h.id === s.how);
          return (
            <li key={s.id}>
              <button type="button" aria-pressed={picked === s.id} onClick={() => onPick(s.id)}
                      className={cn("flex min-h-20 w-full items-center gap-4 px-4 py-3 text-start outline-none hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-inset focus-visible:ring-ring/40", picked === s.id && "bg-primary/8")}>
                <span className="min-w-0 flex-1"><strong className="block text-lg font-semibold"><bdi>{s.name}</bdi></strong><span className="block text-sm text-muted-foreground">{makes(s)}</span></span>
                {how ? <span className="shrink-0 text-sm">{t(how.name)}</span> : <Badge tone="warning">{t("لسه ما اخترتش")}</Badge>}
              </button>
            </li>
          );
        })}
      </ul>
      {more && (
        <div className="flex items-center gap-4 border-t border-border p-4 max-sm:flex-col max-sm:items-stretch">
          <p className="flex-1"><strong className="block font-semibold">{t("في مكان تاني بيجهز طلبات؟")}</strong><span className="block text-sm text-muted-foreground">{t("زي البار أو الفرن. كل قسم في المنيو يروح لمكانه.")}</span></p>
          <Button type="button" variant="outline" className="h-11" onClick={() => onPick("new")}><Plus className="size-4" />{t("ضيف مكان")}</Button>
        </div>
      )}
    </>
  );
}

/** A page that has to be open on the device in the kitchen, once its station is saved. */
function OpenThere({ title, note, path }: { title: string; note: string; path: string }) {
  const { t } = useErpText();
  const { toast } = useToast();
  const { tenantTo } = useTenantNav();
  const url = window.location.origin + useHref(tenantTo(path));
  return (
    <div className="flex flex-col gap-2 rounded-lg bg-muted p-3">
      <p><strong className="block font-semibold">{title}</strong>
        <span className="block text-sm text-muted-foreground">{note}</span></p>
      <bdi dir="ltr" className="text-sm font-medium break-all">{url}</bdi>
      {navigator.clipboard && <Button type="button" variant="outline" className="h-11 bg-card" onClick={() => void navigator.clipboard.writeText(url).then(() => toast("success", t("اللينك اتنسخ")), () => toast("error", t("ما اتنسخش. انسخه بإيدك.")))}>{t("انسخ اللينك")}</Button>}
    </div>
  );
}

export function StationPanel({ station, stations, menu, branch, onDirty, onClose }: PanelProps & { station: Station | null; stations: Station[]; menu: Menu; branch: string }) {
  const { t, tf, named } = useErpText();
  const { toast } = useToast();
  const qc = useQueryClient();
  const main = stations.find((s) => s.main)!;
  const [name, setName] = useState(station?.name ?? "");
  const [how, setHow] = useState<How | null>(station?.how ?? null);
  const [sections, setSections] = useState<string[]>(station?.sections ?? []);
  const [changed, setChanged] = useState(false);
  useEffect(() => { onDirty(changed); return () => onDirty(false); }, [changed, onDirty]);
  const done = (out: { stations: Station[] }, said: string) => {
    qc.setQueryData(keys.stations(branch), out);
    void qc.invalidateQueries({ queryKey: keys.menu(branch) });
    toast("success", said);
    onDirty(false);
    onClose();
  };
  const save = useMutation({
    mutationFn: () => {
      const body = { name: name.trim(), how: how!, sections };
      if (!station) return setupApi.addStation(branch, { ...body, main_name: main.name });
      return station.main ? setupApi.saveMain(branch, body.name, body.how) : setupApi.saveStation(station.id, body);
    },
    onSuccess: (out) => done(out, tf("«{name}» اتحفظ", { name: name.trim() })),
  });
  const remove = useMutation({
    mutationFn: () => setupApi.removeStation(station!.id),
    onSuccess: (out) => done(out, tf("«{name}» اتشال، وأقسامه رجعت {main}", { name: station!.name, main: main.name })),
  });
  const failed = save.error ?? remove.error;
  const missing = [!name.trim() && "اسم للمكان", !how && "الطلبات توصله إزاي"];
  const ready = !missing.some(Boolean) && !save.isPending;
  const elsewhere = (id: string) => (stations.find((s) => s.id !== station?.id && s.sections.includes(id)) ?? (station?.main ? undefined : main))?.name;
  return (
    <Panel title={station?.name ?? t("مكان جديد")} onBack={onClose} onSubmit={() => { if (ready) save.mutate(); }} foot={(
      <>
        {failed && <ErrorBox message={(failed as Error).message} />}
        {station && !station.main && <Button type="button" variant="outline" className="h-11" disabled={remove.isPending} onClick={() => remove.mutate()}>{t("شيل المكان")}</Button>}
        <Button type="submit" className="h-12 text-base" disabled={!ready || !changed}>{save.isPending ? <Spinner /> : t("احفظ")}</Button>
        <StillNeeded items={missing} />
      </>
    )}>
      <TextField label={t("الاسم")} value={name} onChange={(v) => { setName(v); setChanged(true); }} maxLength={64} placeholder={station ? undefined : t("مثلًا: البار")} />
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-2 font-semibold">{t("الطلبات توصله إزاي؟")}</legend>
        {HOWS.map((h) => (
          <label key={h.id} className="flex min-h-13 cursor-pointer items-center gap-3 rounded-lg border border-input px-3 py-2 has-checked:border-primary has-checked:bg-primary/8 has-focus-visible:ring-[3px] has-focus-visible:ring-ring/40">
            <input type="radio" name="how" className="size-5 shrink-0 accent-primary" checked={how === h.id} onChange={() => { setHow(h.id); setChanged(true); }} />
            <span><span className="block font-medium">{t(h.name)}</span>{h.why && <span className="block text-sm text-muted-foreground">{t(h.why)}</span>}</span>
          </label>
        ))}
      </fieldset>
      {station && onScreen(station.how) && onScreen(how) && (
        <OpenThere title={t("افتح الصفحة دي على الجهاز اللي هناك")} note={t("وسجّل دخول بحد شغال في المطبخ.")} path={`/restaurant/kitchen${stations.length > 1 ? `/${station.id}` : ""}`} />
      )}
      {station && onPaper(station.how) && onPaper(how) && (
        <OpenThere title={t("افتح الصفحة دي على الجهاز الموصول بالطابعة")} note={t("جرّب منها ورقة، وسيبها مفتوحة. الورق بيطلع منها.")} path="/print" />
      )}
      {!station?.main && menu.sections.length > 0 && (
        <section>
          <h3 className="mb-1 font-semibold">{t("بيجهز إيه من المنيو؟")}</h3>
          {menu.sections.map((s) => {
            const on = sections.includes(s.id);
            return <Tick key={s.id} title={named(s.name, s.name_en)} note={on ? undefined : tf("دلوقتي في {station}", { station: elsewhere(s.id) ?? main.name })} checked={on}
                         onChange={(yes) => { setSections(yes ? [...sections, s.id] : sections.filter((x) => x !== s.id)); setChanged(true); }} />;
          })}
        </section>
      )}
    </Panel>
  );
}
