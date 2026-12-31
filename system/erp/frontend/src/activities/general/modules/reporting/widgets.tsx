// Reporting's dashboard widgets (manifest "widgets"): today's revenue, this month, the 14-day trend.
import { ArrowDownRight, ArrowUpRight, CalendarRange, Receipt, TrendingUp } from "lucide-react";
import { Money } from "@/components/app/shared";
import { Skeleton } from "@/components/kit/skeleton";
import { formatMoney, formatNumber, pound } from "@/lib/format";
import { KpiCard, PanelCard } from "@app/framework/widgets";
import { useBranchView } from "@app/components/branchView";
import { countForm, type CountForms } from "@app/lib/countForm";
import { useErpText } from "@app/lib/erpStrings";
import { useDailySales, useMonthlySales, useSalesTrend } from "./api";
import { changeFromYesterday, changeText } from "./lib";
import "./widgetStrings";

const INVOICES: CountForms = ["فاتورة واحدة", "فاتورتين", "{n} فواتير", "{n} فاتورة"];
const SALES: CountForms = ["عملية بيع واحدة الشهر ده", "عمليتين بيع الشهر ده", "{n} عمليات بيع الشهر ده", "{n} عملية بيع الشهر ده"];

/** Today against yesterday, with its sign and direction; "No comparison" when yesterday was nothing
 * or below zero (sf10: a full return showed «200.0% عن أمس»). */
function YesterdayChange({ today, yesterday }: { today: number; yesterday: number }) {
  const { en } = useErpText();
  const change = changeFromYesterday(today, yesterday);
  const direction = change === null ? "none" : change > 0 ? "up" : change < 0 ? "down" : "flat";
  const look = direction === "up" ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
    : direction === "down" ? "bg-destructive/10 text-destructive-ink" : "border border-border text-muted-foreground";
  return (
    <span data-change={direction} className={`inline-flex items-center gap-0.5 whitespace-nowrap rounded px-1.5 py-0.5 text-[10px] font-bold ${look}`}>
      {direction === "up" && <ArrowUpRight aria-hidden="true" className="size-3" />}
      {direction === "down" && <ArrowDownRight aria-hidden="true" className="size-3" />}
      {change === null ? (en ? "No comparison" : "مفيش مقارنة") : (
        <><bdi dir="ltr" className="num">{changeText(change)}</bdi>{" "}{en ? "vs yesterday" : "عن أمس"}</>
      )}
    </span>
  );
}

export function SalesToday() {
  const { t, tf } = useErpText();
  const { asked } = useBranchView();
  const daily = useDailySales(asked);
  const trend = useSalesTrend(asked);
  const total = Number(daily.data?.total_sales ?? 0);
  const count = daily.data?.invoice_count ?? 0;
  const days = trend.data ?? [];
  const yesterday = Number(days[days.length - 2]?.total_sales ?? 0);
  return (
    <KpiCard
      label={t("إجمالي إيراد اليوم")}
      sample={daily.data?.has_samples}
      icon={Receipt}
      footer={
        <>
          {!trend.isPending && !trend.isError && <YesterdayChange today={total} yesterday={yesterday} />}
          <span className="whitespace-nowrap"><strong className="text-foreground">{tf(INVOICES[countForm(count)], { n: formatNumber(count) })}</strong></span>
          <span className="whitespace-nowrap">{t("متوسط:")} <strong className="num text-foreground"><Money value={count > 0 ? total / count : 0} /></strong></span>
        </>
      }
    >
      {daily.isPending ? (
        <Skeleton className="h-8 w-32" />
      ) : daily.isError ? (
        <span className="text-xs text-destructive-ink">{t("تعذر التحميل")}</span>
      ) : (
        <div className="flex items-baseline gap-1.5">
          <span className="num font-mono text-3xl font-black tracking-tight text-foreground">{formatMoney(total)}</span>
          <span className="text-xs font-bold text-muted-foreground">{pound()}</span>
        </div>
      )}
    </KpiCard>
  );
}

export function SalesMonth() {
  const { t, tf } = useErpText();
  const monthly = useMonthlySales(useBranchView().asked);
  const sales = monthly.data?.invoice_count ?? 0;
  return (
    <KpiCard
      label={t("مبيعات الشهر الحالي")}
      sample={monthly.data?.has_samples}
      icon={CalendarRange}
      footer={<span>{tf(SALES[countForm(sales)], { n: formatNumber(sales) })}</span>}
    >
      {monthly.isPending ? (
        <Skeleton className="h-8 w-32" />
      ) : monthly.isError ? (
        <span className="text-xs text-destructive-ink">{t("تعذر التحميل")}</span>
      ) : (
        <span className="num font-mono text-3xl font-black tracking-tight text-foreground">
          <Money value={Number(monthly.data?.total_sales ?? 0)} />
        </span>
      )}
    </KpiCard>
  );
}

function Sparkline({ data, className }: { data: number[]; className?: string }) {
  const max = Math.max(...data, 1);
  const min = Math.min(...data, 0);
  const range = max - min || 1;
  const pts = data
    .map((v, i) => `${((i / Math.max(data.length - 1, 1)) * 100).toFixed(1)},${(32 - ((v - min) / range) * 26).toFixed(1)}`)
    .join(" ");
  return (
    <svg viewBox="0 0 100 34" preserveAspectRatio="none" className={className} aria-hidden>
      <defs>
        <linearGradient id="dash-spark-fill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="var(--primary)" stopOpacity="0.22" />
          <stop offset="100%" stopColor="var(--primary)" stopOpacity="0.0" />
        </linearGradient>
      </defs>
      <polygon points={`0,32 ${pts} 100,32`} fill="url(#dash-spark-fill)" />
      <polyline points={pts} fill="none" stroke="var(--primary)" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

export function SalesTrend() {
  const { t } = useErpText();
  const trend = useSalesTrend(useBranchView().asked);
  const values = (trend.data ?? []).map((d) => Number(d.total_sales || 0));
  const total = values.reduce((s, v) => s + v, 0);
  return (
    <PanelCard
      label={t("منحنى المبيعات والنشاط (14 يوماً)")}
      sample={trend.data?.some((d) => d.has_samples)}
      icon={TrendingUp}
      stacked
      action={
        <span className="text-xs text-muted-foreground">
          {t("الإجمالي:")} <strong className="num font-mono text-foreground"><Money value={total} /></strong>
          <span className="hidden sm:inline">
            <span className="mx-2 text-border">·</span>
            {t("متوسط اليوم:")} <strong className="num font-mono text-foreground"><Money value={total / 14} /></strong>
          </span>
        </span>
      }
    >
      <div className="px-2 pt-2">
        {trend.isPending ? (
          <Skeleton className="h-20 w-full" />
        ) : trend.isError ? (
          <p className="py-6 text-center text-xs text-destructive-ink">{t("تعذر تحميل المنحنى")}</p>
        ) : (
          <Sparkline data={values} className="h-20 w-full" />
        )}
        {/* The line runs oldest to newest from left to right; the labels follow it, not the text direction. */}
        <div dir="ltr" className="mt-2 flex items-center justify-between border-t border-border/40 pt-2 text-[11px] text-muted-foreground">
          <span>{t("قبل 14 يوماً")}</span>
          <span>{t("قبل 7 أيام")}</span>
          <span>{t("اليوم")}</span>
        </div>
      </div>
    </PanelCard>
  );
}
