import { Pencil } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { cn } from "@/lib/utils";
import { EDGE } from "@app/framework/settings/SettingRow";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import "./settingsStrings";

/** One kind of record (items, repair tickets): its name in both languages. */
export interface RecordName { record: string; label: string; label_en: string }

/** Which record's fields or stages are open: each has its own address under the page's. One alone needs no choosing. */
export function RecordTabs({ page, records, current, count }: { page: string; records: RecordName[]; current: string; count?: (record: string) => number }) {
  const { t, named } = useErpText();
  const { tenantTo } = useTenantNav();
  if (records.length < 2) return null;
  return (
    <nav aria-label={t("السجلات")} className="flex flex-wrap gap-2">
      {records.map((r) => {
        const on = r.record === current, n = count?.(r.record);
        return (
          <Link key={r.record} to={tenantTo(`/settings/${page}/${r.record}`)} aria-current={on ? "page" : undefined}
            className={cn("flex min-h-11 items-center gap-2 rounded-lg border px-3.5 text-sm font-medium transition-colors focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none md:min-h-10",
              on ? "border-primary bg-secondary/50 text-primary ring-1 ring-primary" : cn(EDGE, "bg-card hover:bg-secondary/50"))}>
            {named(r.label, r.label_en)}
            {!!n && <span className="font-normal text-muted-foreground">{n}</span>}
          </Link>
        );
      })}
    </nav>
  );
}

/** One of a record's fields or stages: what it is, and a press to change it. */
export function RecordRow({ mark, name, says, off, onClick }: { mark?: ReactNode; name: string; says: string; off?: boolean; onClick: () => void }) {
  const { lang } = useErpText();
  return (
    <li className="border-t border-border first:border-t-0">
      <button type="button" onClick={onClick}
        className="flex min-h-15 w-full items-center gap-3.5 px-4 py-3 text-start text-sm transition-colors hover:bg-secondary/40 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring sm:px-5">
        {mark}
        <span className="min-w-0 flex-1">
          <span lang={lang(name)} className={cn("block font-medium break-words", off && "text-muted-foreground")}>{name}</span>
          <span className="block text-[13px] leading-relaxed text-muted-foreground">{says}</span>
        </span>
        <Pencil className="size-4 shrink-0 text-muted-foreground" aria-hidden />
      </button>
    </li>
  );
}

/** One choice of an editor, with a word on what it does. */
export function Tick({ label, help, checked, disabled, onChange }: { label: string; help?: string; checked: boolean; disabled?: boolean; onChange: (on: boolean) => void }) {
  return (
    <label className={cn("flex min-h-11 items-start gap-3 py-2 text-sm", !disabled && "cursor-pointer")}>
      <input type="checkbox" className="mt-0.5 size-5 shrink-0 accent-primary" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
      <span><span className="block font-medium">{label}</span>{help && <span className="block text-[13px] leading-relaxed text-muted-foreground">{help}</span>}</span>
    </label>
  );
}
