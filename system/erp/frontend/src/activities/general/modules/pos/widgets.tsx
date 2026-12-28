// POS dashboard widgets (manifest "widgets"): the branch's shift and the latest invoices.
import { useHasKeys } from "@/lib/keyboard";
import { Link } from "react-router-dom";
import { Clock, Receipt, ShoppingCart } from "lucide-react";
import { ListState, Money, StatusBadge, TableShell } from "@/components/app/shared";
import { Button } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/kit/table";
import { formatDateTime } from "@/lib/format";
import { useBranch } from "@app/components/AppShell";
import { KpiCard, PanelCard } from "@app/framework/widgets";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import { statusLabel } from "../sales/lib";
import "../sales/salesStrings";
import { useCurrentShift, useRecentSales } from "./api";
import { SampleTag } from "@app/components/SampleTag";
import "./widgetStrings";

export function ShiftStatus() {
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
          <span className="truncate font-mono">{shift.data ? formatDateTime(shift.data.started_at) : shift.isError ? t("تعذر معرفة حالتها الآن") : t("لا توجد وردية مفتوحة")}</span>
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
  const { t, lang } = useErpText();
  const recent = useRecentSales(7);
  const keys = useHasKeys();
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
        status={recent.isLoading ? "loading" : recent.isError ? "error" : "ready"}
        isEmpty={rows.length === 0}
        onRetry={() => recent.refetch()}
        emptyTitle={t("لا توجد مبيعات مسجلة")}
        emptyDescription={t("ستظهر هنا العمليات لحظياً بمجرد إتمام أول بيع عبر الكاشير.")}
        emptyAction={
          <Button nativeButton={false} render={<Link to={tenantTo("/pos")} />} size="sm">
            <ShoppingCart data-icon="inline-start" className="size-3.5" />
            {t("ابدأ البيع الآن")}{keys ? " [F2]" : ""}
          </Button>
        }
      >
        <TableShell>
          <Table>
            <TableHeader>
              <TableRow className="border-b border-border/60 text-[11px]">
                <TableHead>{t("رقم الفاتورة")}</TableHead>
                <TableHead>{t("العميل")}</TableHead>
                <TableHead className="text-end">{t("الإجمالي")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((inv) => (
                <TableRow key={inv.id} className="text-xs transition-colors hover:bg-secondary/30">
                  <TableCell>
                    <span className="flex flex-col items-start">
                      <span className="num font-mono font-bold text-foreground">{inv.invoice_number}</span>
                      <span className="num font-mono text-[11px] text-muted-foreground">{formatDateTime(inv.created_at)}</span>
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
        </TableShell>
      </ListState>
    </PanelCard>
  );
}
