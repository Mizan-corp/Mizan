// Batches dashboard widget (manifest "widgets"): expired and soon-to-expire batches still in stock.
import { Link } from "react-router-dom";
import { CalendarClock } from "lucide-react";
import { ListState, Num } from "@/components/app/shared";
import { Button } from "@/components/kit/button";
import { useBranchView } from "@app/components/branchView";
import { PanelCard } from "@app/framework/widgets";
import { useTenantNav } from "@app/lib/tenant";
import { SampleTag } from "@app/components/SampleTag";
import { counted, type CountForms } from "@app/lib/countForm";
import { useIsSample } from "@app/lib/samples";
import { useExpiringBatches, useUndated } from "./api";
import { useAmounts } from "./strings";

const DAYS: CountForms = ["يوم", "يومين", "{n} أيام", "{n} يوم"];

export function ExpiringSoon() {
  const { asked } = useBranchView();
  const expiring = useExpiringBatches(asked.branch, 90, asked.ready);
  const { tenantTo } = useTenantNav();
  const isSample = useIsSample("batches_lots");
  const rows = expiring.data ?? [];
  const expired = rows.filter((r) => r.days_left < 0).length;
  const undated = useUndated({ warehouseId: asked.branch, size: 1, enabled: asked.ready }).data;
  const { tf, items, pieces } = useAmounts();
  return (
    <PanelCard
      label={<>تشغيلات منتهية أو تنتهي خلال ٩٠ يوماً {rows.length > 0 && <span className="num font-mono text-muted-foreground">({rows.length})</span>}</>}
      icon={CalendarClock}
      iconClassName={expired > 0 ? "text-destructive-ink" : "text-amber-500"}
      action={
        <Button variant="ghost" size="sm" nativeButton={false} render={<Link to={tenantTo("/pharmacy?tab=batches")} />} className="text-xs text-muted-foreground hover:text-foreground">
          كل التشغيلات ←
        </Button>
      }
    >
      <div className="p-1">
        <ListState
          status={expiring.isPending ? "loading" : expiring.isError ? "error" : "ready"}
          isEmpty={rows.length === 0}
          onRetry={() => expiring.refetch()}
          emptyTitle="لا توجد تشغيلات قريبة الانتهاء"
          emptyDescription="كل التشغيلات المتوفرة في هذا الفرع صالحة لأكثر من ٩٠ يوماً."
        >
          <ul className="divide-y divide-border/40">
            {rows.slice(0, 6).map((b) => (
              <li key={b.id} className="flex items-center justify-between gap-3 py-2 text-xs">
                <div className="min-w-0 flex-1">
                  <p className="flex items-center gap-1.5 font-bold text-foreground"><span className="truncate">{b.product_name}</span><SampleTag show={isSample(b.id)} /></p>
                  <p className="mt-0.5 text-[10px] text-muted-foreground">
                    تشغيلة <span className="num font-mono" dir="ltr">{b.batch_number}</span> · الكمية <Num value={Number(b.qty)} />
                  </p>
                </div>
                <div className="flex shrink-0 flex-col items-end gap-0.5">
                  <span className="num font-mono text-[11px] text-muted-foreground" dir="ltr">{b.expiry_date}</span>
                  <span className={`text-[10px] font-bold ${b.days_left < 0 ? "text-destructive-ink" : "text-amber-600 dark:text-amber-400"}`}>
                    {b.days_left < 0 ? "منتهية" : b.days_left === 0 ? "تنتهي اليوم" : `بعد ${counted(b.days_left, DAYS)}`}
                  </span>
                </div>
              </li>
            ))}
          </ul>
        </ListState>
        {!!undated?.total && (
          <Link to={tenantTo("/pharmacy?tab=batches&show=undated")} className="mt-1 block border-t border-border/40 pt-2 text-xs text-muted-foreground hover:text-foreground">
            {tf("{items} ({pieces}) من غير تاريخ صلاحية، فمش محسوبين في المنتهي ولا اللي قرّب ينتهي.", { items: items(undated.total), pieces: pieces(undated.pieces) })}
          </Link>
        )}
      </div>
    </PanelCard>
  );
}
