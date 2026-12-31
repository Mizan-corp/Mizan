// The inventory page's low-stock tab: what is low by the one rule (all branches together against the
// owner's reorder point), to buy; and apart, what is out or nearly out in this branch only, to transfer.
import { Link, useNavigate } from "react-router-dom";
import { AlertTriangle, ArrowUpRight } from "lucide-react";
import { ListRow, ListRows, ResponsiveList, RowAction } from "@/components/app/list";
import { buttonVariants } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/kit/table";
import { Empty, ErrorBox } from "@/components/ui";
import { qty as fq } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useAuth } from "@/stores/auth";
import { useErpText } from "@app/lib/erpStrings";
import { unitName } from "@app/lib/unitName";
import { useTenantNav } from "@app/lib/tenant";
import { useLowStock, type LowStockRow } from "../api";
import { Shortage } from "./Shortage";
import "../inventoryStrings";
import { SampleTag } from "@app/components/SampleTag";

const SHOWN = 50;

const Total = ({ qty }: { qty: string | number }) => (Number(qty) < 0 ? <Shortage qty={qty} /> : <span className="num">{fq(qty)}</span>);

function Rows({ rows, action, to }: { rows: LowStockRow[]; action: string; to: (r: LowStockRow) => string }) {
  const { t, tf, en, named, lang } = useErpText();
  const go = useNavigate();
  return (
    <div className="overflow-hidden rounded-xl md:border md:border-border/80 md:bg-card md:shadow-xs">
      <ResponsiveList tableFrom={700} table={<div className="overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow className="border-b border-border/80 bg-muted/40 text-[11px] font-semibold text-muted-foreground">
              <TableHead className="p-3 text-start">{t("الصنف")}</TableHead>
              <TableHead className="p-3 text-center">{t("رصيد الفرع")}</TableHead>
              <TableHead className="p-3 text-center">{t("كل الفروع")}</TableHead>
              <TableHead className="p-3 text-center">{t("حد إعادة الطلب")}</TableHead>
              <TableHead className="p-3 text-start">{t("الوحدة")}</TableHead>
              <TableHead className="p-3 text-end">{t("الإجراء الموصى به")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.slice(0, SHOWN).map((r) => {
              const name = named(r.product_name, r.name_en);
              return (
                <TableRow key={r.product_id} className="border-b border-border/40 text-xs last:border-0 hover:bg-muted/30">
                  <TableCell className="p-3 font-semibold text-foreground"><span lang={lang(name)}>{name}</span> <SampleTag show={r.is_demo} /></TableCell>
                  <TableCell className="num p-3 text-center font-bold text-destructive-ink">{r.current_qty == null ? <span className="font-normal text-muted-foreground">{t("لسه ما اتجردش")}</span> : Number(r.current_qty) < 0 ? <Shortage qty={r.current_qty} /> : fq(r.current_qty)}</TableCell>
                  <TableCell className="num p-3 text-center font-bold text-foreground"><Total qty={r.total_qty} /></TableCell>
                  <TableCell className="num p-3 text-center text-muted-foreground">{Number(r.reorder_point) > 0 ? fq(r.reorder_point) : t("مفيش حد")}</TableCell>
                  <TableCell className="p-3 text-muted-foreground"><span lang={lang(unitName(r.unit, en))}>{unitName(r.unit, en)}</span></TableCell>
                  <TableCell className="p-3 text-end">
                    <Link to={to(r)} className={cn(buttonVariants({ variant: "ghost", size: "sm" }), "h-7 gap-1 text-xs text-primary")}>
                      {action}
                      <ArrowUpRight aria-hidden="true" className="size-3" />
                    </Link>
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </div>}>
        <ListRows label={action}>
          {rows.slice(0, SHOWN).map((r) => {
            const name = named(r.product_name, r.name_en);
            return (
              <ListRow key={r.product_id} title={<span lang={lang(name)}>{name}</span>} wholeName
                       amount={r.current_qty == null ? <span className="text-[13px] font-normal text-muted-foreground">{t("لسه ما اتجردش")}</span>
                         : Number(r.current_qty) < 0 ? <Shortage qty={r.current_qty} /> : <bdi>{fq(r.current_qty)} <span lang={lang(unitName(r.unit, en))}>{unitName(r.unit, en)}</span></bdi>}
                       details={[r.is_demo && <SampleTag show />, <>{t("كل الفروع")} <Total qty={r.total_qty} /></>, Number(r.reorder_point) > 0 && <>{t("حد إعادة الطلب")} <span className="num">{fq(r.reorder_point)}</span></>]}
                       aside={<RowAction aria-label={`${action}: ${name}`} onClick={() => go(to(r))}>{action}</RowAction>} />
            );
          })}
        </ListRows>
      </ResponsiveList>
      {rows.length > SHOWN && <p className="m-0 border-t border-border/40 p-3 text-xs text-muted-foreground">{tf("و{n} أصناف تانية", { n: rows.length - SHOWN })}</p>}
    </div>
  );
}

/** `uncounted`: how many products of the branch nobody counted, which can't be known to be short; `onUncounted` opens them. */
export function LowStockList({ wid, uncounted, onUncounted }: { wid: string; uncounted: number; onUncounted: () => void }) {
  const { tenantTo } = useTenantNav();
  const { t, tf } = useErpText();
  const sends = useAuth((s) => s.can)("operations");
  const q = useLowStock(wid);

  if (q.isLoading) {
    return (
      <div className="flex flex-col gap-2" aria-busy="true">
        <Skeleton className="h-10 w-full rounded-lg" />
        {Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-12 w-full rounded-lg" />)}
      </div>
    );
  }
  if (q.isError) return <ErrorBox message={(q.error as Error).message} onRetry={() => q.refetch()} />;

  const low = (q.data ?? []).filter((r) => r.state === "low");
  const out = (q.data ?? []).filter((r) => r.state === "out_here");
  const near = (q.data ?? []).filter((r) => r.state === "low_here");
  const clear = !(q.data ?? []).length;
  const move = (r: LowStockRow) => tenantTo(sends ? `/inventory/transfers/new?to=${wid}&product=${r.product_id}` : "/inventory/adjustments");
  return (
    <div className="flex flex-col gap-6">
      {clear && uncounted > 0 ? (
        <Empty text={t("مفيش حاجة ناقصة في اللي اتجرد")} hint={t("الأصناف اللي لسه ما اتجردتش محدش يعرف باقي منها كام")}
          action={<button type="button" onClick={onUncounted} className={cn(buttonVariants({ variant: "outline" }), "max-md:h-11")}>{tf("لسه ما اتجردش: {n}", { n: uncounted })}</button>} />
      ) : clear ? (
        <Empty text={t("لا توجد أصناف تحت حد الطلب")} hint={t("كل صنف رصيده في كل الفروع أعلى من حد إعادة الطلب، أو متوفر لو ملوش حد")} />
      ) : low.length > 0 && (
        <section aria-label={t("نواقص المخزون")} className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-900 dark:text-amber-200">
            <span className="flex items-center gap-2 font-medium">
              <AlertTriangle aria-hidden="true" className="size-4 shrink-0 text-amber-600 dark:text-amber-400" />
              {tf("أصناف وصلت لحد إعادة الطلب أو نفدت في كل الفروع وتحتاج أمر شراء: {n}", { n: low.length })}
            </span>
            <Link to={tenantTo("/purchases/suggestions")} className={cn(buttonVariants({ variant: "outline", size: "sm" }), "h-7 border-amber-500/30 bg-card text-xs max-md:h-11 max-md:text-sm")}>
              {t("اقتراحات الشراء")}
            </Link>
          </div>
          <Rows rows={low} action={t("طلب توريد")} to={() => tenantTo("/purchases/suggestions")} />
        </section>
      )}
      {out.length > 0 && (
        <section aria-label={t("خلص في الفرع ده")} className="flex flex-col gap-3">
          <div>
            <h3 className="m-0 text-sm font-bold text-foreground">{t("خلص في الفرع ده")} <span className="num text-muted-foreground">({out.length})</span></h3>
            <p className="m-0 mt-1 text-xs text-muted-foreground">
              {t("مفيش منها في الفرع ده وموجودة في فروع تانية: حوّل منها بدل ما تشتري.")}
            </p>
          </div>
          <Rows rows={out} action={t("تحويل للفرع")} to={move} />
        </section>
      )}
      {near.length > 0 && (
        <section aria-label={t("قرّب يخلص في الفرع ده")} className="flex flex-col gap-3">
          <div>
            <h3 className="m-0 text-sm font-bold text-foreground">{t("قرّب يخلص في الفرع ده")} <span className="num text-muted-foreground">({near.length})</span></h3>
            <p className="m-0 mt-1 text-xs text-muted-foreground">{t("وصلت لحد الطلب في الفرع ده، والفروع مع بعض فيها كفاية: حوّل منها بدل ما تشتري.")}</p>
          </div>
          <Rows rows={near} action={t("تحويل للفرع")} to={move} />
        </section>
      )}
    </div>
  );
}
