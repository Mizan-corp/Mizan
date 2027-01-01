// The financial reports (reports:finance): profit, cash flow, debts' aging and the company overview.
// Each has its filters (a date range and a branch where the report takes them), CSV export and print.
import { useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { ListRow, ListRows, ListSummary, ResponsiveList } from "@/components/app/list";
import { Money } from "@/components/app/shared";
import { api } from "@/lib/api";
import { date as fmtDate, D } from "@/lib/format";
import { Badge, Empty, ErrorBox, Modal, Select } from "@/components/ui";
import { UncountedDrawers } from "@app/components/UncountedDrawers";
import { UncostedNotice } from "@app/components/UncostedNotice";
import { countForm, type CountForms } from "@app/lib/countForm";
import { moneyIn, useCurrency } from "@app/lib/currency";
import { useErpText } from "@app/lib/erpStrings";
import { ExportButtons, type Range, RangeFilters, SkeletonRows, useBranches } from "@activities/general/modules/accounting/components/shared";
import type { Cell } from "@activities/general/modules/accounting/lib";
import type { AgingReport, AgingSide, CashFlowReport, Overview, ProfitReport } from "../api";
import { agingRows, BUCKET_CSV, BUCKET_LABEL, BUCKETS, bucketShare, cashFlowRows, costCard, flowLabel, LATE_COST, METHOD_LABEL, MONEY_KIND, n, profitRows, type ProfitRow } from "../lib";
import { LateCostBehind, ShiftsBehind, StockBehind } from "./Behind";
import "../reportsStrings";

function useSubtitle(range: Range, single = false): string {
  const { t, tf } = useErpText();
  const branches = useBranches();
  const branch = range.warehouse_id ? branches.data?.find((b) => b.id === range.warehouse_id)?.name ?? "" : t("كل الفروع المتاحة لك");
  const period = single ? tf("في {date}", { date: fmtDate(range.to) }) : tf("من {from} إلى {to}", { from: fmtDate(range.from), to: fmtDate(range.to) });
  return `${period} — ${branch}`;
}

export function Loading<T>({ query, empty, emptyText, children }: {
  query: { isLoading: boolean; isError: boolean; error: unknown; refetch: () => unknown; data?: T };
  empty?: (d: T) => boolean; emptyText?: string; children: (d: T) => ReactNode;
}) {
  const { t } = useErpText();
  if (query.isLoading) return <SkeletonRows n={6} />;
  if (query.isError) return <ErrorBox message={(query.error as Error).message} onRetry={() => query.refetch()} />;
  if (query.data === undefined) return null;
  if (empty?.(query.data)) return <Empty text={emptyText ?? t("لا توجد بيانات في هذه الفترة")} hint={t("غيّر الفترة أو الفرع")} />;
  return <>{children(query.data)}</>;
}

/** As many cards in a row as fit with their amounts whole, never cut; the last row fills the width. */
const STATS = "flex flex-wrap gap-3 *:grow *:basis-48";

function Stat({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: ReactNode; tone?: "neg" | "pos" }) {
  return (
    <div className="rounded-xl border border-line bg-card p-4">
      <p className="text-xs text-muted">{label}</p>
      <p className={`num mt-1 whitespace-nowrap text-xl font-black ${tone === "neg" ? "text-destructive" : ""}`}>{value}</p>
      {hint && <p className="mt-1 text-[11px] text-muted">{hint}</p>}
    </div>
  );
}

const SOURCE_NOTE = {
  ledger: "من القيود المحاسبية (دفتر اليومية)",
  operations: "من المستندات: الفواتير والمرتجعات والمصروفات المعتمدة وحركات الأدراج",
};

// ── profit ─────────────────────────────────────────────────────────────────────────────────

export function ProfitView({ range, onRange }: { range: Range; onRange: (r: Range) => void }) {
  const { en, t, tf, lang } = useErpText();
  const cur = useCurrency();
  const subtitle = useSubtitle(range);
  const q = useQuery({
    queryKey: ["rep-profit", range],
    queryFn: () => api.get<ProfitReport>("/reports/profit", { from_date: range.from, to_date: range.to, warehouse_id: range.warehouse_id || undefined }),
    enabled: !!range.from && !!range.to,
  });
  const rows = q.data ? profitRows(q.data, t, en) : [];
  const [opened, setOpened] = useState<ProfitRow | null>(null);
  const bare = (r: ProfitRow) => (r.without_cost ? tf("صنف من غير تكلفة: {n}", { n: r.without_cost }) : "");
  return (
    <section className="flex flex-col gap-4">
      <RangeFilters value={range} onChange={onRange} />
      <Loading query={q}>
        {(p) => { const card = costCard(p); return (
          <>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="text-xs text-muted">
                <Badge tone={p.source === "ledger" ? "brand" : "muted"}>{p.source === "ledger" ? t("الدفاتر") : t("المستندات")}</Badge>{" "}
                {t(SOURCE_NOTE[p.source])}
                {p.source === "operations" && p.ledger_start ? ` — ${tf("الدفاتر تبدأ {date}، فالفترة قبلها تُحسب من المستندات.", { date: fmtDate(p.ledger_start) })}` : ""}
                {range.warehouse_id ? ` ${t("تقرير الفرع لا يشمل مصروفات الشركة العامة.")}` : ""}
              </p>
              <ExportButtons filename="profit" title={t("تقرير الأرباح")} subtitle={subtitle} columns={[t("البند"), t("المبلغ")]}
                             rows={rows.map((r) => [bare(r) ? `${r.label} (${bare(r)})` : r.label, n(r.amount)])} />
            </div>
            <div className={STATS}>
              <Stat label={t("صافي المبيعات")} value={moneyIn(p.net_revenue, cur)} />
              <Stat label={t("مجمل الربح")} value={moneyIn(p.gross_profit, cur)} hint={tf("هامش {percent}%", { percent: p.gross_margin })} />
              <Stat label={t(card.losses ? "المصروفات والخساير" : "المصروفات")} value={moneyIn(p.total_expenses, cur)}
                    hint={card.besides.length > 0 && card.besides.map((x) => <span key={x.text} className="block">{tf(x.text, { amount: moneyIn(x.amount, cur) })}</span>)} />
              <Stat label={D(p.net_profit).gte(0) ? t("صافي الربح") : t("صافي الخسارة")} value={moneyIn(p.net_profit, cur)}
                    hint={tf("هامش {percent}%", { percent: p.net_margin })} tone={D(p.net_profit).lt(0) ? "neg" : undefined} />
            </div>
            <UncostedNotice uncosted={p.uncosted} closed={p.closed} />
            <div className="mx-auto w-full max-w-3xl overflow-x-auto rounded-xl border border-line bg-card">
              <table className="w-full text-sm">
                <tbody>
                  {rows.map((r, i) => (
                    <tr key={i} className={`border-b border-line/60 last:border-0 ${r.kind === "result" ? "bg-elevated/60 font-black" : ""}`}>
                      <td className="p-2.5" style={r.kind === "line" ? { paddingInlineStart: "1.75rem" } : undefined} lang={lang(r.label)}>
                        {r.opens
                          ? <button type="button" onClick={() => setOpened(r)} className="-my-2.5 min-h-11 text-start font-semibold text-primary underline underline-offset-4">{r.label}</button>
                          : r.label}
                        {bare(r) && <span className="block pb-1 text-xs font-semibold text-amber-800 dark:text-amber-300">{bare(r)}</span>}
                      </td>
                      <td className={`num whitespace-nowrap p-2.5 text-end ${D(r.amount).lt(0) ? "text-destructive" : ""}`}>{moneyIn(r.amount, cur)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {opened?.opens && (opened.opens === "late_cost" ? p.late_cost && <LateCostBehind late={p.late_cost} title={opened.label} onClose={() => setOpened(null)} />
              : opened.opens === "shift_shortage" ? <ShiftsBehind title={opened.label} amount={opened.amount} source={p.source} range={range} onClose={() => setOpened(null)} />
              : <StockBehind line={opened.opens} title={opened.label} amount={opened.amount} source={p.source} range={range} onClose={() => setOpened(null)} />)}
          </>
        ); }}
      </Loading>
    </section>
  );
}

// ── cash flow ──────────────────────────────────────────────────────────────────────────────

export function CashFlowView({ range, onRange }: { range: Range; onRange: (r: Range) => void }) {
  const { t, named, lang } = useErpText();
  const cur = useCurrency();
  const subtitle = useSubtitle(range);
  const q = useQuery({
    queryKey: ["rep-cashflow", range],
    queryFn: () => api.get<CashFlowReport>("/reports/cash-flow", { from_date: range.from, to_date: range.to, warehouse_id: range.warehouse_id || undefined }),
    enabled: !!range.from && !!range.to,
  });
  return (
    <section className="flex flex-col gap-4">
      <RangeFilters value={range} onChange={onRange} />
      <Loading query={q} empty={(d) => !d.lines.length && d.opening_balance == null} emptyText={t("لم تتحرك أموال في هذه الفترة")}>
        {(cf) => (
          <>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="max-w-3xl text-xs text-muted">
                <Badge tone={cf.source === "ledger" ? "brand" : "muted"}>{cf.source === "ledger" ? t("الدفاتر") : t("المستندات")}</Badge>{" "}
                {cf.source === "ledger"
                  ? t("حركة حسابات النقدية (الخزائن والبنوك والمحافظ والأدراج) لكل مستند؛ التحويل بين حسابات الشركة نفسها ليس تدفقاً نقدياً ولا يظهر.")
                  : t("من المستندات: المبيعات المحصلة والتحصيلات والمدفوعات والمصروفات المعتمدة والرواتب المصروفة. تحصيلات العملاء ومدفوعات الموردين والرواتب لا تخص فرعاً.")}
              </p>
              <ExportButtons filename="cash-flow" title={t("التدفق النقدي")} subtitle={subtitle} columns={[t("البند"), t("وارد"), t("منصرف"), t("الصافي")]}
                             rows={cashFlowRows(cf, t)} />
            </div>
            <ListSummary figures={[{ label: t("صافي التدفق"), value: <Money value={cf.net_cash_flow} currency={cur} className={D(cf.net_cash_flow).lt(0) ? "text-destructive" : ""} /> },
                                   ...(cf.closing_balance != null ? [{ label: t("النقدية آخر المدة"), value: <Money value={cf.closing_balance} currency={cur} /> }] : [])]}
                         notes={[
                           cf.opening_balance != null && <>{t("النقدية أول المدة")} <Money value={cf.opening_balance} currency={cur} /></>,
                           <>{t("إجمالي الوارد")} <Money value={cf.total_in} currency={cur} /></>,
                           <>{t("إجمالي المنصرف")} <Money value={cf.total_out} currency={cur} /></>,
                         ]} />
            <div className={`${STATS} max-md:hidden`}>
              {cf.opening_balance != null && <Stat label={t("النقدية أول المدة")} value={moneyIn(cf.opening_balance, cur)} />}
              <Stat label={t("إجمالي الوارد")} value={moneyIn(cf.total_in, cur)} />
              <Stat label={t("إجمالي المنصرف")} value={moneyIn(cf.total_out, cur)} />
              <Stat label={t("صافي التدفق")} value={moneyIn(cf.net_cash_flow, cur)} tone={D(cf.net_cash_flow).lt(0) ? "neg" : undefined} />
              {cf.closing_balance != null && <Stat label={t("النقدية آخر المدة")} value={moneyIn(cf.closing_balance, cur)} />}
            </div>
            <ResponsiveList tableFrom={560} table={<div className="overflow-x-auto rounded-xl border border-line bg-card">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-line text-xs text-muted">
                    <th className="p-2.5 text-start">{t("البند")}</th>
                    <th className="p-2.5 text-end">{t("وارد")}</th>
                    <th className="p-2.5 text-end">{t("منصرف")}</th>
                    <th className="p-2.5 text-end">{t("الصافي")}</th>
                  </tr>
                </thead>
                <tbody>
                  {cf.lines.map((l) => (
                    <tr key={l.key} className="border-b border-line/60 last:border-0">
                      <td className="p-2.5">{t(flowLabel(l.key))}</td>
                      <td className="num p-2.5 text-end">{D(l.in).isZero() ? "" : moneyIn(l.in, cur)}</td>
                      <td className="num p-2.5 text-end">{D(l.out).isZero() ? "" : moneyIn(l.out, cur)}</td>
                      <td className={`num p-2.5 text-end font-semibold ${D(l.net).lt(0) ? "text-destructive" : ""}`}>{moneyIn(l.net, cur)}</td>
                    </tr>
                  ))}
                </tbody>
                <tfoot>
                  <tr className="border-t-2 border-line font-black">
                    <td className="p-2.5">{t("الإجمالي")}</td>
                    <td className="num p-2.5 text-end">{moneyIn(cf.total_in, cur)}</td>
                    <td className="num p-2.5 text-end">{moneyIn(cf.total_out, cur)}</td>
                    <td className="num p-2.5 text-end">{moneyIn(cf.net_cash_flow, cur)}</td>
                  </tr>
                </tfoot>
              </table>
            </div>}>
              <ListRows label={t("صافي التدفق")} amountLabel={t("الصافي")}>
                {cf.lines.map((l) => (
                  <ListRow key={l.key} title={t(flowLabel(l.key))} wholeName wholeDetails
                           amount={<Money value={l.net} currency={cur} className={D(l.net).lt(0) ? "text-destructive" : ""} />}
                           details={D(l.in).isZero() || D(l.out).isZero() ? [] : [
                             <>{t("وارد")} <Money value={l.in} currency={cur} /></>, <>{t("منصرف")} <Money value={l.out} currency={cur} /></>]} />
                ))}
              </ListRows>
            </ResponsiveList>
            {cf.sales_by_method && Object.keys(cf.sales_by_method).length > 0 && (
              <p className="text-xs text-muted">
                {t("المبيعات المحصلة حسب طريقة الدفع:")}{" "}
                {Object.entries(cf.sales_by_method).map(([k, v]) => `${t(METHOD_LABEL[k] ?? k)} ${moneyIn(v, cur)}`).join(" · ")}
              </p>
            )}
            {cf.accounts.length > 0 && (
              <>
                <h3 className="text-sm font-bold">{t("حسب حساب النقدية")}</h3>
                <ResponsiveList tableFrom={720} table={<div className="overflow-x-auto rounded-xl border border-line bg-card">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="border-b border-line text-xs text-muted">
                        <th className="p-2.5 text-start">{t("الحساب")}</th>
                        <th className="p-2.5 text-start">{t("النوع")}</th>
                        <th className="p-2.5 text-end">{t("أول المدة")}</th>
                        <th className="p-2.5 text-end">{t("وارد")}</th>
                        <th className="p-2.5 text-end">{t("منصرف")}</th>
                        <th className="p-2.5 text-end">{t("آخر المدة")}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {cf.accounts.map((a) => (
                        <tr key={a.code} className="border-b border-line/60 last:border-0">
                          <td className="p-2.5"><span className="num text-xs text-muted" dir="ltr">{a.code}</span> <bdi lang={lang(named(a.name, a.name_en))}>{named(a.name, a.name_en)}</bdi></td>
                          <td className="p-2.5 text-xs">{t(MONEY_KIND[a.kind] ?? a.kind)}</td>
                          <td className="num p-2.5 text-end">{moneyIn(a.opening, cur)}</td>
                          <td className="num p-2.5 text-end">{moneyIn(a.in, cur)}</td>
                          <td className="num p-2.5 text-end">{moneyIn(a.out, cur)}</td>
                          <td className="num p-2.5 text-end font-semibold">{moneyIn(a.closing, cur)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>}>
                  <ListRows label={t("حسب حساب النقدية")} amountLabel={t("آخر المدة")}>
                    {cf.accounts.map((a) => (
                      <ListRow key={a.code} title={named(a.name, a.name_en)} wholeName wholeDetails amount={<Money value={a.closing} currency={cur} />}
                               details={[<>{t("أول المدة")} <Money value={a.opening} currency={cur} /></>,
                                         !D(a.in).isZero() && <>{t("وارد")} <Money value={a.in} currency={cur} /></>,
                                         !D(a.out).isZero() && <>{t("منصرف")} <Money value={a.out} currency={cur} /></>]} />
                    ))}
                  </ListRows>
                </ResponsiveList>
              </>
            )}
          </>
        )}
      </Loading>
    </section>
  );
}

const DEBTORS: CountForms = ["عميل واحد", "عميلين", "{n} عملاء", "{n} عميل"];
const CREDITORS: CountForms = ["مورد واحد", "موردين اتنين", "{n} موردين", "{n} مورد"];

// ── aging ──────────────────────────────────────────────────────────────────────────────────

export function AgingView({ range, onRange }: { range: Range; onRange: (r: Range) => void }) {
  const { t, tf } = useErpText();
  const cur = useCurrency();
  const subtitle = useSubtitle(range, true);
  const [side, setSide] = useState<"customers" | "suppliers">("customers");
  const [open, setOpen] = useState<string | null>(null);
  // On a phone, whose invoices are shown over the list.
  const [shown, setShown] = useState<AgingSide["items"][number] | null>(null);
  const q = useQuery({
    queryKey: ["rep-aging", range.to, range.warehouse_id],
    queryFn: () => api.get<AgingReport>("/reports/aging", { as_of: range.to, warehouse_id: range.warehouse_id || undefined }),
    enabled: !!range.to,
  });
  const columns = [side === "customers" ? t("العميل") : t("المورد"), ...BUCKETS.map((b) => t(BUCKET_LABEL[b])), t("الإجمالي")];
  const csvColumns = [columns[0], ...BUCKETS.map((b) => t(BUCKET_CSV[b])), t("الإجمالي")];
  return (
    <section className="flex flex-col gap-4">
      <RangeFilters value={range} onChange={onRange} single>
        <div>
          <label htmlFor="aging-side" className="mb-1 block text-xs font-medium text-muted">{t("الطرف")}</label>
          <Select id="aging-side" className="w-36" value={side} onChange={(e) => setSide(e.target.value as typeof side)}>
            <option value="customers">{t("العملاء")}</option>
            <option value="suppliers">{t("الموردون")}</option>
          </Select>
        </div>
      </RangeFilters>
      <Loading query={q}>
        {(a) => {
          const s: AgingSide = a[side];
          return (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <p className="max-w-3xl text-xs text-muted">
                  {side === "customers"
                    ? t("فواتير البيع الآجل المفتوحة كما كانت في التاريخ المحدد (ما سُدد أو رُدّ بعده لا يُحتسب)، حسب عمر الفاتورة.")
                    : t("فواتير الموردين حتى التاريخ المحدد بعد المدفوعات (تُسدَّد الأقدم أولاً)، حسب عمر الفاتورة.")}
                  {s.count > s.items.length ? ` ${tf("يُعرض أكبر {shown} من {count}، والإجماليات تشمل الجميع.", { shown: s.items.length, count: s.count })}` : ""}
                </p>
                <ExportButtons filename={`aging-${side}`} title={t(side === "customers" ? "أعمار ديون العملاء" : "أعمار ديون الموردين")}
                               subtitle={subtitle} columns={csvColumns} printColumns={columns} rows={agingRows(s, t)} />
              </div>
              {side === "suppliers" && s.included === false ? (
                <Empty text={t("ديون الموردين لا تخص فرعاً")} hint={t("اختر «كل الفروع» لعرضها")} />
              ) : !s.items.length ? (
                <Empty text={side === "customers" ? t("لا ديون مفتوحة على العملاء") : t("لا ديون مفتوحة للموردين")} />
              ) : (
                <>
                  <ListSummary figures={[{ label: t("الإجمالي"), value: <Money value={s.totals.total} currency={cur} /> }]}
                               notes={[tf((side === "customers" ? DEBTORS : CREDITORS)[countForm(s.count)], { n: s.count }),
                                       ...BUCKETS.map((b) => !D(s.totals[b]).isZero() && <>{t(BUCKET_LABEL[b])}: <Money value={s.totals[b]} currency={cur} /></>)]} />
                  <div className={`${STATS} max-md:hidden`}>
                    {BUCKETS.map((b) => (
                      <Stat key={b} label={t(BUCKET_LABEL[b])} value={moneyIn(s.totals[b], cur)} hint={tf("{percent}% من الإجمالي", { percent: bucketShare(s, b) })} />
                    ))}
                    <Stat label={t("الإجمالي")} value={moneyIn(s.totals.total, cur)} hint={tf((side === "customers" ? DEBTORS : CREDITORS)[countForm(s.count)], { n: s.count })} />
                  </div>
                  <ResponsiveList tableFrom={760} table={<div className="overflow-x-auto rounded-xl border border-line bg-card">
                    <table className="w-full text-sm">
                      <thead>
                        <tr className="border-b border-line text-xs text-muted">
                          {columns.map((c, i) => <th key={c} className={`p-2.5 ${i ? "text-end" : "text-start"}`}>{c}</th>)}
                        </tr>
                      </thead>
                      <tbody>
                        {s.items.map((p) => (
                          <AgingRow key={p.id} party={p} currency={cur} open={open === p.id} onToggle={() => setOpen(open === p.id ? null : p.id)} />
                        ))}
                      </tbody>
                    </table>
                  </div>}>
                    <ListRows label={side === "customers" ? t("العميل") : t("المورد")} amountLabel={t("الإجمالي")}>
                      {s.items.map((p) => (
                        <ListRow key={p.id} title={p.name} wholeName wholeDetails amount={<Money value={p.total_debt} currency={cur} />}
                                 onOpen={p.invoices?.length ? () => setShown(p) : undefined}
                                 details={BUCKETS.filter((b) => !D(p.buckets[b]).isZero()).map((b) => <>{t(BUCKET_LABEL[b])}: <Money value={p.buckets[b]} currency={cur} /></>)} />
                      ))}
                    </ListRows>
                  </ResponsiveList>
                </>
              )}
            </>
          );
        }}
      </Loading>
      <Modal open={!!shown} onClose={() => setShown(null)} title={shown?.name ?? ""}>
        <ListRows label={t("الفواتير")}>
          {(shown?.invoices ?? []).map((i) => (
            <ListRow key={i.invoice} title={i.invoice} wholeDetails amount={<Money value={i.remaining} currency={cur} />}
                     details={[fmtDate(i.date), t(BUCKET_LABEL[i.bucket]), D(i.total).eq(D(i.remaining)) ? null : <bdi>{tf("من {amount}", { amount: moneyIn(i.total, cur) })}</bdi>]} />
          ))}
        </ListRows>
      </Modal>
    </section>
  );
}

function AgingRow({ party, currency, open, onToggle }: { party: AgingSide["items"][number]; currency: string; open: boolean; onToggle: () => void }) {
  const { tf, lang } = useErpText({ "من {amount}": "of {amount}" });
  return (
    <>
      <tr className="border-b border-line/60 last:border-0">
        <td className="p-2.5">
          {party.invoices?.length ? (
            <button type="button" className="font-semibold text-primary underline-offset-2 hover:underline" aria-expanded={open} onClick={onToggle} lang={lang(party.name)}>{party.name}</button>
          ) : <span className="font-semibold" lang={lang(party.name)}>{party.name}</span>}
        </td>
        {BUCKETS.map((b) => <td key={b} className="num p-2.5 text-end">{D(party.buckets[b]).isZero() ? "" : moneyIn(party.buckets[b], currency)}</td>)}
        <td className="num p-2.5 text-end font-bold">{moneyIn(party.total_debt, currency)}</td>
      </tr>
      {open && party.invoices?.map((i) => (
        <tr key={i.invoice} className="border-b border-line/40 bg-elevated/40 text-xs">
          <td className="p-2 ps-8"><span className="num" dir="ltr">{i.invoice}</span> — {fmtDate(i.date)}</td>
          {BUCKETS.map((b) => <td key={b} className="num p-2 text-end">{i.bucket === b ? moneyIn(i.remaining, currency) : ""}</td>)}
          <td className="num p-2 text-end text-muted"><bdi>{tf("من {amount}", { amount: moneyIn(i.total, currency) })}</bdi></td>
        </tr>
      ))}
    </>
  );
}

// ── the company overview ───────────────────────────────────────────────────────────────────

export function OverviewView({ range, onRange }: { range: Range; onRange: (r: Range) => void }) {
  const { en, t, tf } = useErpText();
  const cur = useCurrency();
  const q = useQuery({
    queryKey: ["rep-overview", range.from, range.to],
    queryFn: () => api.get<Overview>("/admin/overview", { from_date: range.from, to_date: range.to }),
    enabled: !!range.from && !!range.to,
  });
  const subtitle = `${tf("من {from} إلى {to}", { from: fmtDate(range.from), to: fmtDate(range.to) })} — ${t("الشركة كلها")}`;
  return (
    <section className="flex flex-col gap-4">
      <RangeFilters value={range} onChange={onRange} branch={false} />
      <Loading query={q}>
        {(o) => {
          const s = o.summary;
          const branchRows: Cell[][] = o.branches.map((b) => [b.name, b.invoice_count, n(b.revenue), n(b.gross_profit), n(b.uncosted_sales ?? 0), n(b.cash_sales), n(b.credit_sales)]);
          return (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <p className="text-xs text-muted">{t("المبيعات بعد الخصومات والمرتجعات وبدون الضريبة؛ المخزون بمتوسط التكلفة؛ النقدية كما تتوقعها الأدراج المفتوحة.")}</p>
                <ExportButtons filename="overview-branches" title={t("نظرة عامة — الفروع")} subtitle={subtitle}
                               columns={[t("الفرع"), t("الفواتير"), t("صافي المبيعات"), t("مجمل الربح"), t("منه من غير تكلفة"), t("كاش"), t("آجل")]} rows={branchRows} />
              </div>
              <ListSummary figures={[{ label: t("صافي المبيعات"), value: <Money value={s.total_revenue} currency={cur} /> }, { label: t("مجمل الربح"), value: <Money value={s.total_profit} currency={cur} /> }]}
                           notes={[
                             o.late_cost && <>{t(LATE_COST)} <Money value={o.late_cost.amount} currency={cur} /></>,
                             <>{t("متبقي على العملاء")} <Money value={s.total_customer_debt} currency={cur} /></>,
                             <>{t("المستحق للموردين")} <Money value={s.total_supplier_debt} currency={cur} /></>,
                             <>{t("المخزون بالتكلفة")} <Money value={s.total_stock_cost} currency={cur} /></>,
                             <>{t("النقدية بالأدراج والخزائن")} <Money value={D(s.total_cash_in_drawers).plus(D(s.total_safes_balance)).toString()} currency={cur} /></>,
                           ]} />
              <div className={`${STATS} max-md:hidden`}>
                <Stat label={t("صافي المبيعات")} value={moneyIn(s.total_revenue, cur)} />
                <Stat label={t("مجمل الربح")} value={moneyIn(s.total_profit, cur)}
                      hint={<>{tf("هامش {percent}%", { percent: s.profit_margin })}{o.late_cost && <span className="block">{t(LATE_COST)}: {moneyIn(o.late_cost.amount, cur)}</span>}</>} />
                <Stat label={t("المخزون بالتكلفة")} value={moneyIn(s.total_stock_cost, cur)} hint={tf("بسعر البيع {amount}", { amount: moneyIn(s.total_stock_retail, cur) })} />
                <Stat label={t("النقدية بالأدراج والخزائن")} value={moneyIn(D(s.total_cash_in_drawers).plus(D(s.total_safes_balance)), cur)}
                      hint={tf("أدراج {drawers} · خزائن {safes}", { drawers: moneyIn(s.total_cash_in_drawers, cur), safes: moneyIn(s.total_safes_balance, cur) })} />
                <Stat label={t("صافي رأس المال العامل")} value={moneyIn(s.net_capital, cur)}
                      hint={tf("لنا {owed} · علينا {owing}", { owed: moneyIn(s.total_customer_debt, cur), owing: moneyIn(s.total_supplier_debt, cur) })} />
              </div>
              <UncountedDrawers total />
              <UncostedNotice uncosted={o.uncosted} closed={o.closed} />
              <Table title={t("الفروع")} main={2} head={[t("الفرع"), t("الفواتير"), t("صافي المبيعات"), t("مجمل الربح"), t("منه من غير تكلفة"), t("كاش"), t("آجل")]}
                     rows={o.branches.map((b) => [b.name, b.invoice_count, moneyIn(b.revenue, cur), moneyIn(b.gross_profit, cur), moneyIn(b.uncosted_sales ?? 0, cur), moneyIn(b.cash_sales, cur), moneyIn(b.credit_sales, cur)])} />
              <div className="grid gap-4 xl:grid-cols-2">
                <Table title={t("المخزون حسب الفرع")} main={1} head={[t("الفرع"), t("بالتكلفة"), t("بسعر البيع"), t("أصناف لسه ما اتجردتش")]}
                       rows={o.stock_per_warehouse.map((w) => [w.name, moneyIn(w.stock_cost_value, cur), moneyIn(w.stock_retail_value, cur), w.uncounted])} />
                <Table title={t("الأدراج المفتوحة")} head={[t("الفرع"), en ? "Cashier" : "الكاشير", t("النقدية المتوقعة")]}
                       rows={o.cash_drawers.map((d) => [d.name, d.cashier ?? "—", moneyIn(d.expected, cur)])} />
                <Table title={t("أكبر ديون العملاء")} head={[t("العميل"), t("الهاتف"), t("المستحق")]}
                       rows={o.customer_debts.map((c) => [c.name, c.phone ?? "—", moneyIn(c.balance_due, cur)])} />
                <Table title={t("أكبر مستحقات الموردين")} head={[t("المورد"), t("الهاتف"), t("المستحق")]}
                       rows={o.supplier_debts.map((c) => [c.name, c.phone ?? "—", moneyIn(c.balance, cur)])} />
                <Table title={t("أصناف تحت حد إعادة الطلب")} head={[t("الصنف"), t("الكمية"), t("حد الطلب")]}
                       rows={o.low_stock.map((p) => [p.name, `${p.total_qty} ${p.unit ?? ""}`, String(p.reorder_point)])} />
              </div>
            </>
          );
        }}
      </Loading>
    </section>
  );
}

/** `main`: on a phone, the column each row is read for; the rest go under it by name, a zero left out. */
function Table({ title, head, rows, main }: { title: string; head: string[]; rows: (string | number)[][]; main?: number }) {
  const { t, lang } = useErpText();
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <h3 className="text-sm font-bold">{title}</h3>
      {!rows.length ? (
        <p className="rounded-xl border border-dashed border-line p-4 text-center text-xs text-muted">{t("لا شيء")}</p>
      ) : (
        <ResponsiveList tableFrom={main ? 100 * head.length : 0} table={<div className="overflow-x-auto rounded-xl border border-line bg-card">
          <table className="w-full text-sm lg:max-xl:text-xs">
            <thead><tr className="border-b border-line text-xs text-muted">{head.map((h, i) => <th key={h} className={`px-2 py-2.5 lg:max-xl:px-1.5 ${i ? "text-end" : "text-start"}`}>{h}</th>)}</tr></thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={i} className="border-b border-line/60 last:border-0">
                  {r.map((c, j) => <td key={j} className={`px-2 py-2.5 lg:max-xl:px-1.5 ${j ? "num whitespace-nowrap text-end lg:max-xl:tracking-tight lg:max-xl:[word-spacing:0.15em]" : "font-semibold"}`} lang={lang(String(c))}>{c}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>}>
          <ListRows label={title} amountLabel={head[main ?? 1]}>
            {rows.map((r, i) => (
              <ListRow key={i} title={String(r[0])} wholeName wholeDetails amount={<bdi className="num">{r[main ?? 1]}</bdi>}
                       details={r.map((c, j) => j > 0 && j !== main && !/^-?0(\.0+)?( |$)/.test(String(c)) && <span className="whitespace-nowrap">{head[j]} <bdi className="num">{c}</bdi></span>)} />
            ))}
          </ListRows>
        </ResponsiveList>
      )}
    </div>
  );
}

