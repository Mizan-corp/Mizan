// Inventory dashboard widgets (manifest "widgets"): the products that are low by the one rule
// (api.ts LowStockRow); one that is only out in this branch isn't counted.
import { Link } from "react-router-dom";
import { AlertTriangle } from "lucide-react";
import { ListState, Num } from "@/components/app/shared";
import { qty } from "@/lib/format";
import { Button } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { useBranch } from "@app/components/AppShell";
import { KpiCard, PanelCard } from "@app/framework/widgets";
import { useTenantNav } from "@app/lib/tenant";
import { countForm, type CountForms } from "@app/lib/countForm";
import { useErpText } from "@app/lib/erpStrings";
import { useLowStock } from "./api";
import "./inventoryStrings";
import { SampleTag } from "@app/components/SampleTag";

/** Beside the card's own large number. */
const TO_RESTOCK: CountForms = ["صنف محتاج توريد", "محتاجين توريد", "أصناف محتاجة توريد", "صنف محتاجين توريد"];

export function LowStockCount() {
  const { branchId } = useBranch();
  const low = useLowStock(branchId);
  const { tenantTo } = useTenantNav();
  const { t } = useErpText();
  const count = low.data?.filter((r) => r.state === "low").length ?? 0;
  return (
    <KpiCard
      label={t("الأصناف تحت حد الطلب")}
      sample={low.data?.some((r) => r.state === "low" && r.is_demo)}
      icon={AlertTriangle}
      tone={count > 0 ? "warn" : "default"}
      footer={low.data && (
        <Link to={tenantTo("/inventory")} className="inline-flex items-center gap-1 font-medium text-primary hover:underline max-sm:-my-3 max-sm:py-3.5">
          {count > 0 ? t("عرض قائمة النواقص ←") : t("المخزون متزن بالكامل ✓")}
        </Link>
      )}
    >
      {low.isLoading ? (
        <Skeleton className="h-8 w-20" />
      ) : low.isError ? (
        <span className="text-xs text-destructive-ink">{t("تعذر التحميل")}</span>
      ) : (
        <div className="flex items-baseline gap-1.5">
          <span className={`num font-mono text-3xl font-black tracking-tight ${count > 0 ? "text-amber-600 dark:text-amber-400" : "text-foreground"}`}>
            <Num value={count} />
          </span>
          <span className="text-xs font-bold text-muted-foreground">{t(TO_RESTOCK[countForm(count)])}</span>
        </div>
      )}
    </KpiCard>
  );
}

export function LowStock() {
  const { branchId } = useBranch();
  const low = useLowStock(branchId);
  const { tenantTo } = useTenantNav();
  const { t, tf, named, lang } = useErpText();
  const rows = (low.data ?? []).filter((r) => r.state === "low");
  return (
    <PanelCard
      label={<>{t("النواقص العاجلة")} {rows.length > 0 && <span className="num font-mono text-muted-foreground">({rows.length})</span>}</>}
      icon={AlertTriangle}
      iconClassName="text-amber-500"
      action={
        <Button variant="outline" size="sm" nativeButton={false} render={<Link to={tenantTo("/purchases")} />} className="tactile-btn text-xs">
          {t("+ طلب شراء")}
        </Button>
      }
    >
      <div className="p-1">
        <ListState
          status={low.isLoading ? "loading" : low.isError ? "error" : "ready"}
          isEmpty={rows.length === 0}
          onRetry={() => low.refetch()}
          emptyTitle={t("المخزون متزن تماماً")}
          emptyDescription={t("مفيش أصناف وصلت لحد الطلب أو نفدت.")}
          emptyAction={
            <Button variant="outline" size="sm" nativeButton={false} render={<Link to={tenantTo("/inventory")} />}>
              {t("فحص تفاصيل المخزون")}
            </Button>
          }
        >
          <ul className="divide-y divide-border/40">
            {rows.slice(0, 6).map((p) => { const name = named(p.product_name, p.name_en); return (
              <li key={p.product_id} className="flex items-center justify-between gap-3 py-2 text-xs">
                <div className="min-w-0 flex-1">
                  <p className="flex items-center gap-1.5 font-bold text-foreground"><span className="truncate" lang={lang(name)}>{name}</span><SampleTag show={p.is_demo} /></p>
                  <p className="mt-0.5 text-[10px] text-muted-foreground">{tf("وحدة القياس: {unit}", { unit: p.unit })}</p>
                </div>
                <div className="text-end">
                  {p.current_qty == null
                    ? <span className="text-[10px] text-muted-foreground">{t("لسه ما اتجردش")}</span>
                    : <span className="num font-mono text-xs font-black text-destructive-ink"><Num value={qty(p.current_qty)} /></span>}
                  <span className="ms-1 text-[10px] text-muted-foreground">{tf("من {total} في كل الفروع", { total: qty(p.total_qty) })}</span>
                </div>
              </li>
            ); })}
          </ul>
        </ListState>
      </div>
    </PanelCard>
  );
}
