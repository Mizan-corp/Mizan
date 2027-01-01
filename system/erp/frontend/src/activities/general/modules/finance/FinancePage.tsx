/**
 * PAGE CONTRACT
 * Page: الإدارة المالية (/finance)
 * Archetype: Treasury & expenses console
 * User: المدير المالي، رئيس الحسابات، والمحاسب
 * Purpose: حركة الخزينة والمصروفات، الخزائن والمحافظ (إنشاء وتعديل وإيقاف)، اعتماد المصروفات وإلغاؤها، وإقفال الفترات.
 * The journal, trial balance and reports are the accounting module's screens (ADR-014).
 */
import { useState, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { Landmark, Lock, LockOpen, Wallet, ReceiptText, BookOpen, CalendarCheck, Building2, Coins, Tags } from "lucide-react";
import { Skeleton } from "@/components/kit/skeleton";
import { ListRow, ListRows, ListSummary, ResponsiveList } from "@/components/app/list";
import { Money } from "@/components/app/shared";
import { api } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { D, dateTime, monthYear, today } from "@/lib/format";
import { sound } from "@/lib/sound";
import { useScrollRow } from "@/lib/useScrollRow";
import { Badge, ErrorBox, Input } from "@/components/ui";
import { UncostedNotice, type Uncosted } from "@app/components/UncostedNotice";
import { UncountedDrawers } from "@app/components/UncountedDrawers";
import { countForm, type CountForms } from "@app/lib/countForm";
import { moneyIn, useCurrency } from "@app/lib/currency";
import { useErpText } from "@app/lib/erpStrings";
import type { PeriodMonth, Safe, WalletRow } from "./api";
import { CategoriesVendorsWorkspace } from "./components/CategoriesVendorsWorkspace";
import { ExpensesWorkspace } from "./components/ExpensesWorkspace";
import { PeriodsWorkspace } from "./components/PeriodsWorkspace";
import { TreasuryWorkspace } from "./components/TreasuryWorkspace";
import "./financeStrings";
import type { ExpenseForm } from "./lib";

interface CashEntry {
  id: string;
  type: "deposit" | "withdrawal" | "expense";
  amount: number;
  note: string | null;
  created_at: string | null;
  category_name: string | null;
  warehouse_name: string | null;
  cashier_name: string | null;
}

interface CashMovements {
  total_income: number;
  total_expense: number;
  net: number;
  categories: { name: string; entries: CashEntry[] }[];
}

const TABS = [
  { key: "cash", label: "حركة الخزينة والمصروفات", icon: BookOpen },
  { key: "treasury", label: "الخزائن والمحافظ النقدية", icon: Coins },
  { key: "expenses", label: "مصادقات وسجل المصروفات", icon: ReceiptText },
  { key: "categories", label: "التصنيفات وجهات الصرف", icon: Tags },
  { key: "periods", label: "إقفال الفترات المالية", icon: CalendarCheck },
] as const;

const SAFES: CountForms = ["خزنة واحدة", "خزنتين", "{n} خزائن", "{n} خزنة"];
const WALLETS: CountForms = ["محفظة واحدة", "محفظتين", "{n} محافظ", "{n} محفظة"];

export default function FinancePage() {
  const { t, tf } = useErpText();
  const [params] = useSearchParams();
  // ?expense=: a link to one expense opens on it.
  const [linked, setLinked] = useState(params.get("expense"));
  const [activeTab, setActiveTab] = useState<string>(linked ? "expenses" : "cash");
  const tabRow = useScrollRow<HTMLElement>(activeTab);
  // What was typed in a withdrawal that turned out to be an expense: the expense form opens with it.
  const [spent, setSpent] = useState<Partial<ExpenseForm> | null>(null);
  const cur = useCurrency();

  // Load high-level treasury and accounting periods for the ribbon
  const safes = useQuery({ queryKey: ["safes", { people: true }], queryFn: () => api.get<Safe[]>("/safes", { people: "true" }) });
  const wallets = useQuery({ queryKey: ["wallets"], queryFn: () => api.get<WalletRow[]>("/wallets") });
  const periods = useQuery({ queryKey: ["periods"], queryFn: () => api.get<PeriodMonth[]>("/periods") });

  // What the company holds isn't in a branch's totals, and they say so.
  const hidden = [...(safes.data ?? []), ...(wallets.data ?? [])].some((a) => a.theirs === false);
  const vaults = (safes.data ?? []).filter((s) => s.safe_type !== "person" && s.theirs !== false);
  const phones = (wallets.data ?? []).filter((w) => w.theirs !== false);
  const totalVaults = vaults.reduce((acc, s) => acc.plus(D(s.balance ?? 0)), D(0));
  const withPeople = (safes.data ?? []).filter((s) => s.safe_type === "person").reduce((acc, s) => acc.plus(D(s.balance ?? 0)), D(0));
  const totalWallets = phones.reduce((acc, w) => acc.plus(D(w.balance ?? 0)), D(0));
  const totalLiquidity = totalVaults.plus(totalWallets).plus(withPeople);
  const figure = (value: ReturnType<typeof D>, tone: string) => (safes.isPending || wallets.isPending ? <Skeleton className="h-8 w-36" />
    : safes.isError || wallets.isError ? <p className="num text-2xl font-black text-muted">—</p>
      : <><p className={`num text-2xl font-black ${tone}`}>{moneyIn(value, cur)}</p>{hidden && <p className="mt-1 text-[11px] text-muted">{t("من غير حسابات الشركة")}</p>}</>);

  const currentPeriod = periods.data?.find((p) => p.current) ?? {
    month: today().slice(0, 7),
    status: "open",
  };

  return (
    <div className="flex flex-col gap-6">
      {/* ── Executive Accounting Ribbon & Fiscal Lock Guard ── */}
      <div className="md:rounded-2xl md:border md:border-line md:bg-card md:p-6 md:shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-4 max-md:pb-4 md:border-b md:border-line/60 md:pb-5">
          <div className="flex items-center gap-3">
            <div className="size-12 rounded-xl bg-primary/10 border border-primary/20 max-md:hidden flex items-center justify-center text-primary shadow-xs">
              <Landmark className="size-6" />
            </div>
            <div>
              <h1 className="text-xl md:text-2xl font-black tracking-tight text-ink">{t("الإدارة المالية")}</h1>
              <p className="text-xs text-muted mt-0.5 max-md:hidden">
                {t("حركة الخزينة والمصروفات، الخزائن والمحافظ، وإقفال الفترات")}
              </p>
            </div>
          </div>

          {/* Quick Period Lock Badge */}
          <div className="flex items-center gap-2 rounded-xl border border-line/80 bg-elevated/50 px-3.5 py-2 max-md:border-0 max-md:bg-transparent max-md:p-0">
            <span className="text-xs text-muted">{t("الشهر الحالي:")}</span>
            <span className="text-sm font-bold text-ink">
              {monthYear(`${currentPeriod.month}-01`)}
            </span>
            <Badge tone={currentPeriod.status === "closed" ? "danger" : "success"}>
              {currentPeriod.status === "closed" ? (
                <span className="flex items-center gap-1">
                  <Lock className="size-3" /> {t("مغلق")}
                </span>
              ) : (
                <span className="flex items-center gap-1">
                  <LockOpen className="size-3" /> {t("مفتوح")}
                </span>
              )}
            </Badge>
          </div>
        </div>

        {/* Treasury Liquidity Stats */}
        <ListSummary figures={[{ label: t("كل الفلوس المتاحة"), value: safes.data && wallets.data ? <Money value={totalLiquidity.toString()} currency={cur} /> : "—" }]}
                     notes={[
                       safes.data && <>{t("في الخزن والبنك")} <Money value={totalVaults.toString()} currency={cur} /></>,
                       wallets.data && <>{t("في المحافظ")} <Money value={totalWallets.toString()} currency={cur} /></>,
                       !withPeople.isZero() && <>{t("مع أشخاص")} <Money value={withPeople.toString()} currency={cur} /></>,
                       hidden && t("من غير حسابات الشركة"),
                     ]} />
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 pt-5 max-md:hidden">
          <div className="rounded-xl border border-line/60 bg-elevated/30 p-4">
            <div className="flex items-center justify-between text-xs text-muted mb-1">
              <span className="flex items-center gap-1.5 font-medium">
                <Coins className="size-4 text-amber-500" /> {t("كل الفلوس المتاحة")}
              </span>
              <span className="text-[11px] font-semibold">{withPeople.isZero() ? t("خزائن + محافظ") : t("خزائن + محافظ + أشخاص")}</span>
            </div>
            {figure(totalLiquidity, "text-primary")}
          </div>

          <div className="rounded-xl border border-line/60 bg-elevated/30 p-4">
            <div className="flex items-center justify-between text-xs text-muted mb-1">
              <span className="flex items-center gap-1.5 font-medium">
                <Building2 className="size-4 text-emerald-500" /> {t("في الخزن والبنك")}
              </span>
              <span className="text-[11px] font-semibold">{!safes.isPending && tf(SAFES[countForm(vaults.length)], { n: vaults.length })}</span>
            </div>
            {figure(totalVaults, "text-ink")}
          </div>

          <div className="rounded-xl border border-line/60 bg-elevated/30 p-4">
            <div className="flex items-center justify-between text-xs text-muted mb-1">
              <span className="flex items-center gap-1.5 font-medium">
                <Wallet className="size-4 text-primary" /> {t("في المحافظ")}
              </span>
              <span className="text-[11px] font-semibold">{!wallets.isPending && tf(WALLETS[countForm(phones.length)], { n: phones.length })}</span>
            </div>
            {figure(totalWallets, "text-ink")}
          </div>
        </div>
        <UncountedDrawers total className="mt-4" />

        {/* Archetype Tab Bar */}
        <nav ref={tabRow} aria-label={t("الإدارة المالية")} className="flex flex-wrap gap-2 max-md:-mx-4 max-md:mt-3 max-md:flex-nowrap max-md:gap-5 max-md:overflow-x-auto max-md:border-b max-md:border-border max-md:px-4 max-md:[scrollbar-width:none] md:mt-5 md:border-t md:border-line/60 md:pt-5">
          {TABS.map((tab) => {
            const Icon = tab.icon;
            const isSelected = activeTab === tab.key;
            return (
              <button
                key={tab.key}
                aria-current={isSelected ? "page" : undefined}
                onClick={() => {
                  sound.click();
                  setActiveTab(tab.key);
                  setSpent(null);
                  setLinked(null);
                }}
                className={`flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-bold transition-all max-md:h-11 max-md:shrink-0 max-md:rounded-none max-md:border-0 max-md:border-b-2 max-md:bg-transparent max-md:px-0 max-md:text-sm max-md:font-medium max-md:shadow-none ${
                  isSelected
                    ? "bg-primary text-primary-foreground shadow-sm shadow-primary/25 max-md:border-foreground max-md:text-foreground"
                    : "border border-line/80 bg-card text-muted hover:text-ink hover:bg-elevated max-md:border-transparent"
                }`}
              >
                <Icon className="size-4 max-md:hidden" />
                <span>{t(tab.label)}</span>
              </button>
            );
          })}
        </nav>
      </div>

      {/* ── Active Workspaces ── */}
      {activeTab === "cash" && <CashMovementsWorkspace />}
      {activeTab === "treasury" && <TreasuryWorkspace onExpense={(start) => { setSpent(start); setActiveTab("expenses"); }} />}
      {activeTab === "expenses" && <ExpensesWorkspace start={spent} linked={linked} />}
      {activeTab === "categories" && <CategoriesVendorsWorkspace />}
      {activeTab === "periods" && <PeriodsWorkspace />}
    </div>
  );
}

/* ════════════════════════════════════════════════════════════
   1. CASH MOVEMENTS — the shift drawers' deposits, withdrawals and expenses.
   Not a ledger: the journal and trial balance come with ADR-014 (D9).
   ════════════════════════════════════════════════════════════ */
const CASH_TYPE_LABEL: Record<CashEntry["type"], string> = { deposit: "إيداع", withdrawal: "سحب", expense: "مصروف" };

/** Money comes as decimal strings (REP-15). */
interface Profit { net_revenue: string; gross_profit: string; net_profit: string; source: "ledger" | "operations"; uncosted?: Uncosted; closed?: boolean }

function CashMovementsWorkspace() {
  const { t, lang } = useErpText();
  const cur = useCurrency();
  const [from, setFrom] = useState(() => `${today().slice(0, 7)}-01`);
  const [to, setTo] = useState(() => today());

  const movements = useQuery({
    queryKey: ["fin-ledger", from, to],
    queryFn: () => api.get<CashMovements>("/financial-ledger", { from_date: from, to_date: to }),
  });

  // Profit needs reports:finance; it comes from the ledger when accounting is on (source "ledger").
  const canProfit = useAuth((s) => s.can("reports:finance"));
  const profit = useQuery({
    queryKey: ["profit", from, to],
    queryFn: () => api.get<Profit>("/reports/profit", { from_date: from, to_date: to }),
    enabled: canProfit,
  });

  const profitSource = profit.data?.source === "ledger" ? t("من القيود المحاسبية") : t("من المستندات، بعد المصروفات المعتمدة وبدون الضريبة");

  const rows: CashEntry[] = useMemo(
    () =>
      (movements.data?.categories ?? [])
        .flatMap((c) => c.entries.map((e) => ({ ...e, category_name: e.category_name ?? c.name })))
        .sort((x, y) => (y.created_at ?? "").localeCompare(x.created_at ?? "")),
    [movements.data],
  );

  return (
    <div className="flex flex-col gap-6">
      <div className="rounded-2xl border border-line bg-card p-5 shadow-xs flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-wrap items-end gap-3 max-md:grid max-md:w-full max-md:grid-cols-2">
          <div>
            <label className="mb-1 block text-xs font-semibold text-muted">{t("من تاريخ")}</label>
            <Input type="date" className="num text-xs font-bold max-md:h-11 max-md:px-2 md:w-40" value={from} onChange={(e) => setFrom(e.target.value)} />
          </div>
          <div>
            <label className="mb-1 block text-xs font-semibold text-muted">{t("إلى تاريخ")}</label>
            <Input type="date" className="num text-xs font-bold max-md:h-11 max-md:px-2 md:w-40" value={to} onChange={(e) => setTo(e.target.value)} />
          </div>
        </div>
        <p className="text-xs text-muted max-w-md">
          {t("إيداعات ومسحوبات ومصروفات أدراج الورديات في الفترة المحددة. هذه ليست قيودًا محاسبية ولا ميزان مراجعة.")}
        </p>
      </div>

      <ListSummary figures={[
                     { label: t("إجمالي الوارد"), value: movements.data ? <Money value={movements.data.total_income} currency={cur} /> : "—" },
                     { label: t("إجمالي المنصرف"), value: movements.data ? <Money value={movements.data.total_expense} currency={cur} /> : "—" },
                     { label: t("الصافي"), value: movements.data ? <Money value={movements.data.net} currency={cur} /> : "—" },
                   ]}
                   notes={canProfit && profit.data ? [
                     <>{t("صافي إيرادات الفترة")} <Money value={profit.data.net_revenue} currency={cur} /></>,
                     <>{t("مجمل الربح")} <Money value={profit.data.gross_profit} currency={cur} /></>,
                     <>{t("صافي الربح")} <Money value={profit.data.net_profit} currency={cur} /></>,
                     profitSource,
                   ] : undefined} />
      <div className="grid gap-4 max-md:hidden sm:grid-cols-3">
        <div className="rounded-xl border border-line bg-card p-4 shadow-xs">
          <span className="text-xs text-muted block mb-1 font-medium">{t("إجمالي الوارد")}</span>
          <p className="num text-xl font-black text-emerald-600 dark:text-emerald-400">{moneyIn(movements.data?.total_income ?? 0, cur)}</p>
        </div>
        <div className="rounded-xl border border-line bg-card p-4 shadow-xs">
          <span className="text-xs text-muted block mb-1 font-medium">{t("إجمالي المنصرف")}</span>
          <p className="num text-xl font-black text-rose-600">{moneyIn(movements.data?.total_expense ?? 0, cur)}</p>
        </div>
        <div className="rounded-xl border border-line bg-card p-4 shadow-xs">
          <span className="text-xs text-muted block mb-1 font-medium">{t("الصافي")}</span>
          <p className="num text-xl font-black text-ink">{moneyIn(movements.data?.net ?? 0, cur)}</p>
        </div>
      </div>

      {canProfit && profit.isError && (
        <ErrorBox message={(profit.error as Error).message} onRetry={() => profit.refetch()} />
      )}
      {canProfit && profit.data && (
        <div className="grid gap-4 max-md:hidden sm:grid-cols-3">
          <div className="rounded-xl border border-line bg-card p-4 shadow-xs">
            <span className="text-xs text-muted block mb-1 font-medium">{t("صافي إيرادات الفترة")}</span>
            <p className="num text-xl font-black text-primary">
              {moneyIn(profit.data.net_revenue, cur)}
            </p>
          </div>
          <div className="rounded-xl border border-line bg-card p-4 shadow-xs">
            <span className="text-xs text-muted block mb-1 font-medium">{t("مجمل الربح")}</span>
            <p className="num text-xl font-black text-ink">{moneyIn(profit.data.gross_profit, cur)}</p>
          </div>
          <div className="rounded-xl border border-line bg-card p-4 shadow-xs">
            <span className="text-xs text-muted block mb-1 font-medium">{t("صافي الربح")}</span>
            <p className="num text-xl font-black text-emerald-600 dark:text-emerald-400">{moneyIn(profit.data.net_profit, cur)}</p>
            <span className="text-[11px] text-muted block mt-1">
              {profitSource}
            </span>
          </div>
        </div>
      )}
      {canProfit && <UncostedNotice uncosted={profit.data?.uncosted} closed={profit.data?.closed} />}

      {movements.isLoading ? (
        <div className="space-y-2">
          <Skeleton className="h-12 w-full rounded-xl" />
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-14 w-full rounded-xl" />
          ))}
        </div>
      ) : movements.isError ? (
        <ErrorBox message={(movements.error as Error).message} onRetry={() => movements.refetch()} />
      ) : !rows.length ? (
        <div className="flex flex-col items-center justify-center p-16 text-center border-2 border-dashed border-line rounded-2xl bg-card">
          <BookOpen className="size-12 text-muted mb-2 stroke-1" />
          <h3 className="text-base font-bold text-ink">{t("لا توجد حركات في هذه الفترة")}</h3>
          <p className="text-xs text-muted mt-1">{t("تظهر هنا إيداعات ومسحوبات ومصروفات أدراج الورديات.")}</p>
        </div>
      ) : (
        <ResponsiveList tableFrom={760} table={<div className="rounded-2xl border border-line bg-card overflow-hidden shadow-xs">
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-line bg-elevated/50 text-xs font-bold text-muted">
                  <th className="p-3.5 text-start">{t("التاريخ")}</th>
                  <th className="p-3.5 text-start">{t("البيان")}</th>
                  <th className="p-3.5 text-start">{t("النوع")}</th>
                  <th className="p-3.5 text-start">{t("التصنيف")}</th>
                  <th className="p-3.5 text-start">{t("الفرع")}</th>
                  <th className="p-3.5 text-end">{t("وارد")}</th>
                  <th className="p-3.5 text-end">{t("منصرف")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line/60">
                {rows.map((r) => (
                  <tr key={r.id} className="hover:bg-elevated/40 transition-colors">
                    <td className="p-3.5 text-xs text-muted font-mono">{r.created_at ? dateTime(r.created_at) : "—"}</td>
                    <td className="p-3.5 font-medium text-ink" lang={lang(r.note)}>{r.note || "—"}</td>
                    <td className="p-3.5">
                      <Badge tone={r.type === "deposit" ? "success" : "warning"}>{t(CASH_TYPE_LABEL[r.type] ?? r.type)}</Badge>
                    </td>
                    <td className="p-3.5 text-xs text-muted" lang={lang(r.category_name)}>{r.category_name ?? "—"}</td>
                    <td className="p-3.5 text-xs text-muted" lang={lang(r.warehouse_name)}>{r.warehouse_name ?? "—"}</td>
                    <td className="num p-3.5 text-end font-bold text-emerald-600 dark:text-emerald-400">
                      {r.type === "deposit" ? moneyIn(r.amount, cur) : "—"}
                    </td>
                    <td className="num p-3.5 text-end font-bold text-rose-600">
                      {r.type !== "deposit" ? moneyIn(r.amount, cur) : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>}>
          <ListRows label={t("حركة الخزينة والمصروفات")}>
            {rows.map((r) => {
              const into = r.type === "deposit";
              const kind = t(CASH_TYPE_LABEL[r.type] ?? r.type);
              return (
                <ListRow key={r.id} wholeName title={r.note ? <span lang={lang(r.note)}>{r.note}</span> : kind}
                         amount={<Money sign={into ? "+" : "−"} value={r.amount} currency={cur} className={into ? "text-success-ink" : ""} />}
                         details={[r.created_at && dateTime(r.created_at), r.category_name && <span lang={lang(r.category_name)}>{r.category_name}</span>,
                                   r.warehouse_name && <span lang={lang(r.warehouse_name)}>{r.warehouse_name}</span>]}
                         aside={r.note && kind} />
              );
            })}
          </ListRows>
        </ResponsiveList>
      )}
    </div>
  );
}
