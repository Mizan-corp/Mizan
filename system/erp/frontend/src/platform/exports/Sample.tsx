import { useState } from "react";
import { Button } from "@/components/kit/button";
import { cn } from "@/lib/utils";
import { sampleList } from "@app/components/sampleCounts";
import { RemoveSamples } from "@app/components/SampleData";
import { HELP, LINE, PANEL, ROW } from "@app/framework/settings/SettingRow";
import { useErpText } from "@app/lib/erpStrings";
import { useSampleData } from "@app/lib/samples";
import "./strings";

/** The sample data the shop started with, and taking it out: the dialog of the bar on every screen. */
export default function Sample() {
  const { t, tf, locale } = useErpText();
  const data = useSampleData();
  const [open, setOpen] = useState(false);
  if (!data) return null;
  if (!data.any && !open) return <div className={cn(PANEL, LINE)}><p className={cn(ROW, "text-muted-foreground")}>{t("مفيش بيانات تجريبية: كل اللي هنا شغلك.")}</p></div>;
  const list = sampleList(locale, data.counts);
  return (
    <div className={cn(PANEL, LINE)}>
      <div className={cn(ROW, "flex flex-wrap items-center justify-between gap-x-6 gap-y-3")}>
        <div className="min-w-0">
          <p className="font-medium">{t("امسح العيّنة وابدأ بشغلك")}</p>
          <p className={HELP}>{list ? tf("{list} جم مع المحل عشان تجرّب. أي حاجة عدّلتها أو استعملتها بتفضل.", { list }) : t("جت مع المحل عشان تجرّب. أي حاجة عدّلتها أو استعملتها بتفضل.")}</p>
        </div>
        <Button variant="outline" className="h-11 bg-card max-md:w-full md:h-10" onClick={() => setOpen(true)}>{t("شوف هيتمسح إيه")}</Button>
      </div>
      {open && <RemoveSamples onClose={() => setOpen(false)} />}
    </div>
  );
}
