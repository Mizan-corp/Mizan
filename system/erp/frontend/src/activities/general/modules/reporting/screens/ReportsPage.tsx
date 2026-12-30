/**
 * PAGE CONTRACT
 * Page: التقارير (/reports)
 * User: المدير والمحاسب (reports؛ التقارير المالية بصلاحية reports:finance)
 * Purpose: المبيعات (يومي، شهري، الأكثر مبيعاً، حسب الكاشير، حسب حقل مخصص)، دفتر اليوم والدفتر الدوري،
 * والتقارير المالية: الأرباح، التدفق النقدي، أعمار الديون، ونظرة عامة على الشركة. كلها بفلاتر الفترة والفرع
 * (حيث يأخذها التقرير)، وتصدير وطباعة.
 */
import { useState } from "react";
import { useScrollRow } from "@/lib/useScrollRow";
import { useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, XAxis, YAxis } from "recharts";
import { CalendarRange, Download, Globe, Printer, Receipt } from "lucide-react";
import { api } from "@/lib/api";
import { countForm, type CountForms } from "@app/lib/countForm";
import { printDocument } from "@app/lib/documents";
import { useErpText } from "@app/lib/erpStrings";
import { useDownload } from "@app/lib/useDownload";
import { qty as fq } from "@/lib/format";
import { ListRow, ListRows, ResponsiveList } from "@/components/app/list";
import { Money, Num, PageHeader, StatCard, TableShell } from "@/components/app/shared";
import { Button } from "@/components/kit/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/kit/card";
import { type ChartConfig, ChartContainer, ChartTooltip, ChartTooltipContent } from "@/components/kit/chart";
import { Input, Select } from "@/components/ui";
import { Skeleton } from "@/components/kit/skeleton";
import { Spinner } from "@/components/kit/spinner";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/kit/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/kit/tabs";
import { Empty, ErrorBox } from "@/components/ui";
import { useAuth } from "@/stores/auth";
import type { Range } from "@activities/general/modules/accounting/components/shared";
import { AgingView, CashFlowView, OverviewView, ProfitView } from "@activities/general/modules/reporting/components/FinanceReports";
import { DailyItemsView, PeriodicLedgerView } from "@activities/general/modules/reporting/components/LedgerReports";
import { monthToDate } from "@activities/general/modules/reporting/lib";
import { CustomFieldReport } from "./CustomFieldReport";
import "../reportsStrings";

interface Warehouse { id: string; name: string }
// Sales figures are after every discount, without VAT, less the returns made in the period. Money
// comes as decimal strings (REP-15).
interface SalesTotals {
  total_sales: string; goods_sales: string; delivery_sales: string; website_sales: string; website_invoice_count: number;
  gross_sales: string; returns_total: string; invoice_count: number; returns_count: number }
interface DailyRow extends SalesTotals { date: string; discounts_total: string }
interface MonthlyRow extends SalesTotals { year: number; month: number; discounts_total: string }
interface TopProduct { product_id: string; product_name: string; unit: string | null; qty: number; revenue: string }
interface CashierRow { cashier_id: string; cashier_name: string; invoice_count: number; gross_sales: string; returns_total: string; total_sales: string; discounts_total: string }

const INVOICES: CountForms = ["فاتورة واحدة", "فاتورتين", "{n} فواتير", "{n} فاتورة"];

// The local calendar day (toISOString would give the UTC day, wrong after midnight in Cairo).
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const daysAgo = (n: number) => { const d = new Date(); d.setDate(d.getDate() - n); return iso(d); };

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <label className="text-xs font-medium text-muted-foreground">{label}</label>
      {children}
    </div>
  );
}

const TABS = [
  { key: "daily", label: "يومي", perm: "reports" },
  { key: "monthly", label: "شهري", perm: "reports" },
  { key: "top", label: "الأكثر مبيعاً", perm: "reports" },
  { key: "cashier", label: "حسب الكاشير", perm: "reports" },
  { key: "fields", label: "حسب حقل مخصص", perm: "reports" },
  { key: "items", label: "دفتر اليوم", perm: "reports" },
  { key: "periodic", label: "الدفتر الدوري", perm: "reports" },
  { key: "profit", label: "الأرباح", perm: "reports:finance" },
  { key: "cashflow", label: "التدفق النقدي", perm: "reports:finance" },
  { key: "aging", label: "أعمار الديون", perm: "reports:finance" },
  { key: "overview", label: "نظرة عامة", perm: "reports:finance", allBranches: true },
] as const;

/** Website orders bring delivery fees: they are in the sales, but they aren't goods. */
function GoodsAndDelivery({ of }: { of: SalesTotals }) {
  const { t } = useErpText();
  return <><bdi>{t("بضاعة")} <Money value={Number(of.goods_sales)} /></bdi> · <bdi>{t("توصيل")} <Money value={Number(of.delivery_sales)} /></bdi></>;
}
const goodsAndDelivery = (sales?: SalesTotals) => (Number(sales?.delivery_sales ?? 0) ? <GoodsAndDelivery of={sales!} /> : undefined);
function WebsiteCard({ of }: { of?: SalesTotals }) {
  const { t, tf } = useErpText();
  const count = of?.website_invoice_count;
  if (!count) return null;
  return <StatCard label={t("منها من الموقع")} icon={Globe} value={<Money value={Number(of.website_sales)} />} hint={tf(INVOICES[countForm(count)], { n: count.toLocaleString("en-US") })} />;
}

export default function ReportsPage() {
  const { en, t, lang } = useErpText();
  const [params, setParams] = useSearchParams();
  const can = useAuth((s) => s.can);
  const now = new Date();
  const chartConfig = { revenue: { label: t("الإيراد"), color: "var(--chart-1)" } } satisfies ChartConfig;
  const [targetDate, setTargetDate] = useState(iso(now));
  const [year, setYear] = useState(now.getFullYear());
  const [month, setMonth] = useState(now.getMonth() + 1);
  const [from, setFrom] = useState(daysAgo(13));
  const [making, download, asks] = useDownload();
  const [to, setTo] = useState(iso(now));
  const [wid, setWid] = useState("");
  // Without "supervise" (or reports:finance) the server limits every report to the user's own branches.
  const allBranches = useAuth((s) => Boolean(s.user?.is_manager) || s.can("supervise") || s.can("reports:finance"));
  const tabs = TABS.filter((t) => can(t.perm) && (!("allBranches" in t) || allBranches));
  const tab = tabs.find((t) => t.key === params.get("tab"))?.key ?? "daily";
  const setTab = (key: string) => setParams((p) => { p.set("tab", key); return p; }, { replace: true });
  const tabRow = useScrollRow<HTMLDivElement>(tab);
  const [range, setRange] = useState<Range>(() => ({ ...monthToDate(), warehouse_id: "" }));
  const [itemsDay, setItemsDay] = useState(iso(now));

  const wh = useQuery({ queryKey: ["warehouses"], queryFn: () => api.get<Warehouse[]>("/stock/warehouses") });

  const daily = useQuery({
    queryKey: ["rep-daily", targetDate, wid],
    queryFn: () => api.get<DailyRow>("/reports/sales/daily", { target_date: targetDate, warehouse_id: wid || undefined }),
    enabled: tab === "daily",
  });
  const monthly = useQuery({
    queryKey: ["rep-monthly", year, month, wid],
    queryFn: () => api.get<MonthlyRow>("/reports/sales/monthly", { year, month, warehouse_id: wid || undefined }),
    enabled: tab === "monthly",
  });
  const top = useQuery({
    queryKey: ["rep-top", from, to, wid],
    queryFn: () => api.get<TopProduct[]>("/reports/sales/top-products", { from_date: from, to_date: to, limit: 12, warehouse_id: wid || undefined }),
    enabled: tab === "top",
  });
  const byCashier = useQuery({
    queryKey: ["rep-cashier", from, to, wid],
    queryFn: () => api.get<CashierRow[]>("/reports/sales/by-cashier", { from_date: from, to_date: to, warehouse_id: wid || undefined }),
    enabled: tab === "cashier",
  });

  const branchSelect = (
    <Select className="w-auto min-w-36" value={wid} onChange={(e) => setWid(e.target.value)}>
      <option value="">{allBranches ? t("كل الفروع") : t("فروعي")}</option>
      {wh.data?.map((w) => <option key={w.id} value={w.id} lang={lang(w.name)}>{w.name}</option>)}
    </Select>
  );

  const printWid = wid || wh.data?.[0]?.id;
  const printInventory = () => {
    if (!printWid) return;
    void printDocument("/reports/inventory/print", { warehouse_id: printWid });
  };

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title={t("التقارير")}
        description={t("المبيعات والدفاتر والأرباح والتدفق النقدي والديون")}
        actions={
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" className={making && "disabled:opacity-100"} disabled={!!making} onClick={() => void download("/export/sales", { from_date: from, to_date: to, warehouse_id: wid || undefined }, "sales.xlsx")}>
              {making ? <Spinner data-icon="inline-start" aria-hidden /> : <Download data-icon="inline-start" />}
              {making ?? t("تصدير المبيعات (Excel)")}
            </Button>
            {asks}
            <Button variant="outline" disabled={!printWid} onClick={printInventory}>
              <Printer data-icon="inline-start" />
              {t("تقرير الجرد")}
            </Button>
          </div>
        }
      />

      <Tabs value={tab} onValueChange={setTab}>
        {/* One row that scrolls; with a mouse its bar shows, as there is no swiping. */}
        <TabsList ref={tabRow} className="h-auto! max-w-full justify-start overflow-x-auto [scrollbar-width:thin] *:h-9 *:min-w-11 *:flex-none *:px-3 max-md:*:h-11 pointer-coarse:[scrollbar-width:none] pointer-coarse:*:h-11">
          {tabs.map((x) => <TabsTrigger key={x.key} value={x.key}>{en && x.key === "items" ? "Day book" : t(x.label)}</TabsTrigger>)}
        </TabsList>
      </Tabs>

      {tab === "daily" && (
        <div className="flex flex-col gap-6">
          <Card className="flex-row flex-wrap items-end gap-3 p-4">
            <Field label={en ? "Day" : "اليوم"}>
              <Input type="date" className="num w-44" value={targetDate} onChange={(e) => setTargetDate(e.target.value)} />
            </Field>
            <Field label={t("الفرع")}>{branchSelect}</Field>
          </Card>
          {daily.isLoading ? (
            <div className="grid gap-4 sm:grid-cols-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-28 rounded-xl" />)}</div>
          ) : daily.isError ? (
            <ErrorBox message={(daily.error as Error).message} onRetry={() => daily.refetch()} />
          ) : (
            <div className="grid gap-4 sm:grid-cols-3">
              <StatCard label={t("صافي المبيعات")} icon={Receipt} value={<Money value={Number(daily.data?.total_sales ?? 0)} />} hint={goodsAndDelivery(daily.data)} />
              <StatCard label={t("عدد الفواتير")} icon={CalendarRange} value={<Num value={daily.data?.invoice_count ?? 0} />} />
              <StatCard label={t("المرتجعات")} icon={CalendarRange} value={<Money value={Number(daily.data?.returns_total ?? 0)} />} />
              <StatCard label={t("الخصومات")} icon={Receipt} value={<Money value={Number(daily.data?.discounts_total ?? 0)} />} />
              <WebsiteCard of={daily.data} />
            </div>
          )}
        </div>
      )}

      {tab === "monthly" && (
        <div className="flex flex-col gap-6">
          <Card className="flex-row flex-wrap items-end gap-3 p-4">
            <Field label={t("السنة")}>
              <Input className="num w-28" inputMode="numeric" value={year} onChange={(e) => setYear(Number(e.target.value) || now.getFullYear())} />
            </Field>
            <Field label={t("الشهر")}>
              <Select className="w-auto" value={month} onChange={(e) => setMonth(Number(e.target.value))}>
                {Array.from({ length: 12 }, (_, i) => i + 1).map((m) => <option key={m} value={m}>{m}</option>)}
              </Select>
            </Field>
            <Field label={t("الفرع")}>{branchSelect}</Field>
          </Card>
          {monthly.isLoading ? (
            <div className="grid gap-4 sm:grid-cols-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-28 rounded-xl" />)}</div>
          ) : monthly.isError ? (
            <ErrorBox message={(monthly.error as Error).message} onRetry={() => monthly.refetch()} />
          ) : (
            <div className="grid gap-4 sm:grid-cols-3">
              <StatCard label={t("صافي مبيعات الشهر")} icon={CalendarRange} value={<Money value={Number(monthly.data?.total_sales ?? 0)} />} hint={goodsAndDelivery(monthly.data)} />
              <StatCard label={t("عدد الفواتير")} icon={Receipt} value={<Num value={monthly.data?.invoice_count ?? 0} />} />
              <StatCard label={t("المرتجعات")} icon={Receipt} value={<Money value={Number(monthly.data?.returns_total ?? 0)} />} />
              <StatCard label={t("الخصومات")} icon={Receipt} value={<Money value={Number(monthly.data?.discounts_total ?? 0)} />} />
              <WebsiteCard of={monthly.data} />
            </div>
          )}
        </div>
      )}

      {tab === "top" && (
        <div className="flex flex-col gap-6">
          <Card className="flex-row flex-wrap items-end gap-3 p-4">
            <Field label={t("من")}>
              <Input type="date" className="num w-40" value={from} onChange={(e) => setFrom(e.target.value)} />
            </Field>
            <Field label={t("إلى")}>
              <Input type="date" className="num w-40" value={to} onChange={(e) => setTo(e.target.value)} />
            </Field>
            <Field label={t("الفرع")}>{branchSelect}</Field>
          </Card>
          {top.isLoading ? (
            <Skeleton className="h-72 rounded-xl" />
          ) : top.isError ? (
            <ErrorBox message={(top.error as Error).message} onRetry={() => top.refetch()} />
          ) : !top.data?.length ? (
            <Empty text={t("لا توجد مبيعات في هذه الفترة")} />
          ) : (
            <>
              <Card>
                <CardHeader>
                  <CardTitle>{t("الأكثر مبيعاً — الإيراد")}</CardTitle>
                  <CardDescription>{t("أعلى 12 صنفاً في الفترة المحددة (بعد الخصومات وخصم المرتجعات، بدون الضريبة)")}</CardDescription>
                </CardHeader>
                <CardContent>
                  <ChartContainer config={chartConfig} className="aspect-auto h-80 w-full" dir="ltr">
                    <BarChart data={top.data.map((p, i) => ({ name: p.product_name.slice(0, 18), rank: i + 1, revenue: Number(p.revenue) }))} layout="vertical" margin={{ left: 8, right: 16 }}>
                      <CartesianGrid horizontal={false} />
                      <XAxis type="number" tickLine={false} axisLine={false} tickFormatter={(v: number) => `${v / 1000}k`} />
                      <YAxis type="category" dataKey="name" tickLine={false} axisLine={false} width={130} orientation="right" />
                      <ChartTooltip content={<ChartTooltipContent indicator="line" />} />
                      <Bar dataKey="revenue" fill="var(--color-revenue)" radius={4} barSize={18} />
                    </BarChart>
                  </ChartContainer>
                </CardContent>
              </Card>
              <TableShell>
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>#</TableHead>
                      <TableHead>{t("المنتج")}</TableHead>
                      <TableHead className="text-end">{t("الكمية")}</TableHead>
                      <TableHead className="text-end">{t("الإيراد")}</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {top.data.map((p, i) => (
                      <TableRow key={p.product_id}>
                        <TableCell className="num text-muted-foreground">{i + 1}</TableCell>
                        <TableCell className="w-full max-w-0 truncate font-medium" lang={lang(p.product_name)}>{p.product_name}</TableCell>
                        <TableCell className="num text-end">{fq(p.qty)} <span lang={lang(p.unit)}>{p.unit}</span></TableCell>
                        <TableCell className="num text-end font-semibold">
                          <Money value={Number(p.revenue)} />
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </TableShell>
            </>
          )}
        </div>
      )}

      {tab === "cashier" && (
        <div className="flex flex-col gap-6">
          <Card className="flex-row flex-wrap items-end gap-3 p-4">
            <Field label={t("من")}>
              <Input type="date" className="num w-40" value={from} onChange={(e) => setFrom(e.target.value)} />
            </Field>
            <Field label={t("إلى")}>
              <Input type="date" className="num w-40" value={to} onChange={(e) => setTo(e.target.value)} />
            </Field>
            <Field label={t("الفرع")}>{branchSelect}</Field>
          </Card>
          {byCashier.isLoading ? (
            <div className="flex flex-col gap-2">
              <Skeleton className="h-10 w-full" />
              {Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-12 w-full" />)}
            </div>
          ) : byCashier.isError ? (
            <ErrorBox message={(byCashier.error as Error).message} onRetry={() => byCashier.refetch()} />
          ) : !byCashier.data?.length ? (
            <Empty text={t("لا توجد بيانات")} />
          ) : (
            <ResponsiveList tableFrom={760} table={<TableShell>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{en ? "Cashier" : "الكاشير"}</TableHead>
                    <TableHead className="text-end">{t("عدد الفواتير")}</TableHead>
                    <TableHead className="text-end">{t("المبيعات")}</TableHead>
                    <TableHead className="text-end">{t("المرتجعات")}</TableHead>
                    <TableHead className="text-end">{t("الصافي")}</TableHead>
                    <TableHead className="text-end">{t("خصومات منحها")}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {byCashier.data.map((c) => (
                    <TableRow key={c.cashier_id}>
                      <TableCell className="w-full max-w-0 truncate font-medium" lang={lang(c.cashier_name)}>{c.cashier_name}</TableCell>
                      <TableCell className="num text-end">{c.invoice_count}</TableCell>
                      <TableCell className="num text-end"><Money value={Number(c.gross_sales)} /></TableCell>
                      <TableCell className="num text-end"><Money value={Number(c.returns_total)} /></TableCell>
                      <TableCell className="num text-end font-semibold">
                        <Money value={Number(c.total_sales)} />
                      </TableCell>
                      <TableCell className="num text-end"><Money value={Number(c.discounts_total)} /></TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableShell>}>
              <ListRows label={en ? "Cashier" : "الكاشير"} amountLabel={t("الصافي")}>
                {byCashier.data.map((c) => (
                  <ListRow key={c.cashier_id} title={c.cashier_name} wholeName wholeDetails amount={<Money value={Number(c.total_sales)} />}
                           details={[<>{t("عدد الفواتير")} <span className="num">{c.invoice_count}</span></>,
                                     Number(c.returns_total) !== 0 && <>{t("المبيعات")} <Money value={Number(c.gross_sales)} /></>,
                                     Number(c.returns_total) !== 0 && <>{t("المرتجعات")} <Money value={Number(c.returns_total)} /></>,
                                     Number(c.discounts_total) !== 0 && <>{t("خصومات منحها")} <Money value={Number(c.discounts_total)} /></>]} />
                ))}
              </ListRows>
            </ResponsiveList>
          )}
        </div>
      )}

      {tab === "fields" && <CustomFieldReport from={from} to={to} onFrom={setFrom} onTo={setTo} Field={Field} />}
      {tab === "items" && <DailyItemsView day={itemsDay} onDay={setItemsDay} />}
      {tab === "periodic" && <PeriodicLedgerView />}
      {tab === "profit" && <ProfitView range={range} onRange={setRange} />}
      {tab === "cashflow" && <CashFlowView range={range} onRange={setRange} />}
      {tab === "aging" && <AgingView range={range} onRange={setRange} />}
      {tab === "overview" && <OverviewView range={range} onRange={setRange} />}
    </div>
  );
}
