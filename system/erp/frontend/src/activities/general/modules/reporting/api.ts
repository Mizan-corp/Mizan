// Reporting engine: this module's API calls (paths under /reports), used by its screens and widgets.
// Money comes as decimal strings ("1234.50", REP-15).
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { AskedOf } from "@app/components/branchView";
import type { Uncosted } from "@app/components/UncostedNotice";

export type MoneyStr = string;

export interface DailySales { date: string; total_sales: MoneyStr; total_items: number | string; invoice_count: number; has_samples?: boolean }
export interface MonthlySales { total_sales?: MoneyStr; invoice_count?: number; has_samples?: boolean }
export interface TrendDay { date: string; total_sales: MoneyStr; invoice_count: number; has_samples?: boolean }

export interface ProfitReport {
  from_date: string; to_date: string; source: "ledger" | "operations"; ledger_start: string | null;
  total_revenue: MoneyStr; total_returns: MoneyStr; net_revenue: MoneyStr; total_cogs: MoneyStr; gross_profit: MoneyStr;
  total_expenses: MoneyStr; other_income: MoneyStr; net_profit: MoneyStr; gross_margin: number; net_margin: number;
  /** `opens`: a line that opens what is behind it (what the stock lost, or drawers were short of); `without_cost` products in it have no known cost. */
  expenses_detail: { note: string; note_en?: string | null; amount: MoneyStr; opens?: OwnLine | null; without_cost?: number }[];
  /** What counts found over the record, part of `other_income`. */
  stock_surplus?: { amount: MoneyStr; without_cost: number } | null;
  uncosted?: Uncosted;
  late_cost?: LateCost | null;
  /** The month of the first day is closed: a cost written now counts today, not in it. */
  closed?: boolean;
}

/** Part of `total_cogs`: goods sold in months that were closed before anyone knew their cost, by the month they were sold in ("2026-03"). */
export interface LateCost { amount: MoneyStr; months: { month: string; amount: MoneyStr }[] }

export type StockLine = "loss" | "transfer_loss" | "surplus";
export type OwnLine = StockLine | "shift_shortage";
/** A stock movement behind a line of the profit report; `value` is null when no cost is known. `counted_at`: the day its cost was
 * found, when it counts on that day. */
export interface StockBehind {
  id: string; at: string; counted_at?: string | null; product_id: string; name: string; name_en: string | null; unit: string; branch: string | null; kind: string; ref_type: string | null;
  qty: string; value: MoneyStr | null; note: string | null; by_name: string | null;
  transfer_id: string | null; transfer_number: string | null; stocktake_id: string | null; stocktake_number: number | null;
}
/** What a shift adds to the shortage line, below zero where it was corrected. `ref`: the invoice, the customer, who is owed, or the salaries' month. */
export interface ShiftBehind {
  id: string; shift_id: string | null; kind: "closed" | "late_sale" | "never_taken" | "owed" | "held" | "salary"; at: string; value: MoneyStr; ref: string | null;
  branch: string | null; cashier: string | null; started_at: string | null; closed_at: string | null;
}
export interface BehindPage<T> { items: T[]; total: number; total_value: MoneyStr; page: number; pages: number }

export interface CashFlowLine { key: string; in: MoneyStr; out: MoneyStr; net: MoneyStr }
export interface CashFlowAccount { code: string; name: string; name_en?: string | null; kind: string; opening: MoneyStr; in: MoneyStr; out: MoneyStr; closing: MoneyStr }
export interface CashFlowReport {
  from_date: string; to_date: string; source: "ledger" | "operations"; ledger_start: string | null;
  lines: CashFlowLine[]; total_in: MoneyStr; total_out: MoneyStr; net_cash_flow: MoneyStr;
  opening_balance: MoneyStr | null; closing_balance: MoneyStr | null; accounts: CashFlowAccount[];
  sales_by_method?: Record<string, MoneyStr>;
}

export type Bucket = "0-30" | "30-60" | "60-90" | "90+";
export interface AgingParty {
  id: string; name: string; total_debt: MoneyStr; buckets: Record<Bucket, MoneyStr>;
  invoices?: { invoice: string; date: string; total: MoneyStr; remaining: MoneyStr; bucket: Bucket }[];
}
export interface AgingSide { items: AgingParty[]; totals: Record<Bucket | "total", MoneyStr>; count: number; included?: boolean }
export interface AgingReport { as_of: string; customers: AgingSide; suppliers: AgingSide }

export interface DailyItems {
  date: string;
  items: { product_id: string; name: string; unit: string | null; price: MoneyStr; qty: number; total: MoneyStr; returns: MoneyStr }[];
  expenses: { note: string; total: MoneyStr }[];
}
export interface PeriodRow { period: string; income: MoneyStr; returns: MoneyStr; expenses: MoneyStr; net: MoneyStr }

export interface Overview {
  period: { from: string; to: string };
  summary: {
    total_revenue: MoneyStr; total_profit: MoneyStr; profit_margin: number; total_stock_cost: MoneyStr; total_stock_retail: MoneyStr;
    total_customer_debt: MoneyStr; total_supplier_debt: MoneyStr; total_cash_in_drawers: MoneyStr; total_safes_balance: MoneyStr;
    net_capital: MoneyStr;
  };
  uncosted?: Uncosted;
  late_cost?: LateCost | null;
  closed?: boolean;
  branches: { id: string; name: string; invoice_count: number; revenue: MoneyStr; gross_profit: MoneyStr; uncosted_sales?: MoneyStr; credit_sales: MoneyStr; cash_sales: MoneyStr }[];
  stock_per_warehouse: { id: string; name: string; stock_cost_value: MoneyStr; stock_retail_value: MoneyStr; total_units: number; uncounted: number }[];
  low_stock: { name: string; unit: string | null; reorder_point: number; total_qty: number }[];
  customer_debts: { id: string; name: string; phone: string | null; balance_due: MoneyStr }[];
  supplier_debts: { id: string; name: string; phone: string | null; balance: MoneyStr }[];
  cash_drawers: { name: string; cashier: string | null; initial_amount: MoneyStr; net_movement: MoneyStr; expected: MoneyStr }[];
}

/** The home's figures, of one branch or (`branch` left out) of every branch the user reads. */
export function useDailySales({ branch, ready }: AskedOf) {
  return useQuery({ queryKey: ["report", "daily", branch ?? "all"], queryFn: () => api.get<DailySales>("/reports/sales/daily", { warehouse_id: branch }), enabled: ready });
}

export function useMonthlySales({ branch, ready }: AskedOf) {
  const now = new Date();
  return useQuery({
    queryKey: ["report", "monthly", now.getFullYear(), now.getMonth() + 1, branch ?? "all"],
    queryFn: () => api.get<MonthlySales>("/reports/sales/monthly", { year: now.getFullYear(), month: now.getMonth() + 1, warehouse_id: branch }),
    enabled: ready,
  });
}

/** Net sales per day, oldest first, today last. */
export function useSalesTrend({ branch, ready }: AskedOf, days = 14) {
  return useQuery({ queryKey: ["report", "trend", days, branch ?? "all"], queryFn: () => api.get<TrendDay[]>("/reports/sales/trend", { days, warehouse_id: branch }), enabled: ready });
}
