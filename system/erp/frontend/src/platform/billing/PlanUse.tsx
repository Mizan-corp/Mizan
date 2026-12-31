import { isUnlimited, type PlanLimits } from "@/lib/plans";
import { dayMonth, formatNumber } from "@/lib/format";
import { cn } from "@/lib/utils";
import { HELP, LINE, PANEL, ROW } from "@app/framework/settings/SettingRow";
import { useErpText } from "@app/lib/erpStrings";
import { NotYet, usePlan } from "./data";

const NEAR = 80; // percent: from there Mizan tells whoever runs the shop (billing/services/invoice_notice.py)
const LINES: [keyof PlanLimits, string][] = [
  ["max_monthly_sales", "فواتير البيع في {month}"], ["max_users", "الموظفين"], ["max_branches", "الفروع"], ["max_storage_mb", "المساحة"],
];

/** What the shop uses of what its plan allows. */
export default function PlanUse() {
  const { t, tf } = useErpText();
  const q = usePlan();
  if (!q.data) return <NotYet q={q} />;
  const { used, limits } = q.data;
  const month = dayMonth(new Date()).replace(/\d+\s*/, "");
  const said = (key: keyof PlanLimits, n: number) => (key === "max_storage_mb" ? formatNumber(Math.round(n / 102.4) / 10) : formatNumber(n));
  return (
    <div className={cn(PANEL, LINE)}>
      {LINES.map(([key, label]) => {
        const free = isUnlimited(key, limits[key]), share = limits[key] ? (used[key] / limits[key]) * 100 : 0, near = !free && share >= NEAR;
        const of = free ? tf("{n} من غير حد", { n: said(key, used[key]) }) : tf(key === "max_storage_mb" ? "{n} من {max} جيجا" : "{n} من {max}", { n: said(key, used[key]), max: said(key, limits[key]) });
        return (
          <div key={key} className={cn(ROW, "grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-6 gap-y-2")}>
            <span className="font-medium">{tf(label, { month })}</span>
            {!free && (
              <span aria-hidden className="order-3 col-span-2 h-1.5 overflow-hidden rounded-full bg-secondary">
                <span className={cn("block h-full rounded-full", near ? "bg-warning" : "bg-primary")} style={{ width: `${Math.min(100, Math.max(share, used[key] ? 1.5 : 0))}%` }} />
              </span>
            )}
            <span className={cn("text-end", near ? "font-medium text-warning-ink" : "text-muted-foreground")}>{of}</span>
          </div>
        );
      })}
      <p className={cn(ROW, HELP)}>{t("لو عدّيت حد الفواتير البيع مابيقفش. بنبلّغك عند 80%.")}</p>
    </div>
  );
}
