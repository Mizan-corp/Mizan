// What is behind a stock line of the profit report: each movement, its value, and the document it came from.
import { useState } from "react";
import { Link } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Button, Modal } from "@/components/ui";
import { api } from "@/lib/api";
import { D, dateTime, qty } from "@/lib/format";
import { moneyIn, useCurrency } from "@app/lib/currency";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import { useAuth } from "@/stores/auth";
import type { Range } from "@activities/general/modules/accounting/components/shared";
import type { ProfitReport, StockBehind as Movement, StockBehindPage, StockLine } from "../api";
import { Loading } from "./FinanceReports";

export function StockBehind({ line, title, amount, source, range, onClose }: {
  line: StockLine; title: string; amount: string; source: ProfitReport["source"]; range: Range; onClose: () => void;
}) {
  const { t, tf, named, lang } = useErpText();
  const cur = useCurrency();
  const { tenantTo } = useTenantNav();
  const can = useAuth((s) => s.can);
  const [page, setPage] = useState(1);
  const q = useQuery({
    queryKey: ["rep-profit-stock", line, range, page],
    queryFn: () => api.get<StockBehindPage>("/reports/profit/stock", { line, from_date: range.from, to_date: range.to, warehouse_id: range.warehouse_id || undefined, page }),
    placeholderData: keepPreviousData,
  });
  const what = (m: Movement) => {
    if (m.transfer_number) return { text: tf("نقل {number}", { number: m.transfer_number }), to: can("inventory") ? `/inventory/transfers/${m.transfer_id}` : null };
    if (m.stocktake_id) return { text: tf("جرد رقم {number}", { number: m.stocktake_number ?? "" }), to: can("inventory:approve_count") ? `/inventory/stocktakes/${m.stocktake_id}` : null };
    return { text: m.kind === "damage" ? t("تالف") : m.ref_type === "count" ? t("جرد") : t("تسوية"), to: null };
  };
  return (
    <Modal open onClose={onClose} title={title} wide>
      <Loading query={q} empty={(d) => !d.total} emptyText={t("مفيش حركات بضاعة في الفترة دي")}>
        {(d) => (
          <div className="flex flex-col gap-3">
            {source === "ledger" && !D(amount).abs().eq(D(d.total_value).abs()) && (
              <p role="status" className="rounded-xl bg-elevated px-4 py-2.5 text-xs">
                {tf("الدفاتر فيها {books} والحركات دي {here}. الفرق قيد اتكتب بالإيد، أو تكلفة اتعرفت في يوم تاني.",
                    { books: moneyIn(D(amount).abs().toFixed(2), cur), here: moneyIn(D(d.total_value).abs().toFixed(2), cur) })}
              </p>
            )}
            <ul className="divide-y divide-line">
              {d.items.map((m) => {
                const from = what(m);
                return (
                  <li key={m.id} className="flex items-start justify-between gap-3 py-3">
                    <div className="min-w-0">
                      <p className="break-words font-semibold" lang={lang(named(m.name, m.name_en))}>{named(m.name, m.name_en)}</p>
                      <p className="mt-1 text-xs text-muted">
                        {from.to ? <Link to={tenantTo(from.to)} className="font-semibold text-primary underline underline-offset-4">{from.text}</Link> : from.text}
                        {[m.branch, dateTime(m.at), m.by_name].filter(Boolean).map((x) => <span key={x}> · <bdi>{x}</bdi></span>)}
                      </p>
                      {!m.transfer_id && !m.stocktake_id && m.note && t(m.note) !== from.text && <p className="mt-1 break-words text-xs text-muted" dir="auto">{m.note}</p>}
                    </div>
                    <div className="shrink-0 text-end">
                      {m.value == null
                        ? <p className="text-xs font-semibold text-amber-800 dark:text-amber-300">{t("من غير تكلفة")}</p>
                        : <p className="num font-semibold">{moneyIn(m.value, cur)}</p>}
                      <p className="mt-1 text-xs text-muted"><bdi className="num" dir="ltr">{D(m.qty).gt(0) ? "+" : ""}{qty(m.qty)}</bdi> {t(m.unit)}</p>
                    </div>
                  </li>
                );
              })}
            </ul>
            <div className="flex items-center justify-between gap-3 border-t border-line pt-3 font-black">
              <span>{t("الإجمالي")}</span>
              <span className="num">{moneyIn(d.total_value, cur)}</span>
            </div>
            {d.pages > 1 && (
              <div className="flex items-center justify-between gap-3">
                <Button variant="outline" disabled={page <= 1} onClick={() => setPage(page - 1)}>{t("السابق")}</Button>
                <span className="text-xs text-muted">{tf("صفحة {page} من {pages}", { page: d.page, pages: d.pages })}</span>
                <Button variant="outline" disabled={page >= d.pages} onClick={() => setPage(page + 1)}>{t("التالي")}</Button>
              </div>
            )}
          </div>
        )}
      </Loading>
    </Modal>
  );
}
