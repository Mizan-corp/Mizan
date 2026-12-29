// «جرّب الشكل الجديد»: the shop's own site in the new look, for this person alone to open. The server hands out a
// link to the site's own address that lives ten minutes (/site/try-out); nothing on the site changes.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import { Button } from "@/components/kit/button";
import { api } from "@/lib/api";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import { t } from "@app/platform/site/simple/simpleStrings";
import { LIVE } from "./api";

export default function WebsiteTryOut() {
  useUILang();
  const [state, setState] = useState<"idle" | "opening" | "failed" | "blocked">("idle");
  const { data } = useQuery({ queryKey: ["website", "try-out"], queryFn: () => api.get<{ offered: boolean }>("/site/try-out"), ...LIVE });
  if (!data?.offered) return null;

  async function open() {
    setState("opening");
    // The tab opens on the press itself: one opened after the answer comes is stopped as a pop-up.
    const tab = window.open("", "_blank");
    if (tab) tab.opener = null;
    try {
      const { url } = await api.post<{ url: string }>("/site/try-out");
      if (tab) tab.location.replace(url);
      setState(tab ? "idle" : "blocked");
    } catch {
      tab?.close();
      setState("failed");
    }
  }

  return (
    <section aria-labelledby="website-tryout-title" className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-card px-4 py-3">
      <div className="min-w-0 flex-1 basis-72">
        <h2 id="website-tryout-title" className="text-base font-semibold">{t("شوف موقعك بالشكل الجديد")}</h2>
        <p className="m-0 text-sm text-muted-foreground">{t("بيفتح ليك إنت بس على عنوان موقعك، بمنتجاتك وكلامك. زوارك مش هيتغيّر عندهم حاجة.")}</p>
        {state === "failed" && <p role="alert" className="m-0 text-sm text-destructive">{t("التجربة ما فتحتش. حاول تاني.")}</p>}
        {state === "blocked" && <p role="alert" className="m-0 text-sm text-destructive">{t("المتصفح منع الصفحة الجديدة. اسمح بيها وحاول تاني.")}</p>}
      </div>
      <Button type="button" variant="outline" className="h-11 px-4 md:h-9 md:px-3" disabled={state === "opening"} onClick={() => void open()}>
        <Sparkles data-icon="inline-start" aria-hidden="true" />
        {t("جرّب الشكل الجديد")}
      </Button>
    </section>
  );
}
