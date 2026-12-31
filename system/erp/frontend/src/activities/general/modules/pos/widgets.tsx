// POS dashboard widgets (manifest "widgets"): the branch's shift and the latest invoices.
import { useHasKeys } from "@/lib/keyboard";
import { Link } from "react-router-dom";
import { Clock, Receipt, ShoppingCart } from "lucide-react";
import { ListRow, ListRows, ResponsiveList } from "@/components/app/list";
import { ListState, Money, StatusBadge, TableShell } from "@/components/app/shared";
import { Button } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/kit/table";
import { formatDateTime } from "@/lib/format";
import { useAuth } from "@/stores/auth";
import { useBranch } from "@app/components/AppShell";
import { useBranchView } from "@app/components/branchView";
import { KpiCard, PanelCard } from "@app/framework/widgets";
import { useErpText } from "@app/lib/erpStrings";
import { useSelling } from "@app/lib/selling";
import { useTenantNav } from "@app/lib/tenant";
import { owedOn, statusLabel } from "../sales/lib";
import "../sales/salesStrings";
import { useCurrentShift, useOpenShifts, useRecentSales } from "./api";
import { SampleTag } from "@app/components/SampleTag";
import "./widgetStrings";

/** Over several branches: how many shifts are open, and where. One person's own shift says nothing about them. */
function OpenShifts() {
  const { t, tf, en } = useErpText();
  const { nameOf } = useBranchView();
  const { tenantTo } = useTenantNav();
  const shifts = useOpenShifts(true);
  const where = [...new Set((shifts.data ?? []).map((s) => nameOf(s.warehouse_id)).filter(Boolean))] as string[];
  const named = where.slice(0, 2).join(en ? ", " : "، ");
  return (
    <KpiCard
      label={t("الورديات المفتوحة")}
      icon={Clock}
      footer={
        <div className="flex w-full items-center justify-between gap-2">
          <span className="truncate">{shifts.isError ? t("تعذر معرفة حالتها الآن") : !where.length ? (shifts.isPending ? "" : t("لا توجد وردية مفتوحة"))
            : where.length > 2 ? tf("{names} و{n} غيرهم", { names: named, n: where.length - 2 }) : named}</span>
          <Link to={tenantTo("/shifts")} className="shrink-0 font-bold text-primary hover:underline max-sm:-my-3 max-sm:py-3.5">{t("الورديات ←")}</Link>
        </div>
      }
    >
      {shifts.isPending ? <Skeleton className="h-8 w-16" /> : <span className="num text-3xl font-black text-foreground">{shifts.isError ? "—" : shifts.data.length}</span>}
    </KpiCard>
  );
}

/** Who has no «الورديات» is given their own shifts only, so their card stays about their own. */
export function ShiftStatus() {
  const { all } = useBranchView();
  const can = useAuth((s) => s.can);
  return all && can("shifts") ? <OpenShifts /> : <MyShift />;
}

function MyShift() {
  const { t } = useErpText();
  const { branchId } = useBranch();
  const shift = useCurrentShift(branchId);
  const { tenantTo } = useTenantNav();
  return (
    <KpiCard
      label={t("حالة الوردية")}
      icon={Clock}
      footer={
        <div className="flex w-full items-center justify-between gap-2">
          <span className="truncate">{shift.data ? formatDateTime(shift.data.started_at) : shift.isError ? t("تعذر معرفة حالتها الآن") : t("لا توجد وردية مفتوحة")}</span>
          <Link to={tenantTo("/shifts")} className="shrink-0 font-bold text-primary hover:underline max-sm:-my-3 max-sm:py-3.5">
            {shift.data || shift.isError ? t("إدارة الوردية ←") : t("فتح وردية ←")}
          </Link>
        </div>
      }
    >
      {shift.isLoading ? (
        <Skeleton className="h-6 w-28" />
      ) : shift.data ? (
        <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-xs font-bold text-emerald-600 dark:text-emerald-400">
          <span className="size-2 animate-pulse rounded-full bg-emerald-500" />
          {t("الوردية نشطة")}
        </span>
      ) : shift.isError ? (
        <span className="inline-flex items-center gap-1.5 rounded-full bg-muted px-2.5 py-0.5 text-xs font-bold text-muted-foreground">
          {t("غير معروفة")}
        </span>
      ) : (
        <span className="inline-flex items-center gap-1.5 rounded-full bg-muted px-2.5 py-0.5 text-xs font-bold text-muted-foreground">
          {t("الوردية مغلقة")}
        </span>
      )}
    </KpiCard>
  );
}

export function RecentSales() {
  const { t, lang, en } = useErpText();
  const { asked, all, nameOf } = useBranchView();
  const recent = useRecentSales(7, asked);
  const keys = useHasKeys();
  const sell = useSelling(useBranch().branchId);
  const till = !sell || sell.to === "/pos";
  const Icon = sell?.icon ?? ShoppingCart;
  const { tenantTo } = useTenantNav();
  const rows = recent.data ?? [];
  return (
    <PanelCard
      label={t("أحدث الفواتير والعمليات")}
      icon={Receipt}
      action={
        <Button variant="ghost" size="sm" nativeButton={false} render={<Link to={tenantTo("/sales")} />} className="text-xs text-muted-foreground hover:text-foreground">
          {t("عرض السجل كاملاً ←")}
        </Button>
      }
    >
      <ListState
        status={recent.isPending ? "loading" : recent.isError ? "error" : "ready"}
        isEmpty={rows.length === 0}
        onRetry={() => recent.refetch()}
        emptyTitle={t("لا توجد مبيعات مسجلة")}
        emptyDescription={t(till ? "ستظهر هنا العمليات لحظياً بمجرد إتمام أول بيع عبر الكاشير." : "أول ما حد يدفع، فاتورته هتظهر هنا.")}
        emptyAction={
          <Button nativeButton={false} render={<Link to={tenantTo(sell?.to ?? "/pos")} />} size="sm">
            <Icon data-icon="inline-start" className="size-3.5" />
            {till ? t("ابدأ البيع الآن") : en ? sell.label_en : sell.label}{keys ? " [F2]" : ""}
          </Button>
        }
      >
        {/* The panel is narrow on a computer too: only a phone gets the rows. */}
        <ResponsiveList tableFrom={400} table={<TableShell>
          <Table>
            <TableHeader>
              <TableRow className="border-b border-border/60 text-[11px]">
                <TableHead>{t("رقم الفاتورة")}</TableHead>
                <TableHead>{t("العميل")}</TableHead>
                {all && <TableHead>{t("الفرع")}</TableHead>}
                <TableHead className="text-end">{t("الإجمالي")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((inv) => (
                <TableRow key={inv.id} className="text-xs transition-colors hover:bg-secondary/30">
                  <TableCell>
                    <span className="flex flex-col items-start">
                      <span className="num font-mono font-bold text-foreground">{inv.invoice_number}</span>
                      <span className="num text-[11px] text-muted-foreground">{formatDateTime(inv.created_at)}</span>
                    </span>
                  </TableCell>
                  {/* The name takes what the other two leave, on two lines at most: the table never outgrows its box. */}
                  <TableCell className="w-full max-w-0 whitespace-normal text-muted-foreground">
                    <span className="flex flex-col items-start gap-0.5">
                      {inv.customer_name ? <span dir="auto" className="line-clamp-2 max-w-full" title={inv.customer_name} lang={lang(inv.customer_name)}>{inv.customer_name}</span>
                        : t("عميل نقدي")}
                      <SampleTag show={inv.is_demo} />
                    </span>
                  </TableCell>
                  {all && <TableCell className="whitespace-nowrap text-muted-foreground">{nameOf(inv.warehouse_id ?? "")}</TableCell>}
                  <TableCell className="text-end">
                    <span className="flex flex-col items-end gap-1">
                      <span className="font-mono font-black text-foreground"><Money value={Number(inv.net_total)} /></span>
                      <StatusBadge status={statusLabel(inv)} label={t(statusLabel(inv))} />
                    </span>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableShell>}>
          <ListRows label={t("أحدث الفواتير والعمليات")}>
            {rows.map((inv) => (
              <ListRow key={inv.id} wholeName title={inv.customer_name ? <span lang={lang(inv.customer_name)}>{inv.customer_name}</span> : t("عميل نقدي")}
                       amount={<Money value={Number(inv.net_total)} className={inv.status === "cancelled" ? "font-normal text-muted-foreground line-through" : ""} />}
                       details={[inv.is_demo && <SampleTag show />, <bdi className="num">{inv.invoice_number}</bdi>, formatDateTime(inv.created_at), all && nameOf(inv.warehouse_id ?? "")]}
                       aside={Number(owedOn(inv)) > 0 ? <StatusBadge status="متبقي" tone="warning" label={t("متبقي")} /> : t(statusLabel(inv))} />
            ))}
          </ListRows>
        </ResponsiveList>
      </ListState>
    </PanelCard>
  );
}
