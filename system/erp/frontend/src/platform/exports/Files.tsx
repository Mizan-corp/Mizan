import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowDownToLine, ChevronDown, Loader2 } from "lucide-react";
import { Button } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { api, downloadExport } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import { cn } from "@/lib/utils";
import { HELP, LINE, PANEL, ROW } from "@app/framework/settings/SettingRow";
import { countForm } from "@app/lib/countForm";
import { useErpText } from "@app/lib/erpStrings";
import { iconFor } from "@app/lib/nav";
import "./strings";

interface DataFile { id: string; name: string; name_en: string; icon: string; rows: number }
const ALL = "";
const ROWS = ["سطر واحد", "سطرين", "{n} سطور", "{n} سطر"];

/** The workspace's data as Excel files: all of them in one, or one at a time. */
export default function Files() {
  const { t, tf, en, locale } = useErpText();
  const [open, setOpen] = useState(false);
  const files = useQuery({ queryKey: ["data-files"], queryFn: () => api.get<DataFile[]>("/exports/files"), staleTime: 0 });
  const download = useMutation({
    mutationFn: (id: string) => id === ALL
      ? downloadExport("/exports/everything", { lang: locale }, "mizan-data.zip")
      : downloadExport(`/exports/files/${id}`, undefined, `${id}.xlsx`),
  });
  const busy = (id: string) => download.isPending && download.variables === id;
  const failed = (id: string) => download.isError && download.variables === id && (
    <p role="alert" className={cn(ROW, "text-destructive-ink")}>{t("الملف مانزلش. جرّب تاني.")}</p>
  );
  const rows = (n: number) => (en ? `${formatNumber(n)} ${n === 1 ? "row" : "rows"}` : ROWS[countForm(n)].replace("{n}", formatNumber(n)));

  return (
    <div className={cn(PANEL, LINE)}>
      <div className={cn(ROW, "flex flex-wrap items-center justify-between gap-x-6 gap-y-3")}>
        <div className="min-w-0"><p className="font-medium">{t("كل الملفات في ملف واحد")}</p><p className={HELP}>{t("ملفات إكسل جوه ملف مضغوط، تفتحها من غير ميزان.")}</p></div>
        <Button className="h-11 max-md:w-full md:h-10" disabled={download.isPending} onClick={() => download.mutate(ALL)}>
          {busy(ALL) && <Loader2 className="size-4 animate-spin" aria-hidden />}{t(busy(ALL) ? "بنجهّز الملف…" : "نزّل الكل")}
        </Button>
      </div>
      {failed(ALL)}
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}
        className={cn(ROW, "flex w-full items-center justify-between gap-4 text-start font-medium focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring")}>
        {t("أو ملف لوحده")}<ChevronDown className={cn("size-4 shrink-0 text-muted-foreground transition-transform", open && "rotate-180")} aria-hidden />
      </button>
      {open && files.isPending && <div className={ROW} aria-busy><Skeleton className="h-24 w-full" /></div>}
      {open && files.isError && (
        <div role="alert" className={cn(ROW, "flex flex-wrap items-center justify-between gap-3")}>
          <span>{t("مقدرناش نجيب ملفاتك.")}</span>
          <Button variant="outline" className="h-11 bg-card md:h-10" onClick={() => void files.refetch()}>{t("جرّب تاني")}</Button>
        </div>
      )}
      {open && files.data?.map((f) => {
        const Icon = iconFor(f.icon), name = en ? f.name_en : f.name;
        return (
          <div key={f.id} className="border-t border-border">
            <button type="button" disabled={download.isPending} aria-label={tf("نزّل {name}، {rows}", { name, rows: rows(f.rows) })} onClick={() => download.mutate(f.id)}
              className={cn(ROW, "flex w-full items-center gap-3 text-start hover:bg-secondary/60 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring disabled:opacity-60")}>
              <Icon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
              <span className="min-w-0 flex-1 truncate">{name}</span>
              <span className="shrink-0 text-muted-foreground">{rows(f.rows)}</span>
              {busy(f.id) ? <Loader2 className="size-4 shrink-0 animate-spin" aria-hidden /> : <ArrowDownToLine className="size-4 shrink-0 text-muted-foreground" aria-hidden />}
            </button>
            {failed(f.id)}
          </div>
        );
      })}
    </div>
  );
}
