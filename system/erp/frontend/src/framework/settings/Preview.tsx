import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { type ReactNode, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "@/lib/api";
import { Button } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import { useDeclared } from "./data";
import { Desk, Paper, type PaperPage, Ways } from "./Paper";
import type { SettingsAnswer, SettingsPageInfo, SettingsSection, SettingValue } from "./types";

/** What a page's settings make, drawn by their owner from what is on the page, saved or not. */
export function Preview({ page, sections, answer, values, shown, onShow, titled, view }: {
  page: SettingsPageInfo;
  /** The sections that make something. */
  sections: SettingsSection[];
  answer: SettingsAnswer;
  /** The page's settings as they stand, by full name. */
  values: Record<string, SettingValue>;
  /** The id of the section whose document is showing. */
  shown: string;
  onShow: (section: string) => void;
  /** Something around it already says what it is. */
  titled?: boolean;
  /** An owner's view, given what is on the page. */
  view: (name: string) => ReactNode;
}) {
  const { t, en } = useErpText();
  const tx = useDeclared();
  const { tenantTo } = useTenantNav();
  const [lang, setLang] = useState<"ar" | "en">(en ? "en" : "ar");
  const section = sections.find((s) => s.id === shown) ?? sections[0], own = section.preview!.view;
  const typed = useSettled(values);
  const drawn = useQuery({
    queryKey: ["settings-preview", page.id, section.id, lang, typed],
    queryFn: () => api.post<PaperPage>("/settings/preview", { section: `${page.id}/${section.id}`, lang, values: typed }),
    placeholderData: keepPreviousData, staleTime: 0, gcTime: 0, enabled: !own,
  });
  // What can't be saved can't be drawn either: its field says why once one saves.
  const failed = drawn.isError && !(drawn.error instanceof ApiError && drawn.error.status === 422);
  const [last, setLast] = useState(drawn.data);
  useEffect(() => { if (drawn.data) setLast(drawn.data); }, [drawn.data]);

  const box = page.preview!;
  const source = answer.pages.find((p) => p.id === box.source);
  const unfinished = answer.checks.find((c) => c.page === box.source && !c.done);
  const again = (
    <p role="alert" className="flex flex-wrap items-center gap-x-3 text-sm">
      {t("مقدرناش نجيب الشكل.")}<Button variant="link" className="h-11 px-0 underline md:h-9" onClick={() => void drawn.refetch()}>{t("جرّب تاني")}</Button>
    </p>
  );
  return (
    <>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        {sections.length > 1
          ? <Ways label={tx(box, "title")} value={section.id} onChange={onShow} ways={sections.map((s) => ({ value: s.id, label: tx(s.preview!, "title") }))} />
          : !titled && <p className="font-medium">{tx(section.preview!, "title")}</p>}
        {!own && <Ways label={t("لغة المعاينة")} value={lang} onChange={setLang} ways={[{ value: "ar", label: "عربي", lang: "ar" }, { value: "en", label: "English", lang: "en" }]} />}
      </div>
      {own ? view(own) : <Desk className="max-h-[calc(100dvh-13.5rem)] max-xl:max-h-[55dvh]">
        {last ? <Paper page={last} title={tx(section.preview!, "title")} />
          : failed ? <div className="grid min-h-60 place-items-center px-4">{again}</div>
          : <Skeleton className="h-80 w-[302px] max-w-[90%] rounded-none" />}
      </Desk>}
      {failed && last ? <div className="mt-1">{again}</div> : (
        <p className="mt-2.5 text-[13px] leading-relaxed text-muted-foreground">
          {tx(section.preview!, "note")}{" "}
          {source && <>{!unfinished && `${tx(box, "note")} `}<Link to={tenantTo(`/settings/${source.id}`)} className="text-primary underline underline-offset-3 max-xl:inline-block max-xl:py-2">{unfinished ? tx(unfinished, "title") : tx(source, "title")}</Link></>}
        </p>
      )}
    </>
  );
}

/** `values`, once nothing has changed them for a moment. */
function useSettled(values: Record<string, SettingValue>) {
  const now = JSON.stringify(values);
  const [settled, setSettled] = useState(now);
  useEffect(() => {
    if (now === settled) return;
    const timer = setTimeout(() => setSettled(now), 250);
    return () => clearTimeout(timer);
  }, [now, settled]);
  return JSON.parse(settled) as Record<string, SettingValue>;
}

/** Whether the screen is wide enough for the preview to stand beside the page. */
export function useBeside() {
  const [beside, setBeside] = useState(() => typeof matchMedia !== "function" || matchMedia(BESIDE).matches);
  useEffect(() => {
    if (typeof matchMedia !== "function") return;
    const media = matchMedia(BESIDE), change = () => setBeside(media.matches);
    change();
    media.addEventListener("change", change);
    return () => media.removeEventListener("change", change);
  }, []);
  return beside;
}
const BESIDE = "(min-width: 80rem)";
