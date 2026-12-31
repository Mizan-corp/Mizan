// Inventory dashboard widgets (manifest "widgets"): what is short in the branch the home shows, or in every branch
// (api.ts LowStockRow, ShortSummary).
import { Link } from "react-router-dom";
import { AlertTriangle } from "lucide-react";
import { ListState, Num } from "@/components/app/shared";
import { qty } from "@/lib/format";
import { Button } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { useBranch } from "@app/components/AppShell";
import { useBranchView } from "@app/components/branchView";
import { KpiCard, PanelCard } from "@app/framework/widgets";
import { useTenantNav } from "@app/lib/tenant";
import { countForm, type CountForms } from "@app/lib/countForm";
import { useErpText } from "@app/lib/erpStrings";
import { useLowStock, useShort } from "./api";
import "./inventoryStrings";
import { SampleTag } from "@app/components/SampleTag";

/** Beside the card's own large number. */
const TO_RESTOCK: CountForms = ["صنف محتاج توريد", "محتاجين توريد", "أصناف محتاجة توريد", "صنف محتاجين توريد"];

const IN_BRANCHES: CountForms = ["في فرع واحد", "في فرعين", "في {n} فروع", "في {n} فرع"];

/** What needs goods in the branch the home shows, or in any of the user's: bought, or moved from another branch. */
export function LowStockCount() {
  const { asked, all } = useBranchView();
  const low = useShort(asked);
  const { tenantTo } = useTenantNav();
  const { t, tf } = useErpText();
  const count = low.data?.products ?? 0, branches = low.data?.branches.length ?? 0;
  return (
    <KpiCard
      label={t("الأصناف تحت حد الطلب")}
      sample={low.data?.is_demo}
      icon={AlertTriangle}
      tone={count > 0 ? "warn" : "default"}
      footer={low.data && (<>
        <Link to={tenantTo("/inventory")} className="inline-flex items-center gap-1 font-medium text-primary hover:underline max-sm:-my-3 max-sm:py-3.5">
          {count > 0 ? t("عرض قائمة النواقص ←") : t("المخزون متزن بالكامل ✓")}
        </Link>
        {all && branches > 0 && <span className="ms-auto">{tf(IN_BRANCHES[countForm(branches)], { n: branches })}</span>}
      </>)}
    >
      {low.isPending ? (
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

export const LowStock = () => (useBranchView().all ? <ShortBranches /> : <ShortProducts />);

/** Over several branches: which of them are short, the most first. */
function ShortBranches() {
  const { t, tf } = useErpText();
  const short = useShort(useBranchView().asked);
  const { tenantTo } = useTenantNav();
  const rows = short.data?.branches ?? [];
  return (
    <PanelCard label={t("النواقص العاجلة")} icon={AlertTriangle} iconClassName="text-amber-500"
      action={<Button variant="outline" size="sm" nativeButton={false} render={<Link to={tenantTo("/inventory/transfers")} />} className="tactile-btn text-xs">{t("التحويلات")}</Button>}>
      <div className="p-1">
        <ListState status={short.isPending ? "loading" : short.isError ? "error" : "ready"} isEmpty={rows.length === 0} onRetry={() => short.refetch()}
          emptyTitle={t("المخزون متزن تماماً")} emptyDescription={t("مفيش أصناف وصلت لحد الطلب أو نفدت.")}>
          <ul className="divide-y divide-border/40">
            {rows.slice(0, 6).map((b) => (
              <li key={b.id} className="flex items-center justify-between gap-3 py-2.5 text-xs">
                <span className="min-w-0 truncate font-bold text-foreground">{b.name}</span>
                <span className="shrink-0 text-muted-foreground"><strong className="num font-mono text-destructive-ink"><Num value={b.products} /></strong> {t(TO_RESTOCK[countForm(b.products)])}</span>
              </li>
            ))}
          </ul>
          {rows.length > 6 && <p className="m-0 border-t border-border/40 pt-2 text-[11px] text-muted-foreground">{tf("و{n} غيرهم", { n: rows.length - 6 })}</p>}
        </ListState>
      </div>
    </PanelCard>
  );
}

function ShortProducts() {
  const { branchId } = useBranch();
  const low = useLowStock(branchId);
  const { tenantTo } = useTenantNav();
  const { t, tf, named, lang } = useErpText();
  const rows = low.data ?? [];
  const move = rows.length > 0 && rows.every((r) => r.state !== "low"); // other branches have them all
  return (
    <PanelCard
      label={<>{t("النواقص العاجلة")} {rows.length > 0 && <span className="num font-mono text-muted-foreground">({rows.length})</span>}</>}
      icon={AlertTriangle}
      iconClassName="text-amber-500"
      action={
        <Button variant="outline" size="sm" nativeButton={false} render={<Link to={tenantTo(move ? "/inventory/transfers" : "/purchases")} />} className="tactile-btn text-xs">
          {t(move ? "التحويلات" : "+ طلب شراء")}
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
