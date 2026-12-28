// The month's invoices near the plan's, or past them. It never stops a sale: it says how many, that
// selling goes on, and the way to a bigger plan (`action`). For those who run the workspace, on the
// ERP's home and plans pages; the level is the server's (billing/services/plan_gating.py).
import type { ReactNode } from "react";
import { TrendingUp } from "lucide-react";
import { formatNumber } from "@/lib/format";

type Lang = "ar" | "en";

export interface InvoiceQuota { used: number; max: number; notice?: "near" | "reached" | null }

export function InvoiceLimitNotice({ quota, lang, action }: { quota: InvoiceQuota; lang: Lang; action: ReactNode }) {
  if (!quota.notice) return null;
  const used = formatNumber(quota.used), max = formatNumber(quota.max);
  const title = quota.used > quota.max
    ? { ar: `تجاوزت حد فواتير الباقة: ${used} من ${max} هذا الشهر`, en: `Past your plan's invoices for this month: ${used} of ${max}` }
    : quota.notice === "reached"
    ? { ar: `وصلت إلى حد فواتير الباقة: ${used} من ${max} هذا الشهر`, en: `Your plan's invoices for this month are used up: ${used} of ${max}` }
    : { ar: `اقتربت من حد فواتير الباقة: ${used} من ${max} هذا الشهر`, en: `Close to your plan's invoices for this month: ${used} of ${max}` };
  return (
    <div role="status" className="flex flex-col items-start gap-3 rounded-xl border border-amber-500/40 bg-amber-500/10 p-4 text-start sm:flex-row sm:items-center">
      <TrendingUp aria-hidden="true" className="size-5 shrink-0 text-amber-700 dark:text-amber-300" />
      <div className="min-w-0 flex-1">
        <p className="m-0 text-sm font-bold text-foreground">{title[lang]}</p>
        <p className="m-0 mt-1 text-xs text-muted-foreground">
          {lang === "ar" ? "البيع مستمر ولا يتوقف عند الحد. لو كان هذا حجم مبيعاتك كل شهر، فباقة أكبر تناسبك."
            : "Sales carry on past the limit. If you sell this much every month, a bigger plan fits you."}
        </p>
      </div>
      {action}
    </div>
  );
}

export const upgradeLabel = (lang: Lang) => (lang === "ar" ? "ترقية الباقة" : "Upgrade the plan");
