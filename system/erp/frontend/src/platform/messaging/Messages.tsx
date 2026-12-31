import { useEffect, useId, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/kit/button";
import { Switch } from "@/components/kit/switch";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Ways } from "@app/framework/settings/Paper";
import { HELP, LINE, PANEL, ROW, SWITCH, RowsLoading } from "@app/framework/settings/SettingRow";
import type { SettingsViewProps } from "@app/framework/settings/types";
import { useErpText } from "@app/lib/erpStrings";
import "./strings";

interface Item { id: string; record: string; group: string; group_en: string; name: string; name_en: string; on: boolean; says: { ar: string; en: string } }
type Items = { items: Item[] };
const PATH = "/customer-messages/switches", KEY = ["customer-messages", "switches"];

/** The messages Mizan makes ready, as a customer reads each, and which are on. */
export default function Messages({ onWork }: SettingsViewProps) {
  const { t, en, named } = useErpText();
  const qc = useQueryClient();
  const id = useId();
  const q = useQuery({ queryKey: KEY, queryFn: () => api.get<Items>(PATH) });
  const [draft, setDraft] = useState<Record<string, boolean>>({});
  const [lang, setLang] = useState<"ar" | "en">(en ? "en" : "ar");
  const items = q.data?.items ?? [], changed = items.filter((m) => (draft[m.id] ?? m.on) !== m.on);
  const what = changed.map((m) => m.id).join();

  useEffect(() => {
    onWork(!changed.length ? null : {
      count: changed.length,
      save: async () => {
        for (const m of changed) qc.setQueryData(KEY, await api.put<Items>(`${PATH}/${encodeURIComponent(m.id)}`, { on: !m.on }));
        setDraft({});
      },
      discard: () => setDraft({}),
    });
    // What it saves follows from which changed.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [what, onWork]);
  useEffect(() => () => onWork(null), [onWork]);

  if (q.isPending) return <RowsLoading panels={[3]} />;
  if (!q.data) {
    return (
      <div role="alert" className={cn(PANEL, LINE, "flex flex-wrap items-center justify-between gap-3 px-4 py-4 text-sm sm:px-5")}>
        <span>{t("مقدرناش نجيب الرسايل.")}</span>
        <Button variant="outline" className="h-11 bg-card md:h-10" onClick={() => void q.refetch()}>{t("جرّب تاني")}</Button>
      </div>
    );
  }
  const groups = [...new Set(items.map((m) => m.record))].map((record) => items.filter((m) => m.record === record));
  return (
    <div className={cn(LINE, "space-y-5")}>
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3">
        <p className={cn(HELP, "max-w-[52ch]")}>{t("المقفولة مابتتجهزش من دلوقتي. اللي مستني بيفضل، وتقدر تبعتها من الطلب أو التذكرة نفسها.")}</p>
        <Ways label={t("لغة الرسالة")} value={lang} onChange={setLang} ways={[{ value: "ar", label: "عربي", lang: "ar" }, { value: "en", label: "English", lang: "en" }]} />
      </div>
      {groups.map((group) => (
        <section key={group[0].record} aria-labelledby={`${id}-${group[0].record}`} className={PANEL}>
          <h2 id={`${id}-${group[0].record}`} className="border-b border-border px-4 pt-3.5 pb-2.5 text-base font-semibold sm:px-5">{named(group[0].group, group[0].group_en)}</h2>
          {group.map((m) => (
            <div key={m.id} className={cn(ROW, "flex items-start justify-between gap-6")}>
              <div className="min-w-0">
                <label htmlFor={`${id}-${m.id}`} className="font-medium">{named(m.name, m.name_en)}</label>
                <p id={`${id}-${m.id}-says`} lang={lang} dir={lang === "en" ? "ltr" : "rtl"} className={cn(HELP, "mt-1 max-w-[62ch]")}>{m.says[lang]}</p>
              </div>
              <Switch id={`${id}-${m.id}`} aria-describedby={`${id}-${m.id}-says`} checked={draft[m.id] ?? m.on} onCheckedChange={(on) => setDraft((d) => ({ ...d, [m.id]: on }))} className={SWITCH} />
            </div>
          ))}
        </section>
      ))}
      <p className={HELP}>{t("ميزان بيختار اللغة من اسم العميل أو لغة طلبه، وتقدر تغيّرها قبل ما تبعت.")}</p>
    </div>
  );
}
