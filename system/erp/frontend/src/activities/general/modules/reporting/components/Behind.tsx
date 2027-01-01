// What is behind a line of the profit report: the stock's movements, or the shifts, each with its value and where it came from.
import { type ReactNode, useState } from "react";
import { Link } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Button, Modal } from "@/components/ui";
import { api } from "@/lib/api";
import { D, date, dateTime, qty } from "@/lib/format";
import { moneyIn, useCurrency } from "@app/lib/currency";
import { useErpText } from "@app/lib/erpStrings";
import { monthLabel } from "@app/lib/months";
import { useTenantNav } from "@app/lib/tenant";
import { unitName } from "@app/lib/unitName";
import { useAuth } from "@/stores/auth";
import type { Range } from "@activities/general/modules/accounting/components/shared";
import type { BehindPage, LateCost, OwnLine, ProfitReport, ShiftBehind, StockBehind as Movement, StockLine } from "../api";
import { behindAmount } from "../lib";
import { Loading } from "./FinanceReports";

interface Opened { title: string; amount: string; source: ProfitReport["source"]; range: Range; onClose: () => void }

function Behind<T extends { id: string }>({ title, amount, source, range, onClose, path, line, empty, differs, row }: Opened & {
  path: string; line: OwnLine; empty: string; differs: string; row: (x: T) => ReactNode;
}) {
  const { t, tf } = useErpText();
  const cur = useCurrency();
  const [page, setPage] = useState(1);
  const q = useQuery({
    queryKey: ["rep-profit-behind", path, line, range, page],
    queryFn: () => api.get<BehindPage<T>>(path, { line: line === "shift_shortage" ? undefined : line, from_date: range.from, to_date: range.to, warehouse_id: range.warehouse_id || undefined, page }),
    placeholderData: keepPreviousData,
  });
  return (
    <Modal open onClose={onClose} title={title} wide>
      <Loading query={q} empty={(d) => !d.total} emptyText={empty}>
        {(d) => (
          <div className="flex flex-col gap-3">
            {source === "ledger" && !D(amount).eq(behindAmount(line, d.total_value)) && (
              <p role="status" className="rounded-xl bg-elevated px-4 py-2.5 text-xs">
                {tf(differs, { books: moneyIn(amount, cur), here: moneyIn(behindAmount(line, d.total_value), cur) })}
              </p>
            )}
            <ul className="divide-y divide-line">{d.items.map((x) => <li key={x.id} className="flex items-start justify-between gap-3 py-3">{row(x)}</li>)}</ul>
            <div className="flex items-center justify-between gap-3 border-t border-line pt-3 font-black">
              <span>{t("الإجمالي")}</span>
              <span className="num">{moneyIn(behindAmount(line, d.total_value), cur)}</span>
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

const Facts = ({ of }: { of: (string | null | undefined)[] }) => <>{of.filter(Boolean).map((x) => <span key={x}> · <bdi>{x}</bdi></span>)}</>;

/** What goods sold in closed months cost, by the month they were sold in. */
export function LateCostBehind({ late, title, onClose }: { late: LateCost; title: string; onClose: () => void }) {
  const { t, locale } = useErpText();
  const cur = useCurrency();
  const less = (amount: string) => <span className="num">{moneyIn(D(amount).neg().toFixed(2), cur)}</span>;
  return (
    <Modal open onClose={onClose} title={title}>
      <p className="text-sm text-muted">{t("اتباعت قبل ما حد يكتب تكلفتها، وشهرها اتقفل. الشهر المقفول ربحه زي ما هو، وتكلفتها اتحسبت يوم ما اتكتبت.")}</p>
      <ul className="mt-3 divide-y divide-line">
        {late.months.map((m) => <li key={m.month} className="flex items-center justify-between gap-3 py-3"><span>{monthLabel(m.month, locale)}</span>{less(m.amount)}</li>)}
      </ul>
      <div className="flex items-center justify-between gap-3 border-t border-line pt-3 font-black"><span>{t("الإجمالي")}</span>{less(late.amount)}</div>
    </Modal>
  );
}

export function StockBehind({ line, ...opened }: Opened & { line: StockLine }) {
  const { t, tf, en, named, lang } = useErpText();
  const cur = useCurrency();
  const { tenantTo } = useTenantNav();
  const can = useAuth((s) => s.can);
  const what = (m: Movement) => {
    if (m.transfer_number) return { text: tf("نقل {number}", { number: m.transfer_number }), to: can("inventory") ? `/inventory/transfers/${m.transfer_id}` : null };
    if (m.stocktake_id) return { text: tf("جرد رقم {number}", { number: m.stocktake_number ?? "" }), to: can("inventory:approve_count") ? `/inventory/stocktakes/${m.stocktake_id}` : null };
    return { text: m.kind === "damage" ? t("تالف") : m.ref_type === "count" ? t("جرد") : t("تسوية"), to: null };
  };
  return (
    <Behind<Movement> {...opened} path="/reports/profit/stock" line={line} empty={t("مفيش حركات بضاعة في الفترة دي")}
      differs="الدفاتر فيها {books} والحركات دي {here}. الفرق قيد اتكتب بالإيد، أو تكلفة اتعرفت في يوم تاني." row={(m) => {
        const from = what(m);
        return <>
          <div className="min-w-0">
            <p className="break-words font-semibold" lang={lang(named(m.name, m.name_en))}>{named(m.name, m.name_en)}</p>
            <p className="mt-1 text-xs text-muted">
              {from.to ? <Link to={tenantTo(from.to)} className="font-semibold text-primary underline underline-offset-4">{from.text}</Link> : from.text}
              <Facts of={[m.branch, dateTime(m.at), m.by_name]} />
            </p>
            {m.counted_at && <p className="mt-1 text-xs text-muted">{tf("شهرها كان مقفول، فاتحسبت يوم ما تكلفتها اتكتبت: {date}", { date: date(m.counted_at) })}</p>}
            {!m.transfer_id && !m.stocktake_id && m.note && t(m.note) !== from.text && <p className="mt-1 break-words text-xs text-muted" dir="auto">{m.note}</p>}
          </div>
          <div className="shrink-0 text-end">
            {m.value == null
              ? <p className="text-xs font-semibold text-amber-800 dark:text-amber-300">{t("من غير تكلفة")}</p>
              : <p className="num font-semibold">{moneyIn(behindAmount(line, m.value), cur)}</p>}
            <p className="mt-1 text-xs text-muted"><bdi className="num" dir="ltr">{D(m.qty).gt(0) ? "+" : ""}{qty(m.qty)}</bdi> <bdi>{unitName(m.unit, en)}</bdi></p>
          </div>
        </>;
      }} />
  );
}

const WHY: Record<ShiftBehind["kind"], string> = {
  closed: "عجز الدرج وقت العد", late_sale: "الفاتورة {ref} وصلت بعد إغلاق الوردية", never_taken: "دفعة من {ref} طلعت ما اتاخدتش", owed: "رجع لـ {ref} من خصم العجز",
  held: "فلوس كانت مكتوبة مع {ref}، واتحسبت عجز",
  salary: "عجز اتخصم من المرتبات",
};

const why = (x: ShiftBehind) => x.kind === "salary" && D(x.value).gt(0) ? "رجع في المرتبات من خصم العجز"
  : x.kind === "held" && !x.ref ? "فلوس كانت مكتوبة مع حد من الفريق، واتحسبت عجز" : WHY[x.kind];

export function ShiftsBehind(opened: Opened) {
  const { t, tf, locale } = useErpText();
  const cur = useCurrency();
  const what = (x: ShiftBehind) => {
    if (x.kind === "salary") return tf("مرتبات {month}", { month: monthLabel(x.ref ?? "", locale) });
    return x.cashier ? tf("وردية {who}", { who: `\u2068${x.cashier}\u2069` }) : t("وردية");
  };
  // Salaries and what is owed back are recorded on a day, with no time of it.
  const when = (x: ShiftBehind) => (x.kind === "salary" || x.kind === "owed" ? date : dateTime)(x.at);
  return (
    <Behind<ShiftBehind> {...opened} path="/reports/profit/shifts" line="shift_shortage" empty={t("مفيش عجز ورديات في الفترة دي")}
      differs="الدفاتر فيها {books} والورديات دي {here}. الفرق قيد اتكتب بالإيد، أو مرتبات شهر اتفتحت بعد اعتمادها." row={(x) => <>
        <div className="min-w-0">
          <p className="break-words font-semibold">{what(x)}</p>
          <p className="mt-1 text-xs text-muted">{tf(why(x), { ref: `\u2068${x.ref ?? ""}\u2069` })}<Facts of={[x.branch, when(x)]} /></p>
          {x.kind !== "closed" && x.closed_at && <p className="mt-1 text-xs text-muted">{tf("الوردية اتقفلت {when}", { when: dateTime(x.closed_at) })}</p>}
        </div>
        <p className="num shrink-0 font-semibold">{moneyIn(behindAmount("shift_shortage", x.value), cur)}</p>
      </>} />
  );
}
