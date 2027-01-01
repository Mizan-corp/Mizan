// Reporting: the screens' logic that isn't drawing (tested in __tests__/lib.test.ts): labels, and
// the rows each report exports or prints. Money arrives as decimal strings and is added up with
// Decimal; the export cells are numbers (two decimals in CSV and print).
import { D, dayMonth, daysFrom, monthYear } from "@/lib/format";
import { type Cell, SOURCE_LABEL } from "@activities/general/modules/accounting/lib";
import type { AgingSide, Bucket, CashFlowReport, OwnLine, ProfitReport } from "./api";

/** The last day of a periodic ledger's week, which comes as its first ("2026-12-26", a Saturday); null for a month or a year. */
const weekEnd = (period: string): string | null => (/^\d{4}-\d{2}-\d{2}$/.test(period) ? daysFrom(period, 6) : null);

/** A period of the periodic ledger in words: «ديسمبر 2026», and a week by its days, «19 إلى 25 ديسمبر 2026». A year as it comes. */
export function periodName(period: string, en: boolean): string {
  if (/^\d{4}-\d{2}$/.test(period)) return monthYear(`${period}-01`);
  const to = weekEnd(period);
  if (!to) return period;
  const start = period.slice(0, 7) === to.slice(0, 7) ? String(Number(period.slice(8)))
    : period.slice(0, 4) === to.slice(0, 4) ? dayMonth(period) : `${dayMonth(period)} ${period.slice(0, 4)}`;
  return `${start} ${en ? "to" : "إلى"} ${dayMonth(to)} ${to.slice(0, 4)}`;
}

/** The same in the CSV: a week's first and last day. */
export const periodCell = (period: string): string => [period, weekEnd(period)].filter(Boolean).join(" – ");

/** Today's change against yesterday in percent, with its sign; null with nothing to compare against
 * (yesterday was nothing, or below zero after returns), where a percent would mislead (sf10). */
export function changeFromYesterday(today: number, yesterday: number): number | null {
  if (!(yesterday > 0) || !Number.isFinite(today)) return null;
  return ((today - yesterday) / yesterday) * 100;
}

/** A change in percent with its sign and one decimal at most: "-200%", "+12.3%", "0%". */
export function changeText(change: number): string {
  const rounded = Math.round(change * 10) / 10;
  if (rounded === 0) return "0%";
  return `${rounded > 0 ? "+" : "-"}${Math.abs(rounded)}%`;
}

export const BUCKETS: Bucket[] = ["0-30", "30-60", "60-90", "90+"];
/** An age in words: two numbers with a dash between them turn round beside Arabic. */
export const BUCKET_LABEL: Record<Bucket, string> = { "0-30": "حتى 30 يوم", "30-60": "30 إلى 60 يوم", "60-90": "60 إلى 90 يوم", "90+": "أكثر من 90 يوم" };
/** The CSV's headings, which stay as they were for whoever reads them in a sheet of their own. */
export const BUCKET_CSV: Record<Bucket, string> = { "0-30": "حتى 30 يوماً", "30-60": "30–60", "60-90": "60–90", "90+": "أكثر من 90" };

/** What moved the money, by the ledger's source (and the documents' names for the same things). */
export const FLOW_LABEL: Record<string, string> = {
  ...SOURCE_LABEL,
  sale: "مبيعات محصلة", sale_return: "مرتجعات مبيعات مدفوعة", customer_payment: "تحصيلات من العملاء",
  held_payment: "مبالغ مدفوعة قبل الفاتورة", held_back: "ردّ مبالغ مدفوعة قبل الفاتورة",
  purchase: "مشتريات مدفوعة", purchase_return: "مرتجعات مشتريات مستردة", supplier_tx: "مدفوعات الموردين",
  purchase_no_supplier: "مشتريات نقدي من غير مورد",
  expense: "المصروفات", payroll: "الرواتب", hr_advance: "سلف الموظفين", drawer_tx: "حركات الأدراج اليدوية",
  safe_movement: "إيداعات وسحوبات يدوية بالخزائن", wallet_movement: "تسويات المحافظ", shift: "فروق إغلاق الورديات",
  manual: "قيود يدوية",
};

export const MONEY_KIND: Record<string, string> = { safe: "خزنة / بنك", wallet: "محفظة", drawer: "درج كاشير", default_bank: "بنك افتراضي" };

export const METHOD_LABEL: Record<string, string> = {
  cash: "كاش", card: "كارت", bank: "تحويل بنكي", cheque: "شيك", wallet: "محفظة", credit: "آجل", held: "مدفوع قبل كده",
};

/** A money string as an export cell. */
export const n = (v: string | number | null | undefined): number => Number(D(v ?? 0).toFixed(2));

export function flowLabel(key: string): string {
  return FLOW_LABEL[key] ?? key;
}

/** The labels below are given in the ERP's language by the screen's `t`; Arabic without one. */
type Say = (ar: string) => string;
const arabic: Say = (ar) => ar;

/** `opens`: what is behind it; `without_cost`: how many products in it have no known cost. */
export interface ProfitRow { label: string; amount: string; kind: "line" | "result"; opens?: OwnLine | "late_cost"; without_cost?: number }

export const LATE_COST = "تكلفة بضاعة اتباعت في شهور مقفولة";

/** The income statement's lines of the profit report, in order; `en`: an account by its English name. */
export function profitRows(p: ProfitReport, t: Say = arabic, en = false): ProfitRow[] {
  const surplus = p.stock_surplus?.amount ?? "0";
  const other = D(p.other_income).minus(surplus);
  return [
    { label: t("المبيعات (بدون الضريبة)"), amount: p.total_revenue, kind: "line" },
    { label: t("مرتجعات المبيعات"), amount: D(p.total_returns).neg().toFixed(2), kind: "line" },
    { label: t("صافي المبيعات"), amount: p.net_revenue, kind: "result" },
    { label: t("تكلفة البضاعة المباعة"), amount: D(p.late_cost?.amount ?? 0).minus(p.total_cogs).toFixed(2), kind: "line" },
    ...(p.late_cost ? [{ label: t(LATE_COST), amount: D(p.late_cost.amount).neg().toFixed(2), kind: "line" as const, opens: "late_cost" as const }] : []),
    { label: t("مجمل الربح"), amount: p.gross_profit, kind: "result" },
    ...(p.uncosted?.products ? [{ label: t("منه مبيعات من غير تكلفة"), amount: p.uncosted.sales, kind: "line" as const }] : []),
    ...p.expenses_detail.map((e) => ({ label: (en && e.note_en) || t(e.note), amount: D(e.amount).neg().toFixed(2), kind: "line" as const,
      ...(e.opens ? { opens: e.opens, without_cost: e.without_cost } : {}) })),
    ...(p.stock_surplus ? [{ label: t("بضاعة زادت عن المسجل"), amount: surplus, kind: "line" as const, opens: "surplus" as const, without_cost: p.stock_surplus.without_cost }] : []),
    ...(other.isZero() ? [] : [{ label: t("إيرادات أخرى"), amount: other.toFixed(2), kind: "line" as const }]),
    { label: t(D(p.net_profit).gte(0) ? "صافي الربح" : "صافي الخسارة"), amount: p.net_profit, kind: "result" },
  ];
}

/** An amount behind a line, with the line's sign: what lowers the profit is below zero. Only stock found over the record is income. */
export const behindAmount = (line: OwnLine, value: string): string => (line === "surplus" ? D(value) : D(value).neg()).toFixed(2);

/** What the card of the costs says beside its total, so gross less it is the net: whether losses are in it, and what came in
 * besides the sales, each with its words. */
export function costCard(p: ProfitReport): { losses: boolean; besides: { text: string; amount: string }[] } {
  const surplus = D(p.stock_surplus?.amount ?? "0");
  return {
    losses: p.expenses_detail.some((e) => e.opens && !D(e.amount).isZero()),
    besides: [{ text: "وزيادة في المخزون: {amount}", amount: surplus }, { text: "وإيرادات أخرى: {amount}", amount: D(p.other_income).minus(surplus) }]
      .filter((x) => !x.amount.isZero()).map((x) => ({ ...x, amount: x.amount.toFixed(2) })),
  };
}

export function cashFlowRows(cf: CashFlowReport, t: Say = arabic): Cell[][] {
  const rows: Cell[][] = cf.lines.map((l) => [t(flowLabel(l.key)), n(l.in), n(l.out), n(l.net)]);
  rows.push([t("الإجمالي"), n(cf.total_in), n(cf.total_out), n(cf.net_cash_flow)]);
  if (cf.opening_balance != null) {
    rows.unshift([t("رصيد النقدية أول المدة"), null, null, n(cf.opening_balance)]);
    rows.push([t("رصيد النقدية آخر المدة"), null, null, n(cf.closing_balance)]);
  }
  return rows;
}

export function agingRows(side: AgingSide, t: Say = arabic): Cell[][] {
  const rows: Cell[][] = side.items.map((p) => [p.name, ...BUCKETS.map((b) => n(p.buckets[b])), n(p.total_debt)]);
  rows.push([t("الإجمالي"), ...BUCKETS.map((b) => n(side.totals[b])), n(side.totals.total)]);
  return rows;
}

/** The share of a bucket in the total, in percent (0 when nothing is owed). */
export function bucketShare(side: AgingSide, b: Bucket): number {
  const total = D(side.totals.total);
  return total.isZero() ? 0 : Number(D(side.totals[b]).div(total).times(100).toFixed(1));
}

/** The first of this month and today, in Egypt (the server's days). */
export function monthToDate(now: Date = new Date()): { from: string; to: string } {
  const to = new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Cairo", year: "numeric", month: "2-digit", day: "2-digit" }).format(now);
  return { from: `${to.slice(0, 8)}01`, to };
}
