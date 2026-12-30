import Decimal from "decimal.js";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { Button, Input } from "@/components/ui";
import { api } from "@/lib/api";
import { D, parseNumber } from "@/lib/format";
import { moneyIn, useCurrency } from "@app/lib/currency";
import MoneyTo, { OtherWay, useMoneyTo } from "../components/MoneyTo";
import PickTime from "./PickTime";
import type { DayRow, When } from "./types";
import { useChange } from "./useDay";
import { hour, oclock, useSay } from "./words";

type Sent = { fee?: string; amount: string; next: When | null; safe_id?: string | null; wallet_id?: string | null; warehouse_id?: string | null };

/** What a finished visit still owes, taken with the next appointment in one press. The price is asked only when nobody said it. */
/** `branch`: the page's, for a visit from before branches were kept. */
export default function PayPanel({ row, branch, today, onDone }: { row: DayRow; branch: string | null; today: string; onDone: () => void }) {
  const { L } = useSay();
  const cur = useCurrency();
  const to = useMoneyTo(row.warehouse_id ?? branch);
  const [fee, setFee] = useState("");
  const [part, setPart] = useState<string | null>(null);
  const [back, setBack] = useState(false);
  const [next, setNext] = useState<When | null>(null);
  const visit = useRef<HTMLDivElement>(null);
  useEffect(() => { if (back) visit.current?.scrollIntoView?.({ block: window.innerWidth < 1024 ? "start" : "nearest" }); }, [back]); // it opens below what a phone shows
  const unpriced = row.fee === null && !row.lines.length;
  const price = unpriced ? parseNumber(fee, 2) : null;
  const insurer = price && D(row.insured).gt(0) ? price.times(D(row.insured)).div(100).toDecimalPlaces(2, Decimal.ROUND_HALF_UP) : null;
  const left = unpriced ? (price && insurer ? price.minus(insurer) : price) : D(row.left);
  const taking = part === null ? left : parseNumber(part, 2);
  const tooMuch = !!taking && !!left && taking.gt(left);
  const ready = !!left && !!taking && !tooMuch && (taking.gt(0) ? to.ready : left.eq(0) || !!next);
  const collect = useChange<Sent, { left: string }>(
    (sent) => api.post(`/clinic/day/${row.id}/collect`, sent),
    (sent, got) => {
      const booked = sent.next ? L(` والمعاد الجاي ${oclock(sent.next.time)}`, `, next visit at ${oclock(sent.next.time)}`) : "";
      return D(got.left).gt(0) ? L(`اتحصّل، وباقي ${moneyIn(got.left, cur)}${booked}`, `Taken, ${moneyIn(got.left, cur)} still to pay${booked}`) : L(`اتحصّل${booked}`, `Taken${booked}`);
    },
    onDone,
  );
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (ready && !collect.isPending) collect.mutate({ ...(price && { fee: price.toFixed(2) }), amount: taking.toFixed(2), next,
      ...(taking.gt(0) && to.fields), ...(!row.warehouse_id && { warehouse_id: branch }) });
  };
  const line = (what: string, amount: string, quiet = false) => (
    <div key={what} className={`flex items-baseline justify-between gap-4 border-b border-line px-4 py-3 ${quiet ? "text-muted" : ""}`}>
      <dt className="min-w-0">{what}</dt><dd className="num shrink-0">{amount}</dd>
    </div>
  );

  return (
    <form onSubmit={submit}>
      <p className="px-4 pb-3 text-sm text-muted">
        {row.doctor_name}{row.since && L(` · الكشف خلص ${hour(row.since)}`, ` · ended ${hour(row.since)}`)}
        {row.phone && <> · <a href={`tel:${row.phone}`} dir="ltr" className="num underline-offset-4 hover:underline">{row.phone}</a></>}
      </p>
      {unpriced ? (
        <div className="border-y border-line px-4 py-3">
          <label htmlFor="day-fee" className="font-semibold">{L("سعر الكشف", "Price of the visit")}</label>
          <p className="text-sm text-muted">{L("محدش كتبه لسه. لو مجاني، اكتب 0.", "Nobody wrote it yet. If it's free, write 0.")}</p>
          <Input id="day-fee" inputMode="decimal" autoComplete="off" value={fee} onChange={(e) => setFee(e.target.value)} className="num mt-2 h-11 w-36" />
          {insurer && <p className="mt-2 text-sm text-muted">{L(`على شركة التأمين ${moneyIn(insurer, cur)}`, `The insurer pays ${moneyIn(insurer, cur)}`)}</p>}
        </div>
      ) : (
        <dl className="border-t border-line">
          {row.lines.length ? row.lines.map((l) => line(l.what, moneyIn(l.amount, cur))) : line(L("الكشف", "Visit"), moneyIn(row.fee, cur))}
          {D(row.insurer).gt(0) && line(L("على شركة التأمين", "Paid by the insurer"), moneyIn(D(row.insurer).neg(), cur), true)}
          {D(row.paid).gt(0) && line(L("اتدفع قبل كده", "Paid before"), moneyIn(D(row.paid).neg(), cur), true)}
          <div className="flex items-baseline justify-between gap-4 border-b border-line bg-secondary px-4 py-3 text-lg font-semibold">
            <dt>{L("الباقي", "Still to pay")}</dt><dd className="num">{moneyIn(row.left, cur)}</dd>
          </div>
        </dl>
      )}
      <div className="px-4 py-3">
        {part === null ? (
          <div className="-mx-3 flex flex-wrap">
            <Button type="button" variant="ghost" className="h-11 text-primary" disabled={!left || left.eq(0)} onClick={() => setPart("")}>{L("جزء بس", "Only a part")}</Button>
            <OtherWay to={to} className="h-11 text-primary" disabled={!left || left.eq(0)} />
          </div>
        ) : (
          <>
            <label htmlFor="day-part" className="font-semibold">{L("المدفوع دلوقتي", "Paid now")}</label>
            <div className="mt-2 flex items-center gap-2">
              <Input id="day-part" autoFocus inputMode="decimal" autoComplete="off" value={part} onChange={(e) => setPart(e.target.value)} className="num h-11 w-36" aria-invalid={tooMuch} />
              <Button type="button" variant="ghost" className="h-11 text-primary" onClick={() => setPart(null)}>{L("كل الباقي", "All of it")}</Button>
            </div>
            <OtherWay to={to} className="-mx-3 mt-1 h-11 text-primary" />
            {tooMuch && <p role="alert" className="mt-2 text-sm text-destructive-ink">{L("أكتر من الباقي.", "That's more than what is still to pay.")}</p>}
          </>
        )}
      </div>
      {taking?.gt(0) && <div className="border-t border-line px-4 py-3"><MoneyTo id="day-to" to={to} /></div>}
      <div ref={visit} className={`border-t border-line px-4 py-3 ${back ? "max-lg:min-h-96" : "flex items-center justify-between gap-3"}`}>
        <h3 className="font-semibold">{L("المعاد الجاي", "Next visit")}</h3>
        {back ? <div className="mt-3"><PickTime id="day-next" doctor={row.doctor_user_id} doctorName={row.doctor_name} today={today} value={next} onPick={setNext} ahead /></div>
          : <Button type="button" variant="outline" className="h-11" onClick={() => setBack(true)}>{L("احجز معاد", "Book one")}</Button>}
      </div>
      <div className="sticky bottom-0 z-10 border-t border-line bg-card px-4 pt-3 pb-[max(1rem,env(safe-area-inset-bottom))]">
        <Button type="submit" className="h-12 w-full text-base font-semibold" disabled={!ready || collect.isPending}>
          {taking?.gt(0) ? (to.asks ? L(`حصّل ${moneyIn(taking, cur)}`, `Take ${moneyIn(taking, cur)}`) : L(`حصّل ${moneyIn(taking, cur)} كاش`, `Take ${moneyIn(taking, cur)} in cash`)) : next ? "" : L("تمام", "Done")}
          {next && (taking?.gt(0) ? L(` واحجز ${oclock(next.time)}`, ` and book ${oclock(next.time)}`) : L(`احجز ${oclock(next.time)}`, `Book ${oclock(next.time)}`))}
        </Button>
      </div>
    </form>
  );
}
