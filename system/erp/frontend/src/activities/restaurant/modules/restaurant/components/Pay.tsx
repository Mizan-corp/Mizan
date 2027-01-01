// Taking the money for an order: the till's own payment step, with the restaurant's bill and the restaurant's save. The
// invoice, the money and the table are one step on the server, so an order is never paid and still owing here.
import { useState } from "react";
import { ArrowRight, Check, Printer } from "lucide-react";
import { ApiError, isUnreachable } from "@/lib/api";
import { Button } from "@/components/ui";
import { cn } from "@/lib/utils";
import { D, money } from "@/lib/format";
import { newLocalId } from "@app/lib/offline";
import { printReceipt } from "@app/lib/documents";
import { useErpText } from "@app/lib/erpStrings";
import { Amount } from "@activities/general/modules/pos/components/Amount";
import { AlreadyRecorded } from "@activities/general/modules/pos/components/AlreadyRecorded";
import { type PayBill, type Payment, PaymentPanel } from "@activities/general/modules/pos/components/PaymentPanel";
import { PAY_WORDS } from "@activities/general/modules/pos/payStrings";
import { asNotes, changeOf } from "@activities/general/modules/pos/paying";
import "@activities/general/modules/pos/tillStrings";
import type { Discount } from "@activities/general/modules/pos/lib";
import { type Due, type Order, ordersApi, type Paid, type SendBody, type Unsent } from "../ordersApi";
import type { DraftLine } from "../draft";
import { BillDiscount, type Less, useGive, useOver } from "./BillDiscount";
import { PrintBill } from "./PrintBill";
import { filled, mainButton, plain, useLineWords } from "./orderParts";

/** What is paid for. An `order` that others have paid of owes what is left. `send`: a takeaway the kitchen hasn't got, which goes to it with the money. */
export interface Owing { id: string; total: string; tax: string; lines: PayBill["lines"]; less: Less; send?: SendBody; order?: Order }

export function useOwing() {
  const words = useLineWords();
  const line = (x: { id: string; price: string }, qty: string, name: string, under: string) => ({ id: x.id, name, under: under || undefined, qty, amount: D(x.price).times(D(qty)).toFixed(2), off: "0" });
  return {
    ofOrder: (o: Order): Owing => ({ id: o.id, order: o, total: o.total, tax: o.tax, less: { before: o.before, discount: o.discount, old: o.bill_old }, lines: o.lines.filter((x) => x.state !== "cancelled").map((x) => line(x, x.qty, words.dish(x), words.under(x.options, x.note))) }),
    ofNew: (send: SendBody, lines: DraftLine[], due: Due): Owing => ({ id: send.id, total: due.total, tax: due.tax, less: { before: due.before, discount: null }, send, lines: lines.map((x) => line(x, String(x.qty), words.dish(x), words.under(x.picked, x.note))) }),
  };
}

const presses = new Map<string, string>();
/** The payment of an order, as this device knows it: a second tap, and a try after an answer that never came, are the same one. */
export function pressOf(order: string) {
  if (!presses.has(order)) presses.set(order, newLocalId());
  return presses.get(order)!;
}

/** That one is recorded: the next payment is another. */
export const forgetPress = (order: string) => void presses.delete(order);

const same = (a: { method: string; amount: string; wallet_id?: string | null }[], b: typeof a) => {
  const read = (all: typeof a) => all.map((p) => `${p.method}:${p.wallet_id ?? ""}:${D(p.amount).toFixed(2)}`).sort().join("|");
  return read(a) === read(b);
};

export function Pay({ owing: asked, title, inSheet, branch, back, onBack, onPaid, onClose, onChanged, onUnsent }: {
  owing: Owing; title: string; branch: string;
  /** The phone's sheet, which has the title already. */
  inSheet?: boolean;
  /** Where `onBack` leads, when it isn't the order. */
  back?: string;
  onBack: () => void;
  onPaid: (paid: Paid) => void;
  /** It is paid, and has been read. */
  onClose: () => void;
  /** Not paid as far as this device knows: ask for the order again. `lost`: no answer came, so it may have been. */
  onChanged: (lost: boolean) => void;
  onUnsent?: (lines: Unsent[], message: string) => void;
}) {
  const { t, tf } = useErpText();
  const [done, setDone] = useState<{ paid: Paid; payment: Payment; sent: { method: string; amount: string; wallet_id?: string }[]; total: string; shared: boolean } | null>(null);
  // A takeaway that isn't sent has its discount here only, until it goes to the kitchen with the money.
  const [mine, setMine] = useState<Pick<Owing, "total" | "tax" | "less"> | null>(null);
  const owing = asked.send && mine ? { ...asked, ...mine } : asked;
  const give = useGive(branch, asked);
  const over = useOver()(owing.less.discount);
  if (done) return <Done {...done} title={inSheet ? undefined : title} onClose={onClose} />;

  const { before, discount } = owing.less;
  const setDiscount = async (d: Discount | null) => {
    if (!asked.send) return give(d);
    const due = await ordersApi.price(asked.send, d);
    setMine({ total: due.total, tax: due.tax, less: { before: due.before, discount: d && { ...d, off: due.off, by: null, at: null, over: false, most: "0" } } });
  };
  const earlier = D(owing.order?.already_paid), shared = earlier.gt(0);
  const bill: PayBill = {
    key: pressOf(owing.id), warehouseId: branch, total: D(owing.total).minus(earlier).toFixed(2), invoiceTotal: shared ? owing.total : undefined, lines: owing.lines,
    extras: D(owing.tax).gt(0) ? [{ name: t("ضريبة القيمة المضافة"), amount: owing.tax }] : undefined,
    discount: discount && { kind: discount.kind, value: D(discount.value).toString() }, setDiscount: shared ? undefined : setDiscount,
  };
  const save = async (payment: Payment) => {
    const sent = [...payment.parts.map((p) => ({ method: p.method as string, amount: p.amount, wallet_id: p.wallet_id, safe_id: p.safe_id })), ...(D(payment.onAccount).gt(0) ? [{ method: "credit", amount: payment.onAccount }] : [])];
    try {
      const paid = await ordersApi.pay(owing.id, { request_id: bill.key, total: owing.total, paid: shared ? earlier.toFixed(2) : undefined, customer_id: payment.customerId, payments: sent, send: owing.send, discount: owing.send && bill.discount });
      setDone({ paid, payment, sent, total: bill.total, shared });
      onPaid(paid);
      return { id: paid.sale_id, number: paid.invoice_number, already: paid.already_recorded };
    } catch (e) {
      const lines = e instanceof ApiError && (e.body as { lines?: Unsent[] } | undefined)?.lines;
      if (lines) onUnsent?.(lines, (e as Error).message);
      else onChanged(isUnreachable(e));
      throw e;
    }
  };
  return (
    <>
      <button type="button" onClick={onBack} className="flex min-h-11 shrink-0 items-center gap-1.5 self-start font-semibold text-primary"><ArrowRight className="size-4.5 ltr:rotate-180" aria-hidden />{back ?? t("ارجع للطلب")}</button>
      <PaymentPanel key={bill.key} bill={{ ...bill, title: inSheet ? undefined : title }} stop={over} above={shared ? <p className="text-muted-foreground">{tf("الأخير. الحساب {total}، اتدفع {paid}", { total: plain(owing.total), paid: plain(earlier.toFixed(2)) })}</p> : (give) => <BillDiscount {...owing.less} before={before} paying onGive={give}
        print={owing.order && <PrintBill order={owing.order} onAsked={() => onChanged(false)} className="h-11 shrink-0 bg-card text-foreground" />} />} save={save} onSaved={() => undefined /* Done says it */} />
    </>
  );
}

/** The change is what the cashier needs now, so it is the biggest thing here, as on the till. */
function Done({ paid, payment, sent, total, shared, title, onClose }: { paid: Paid; payment: Payment; sent: { method: string; amount: string; wallet_id?: string }[]; total: string; shared: boolean; title?: string; onClose: () => void }) {
  const { t, tf } = useErpText(PAY_WORDS);
  const change = changeOf(payment.parts), account = D(payment.onAccount);
  const got = payment.parts.reduce((s, p) => s.plus(p.received ?? p.amount), D(0));
  const before = paid.already_recorded && !same(paid.payments.filter((p) => p.method !== "held"), sent);
  return (
    <div role="status" className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto">
      {title && <h2 className="text-xl font-bold">{title}</h2>}
      {before ? (<>
        <p className="text-lg font-bold text-warning-ink">{t("الطلب ده اتدفع قبل كده")}</p>
        <AlreadyRecorded number={paid.invoice_number} items={paid.order.lines.filter((x) => x.state !== "cancelled").length} paid={paid.payments} customer={null} missing={[]} wallet={() => undefined} />
      </>) : (<>
        <p className="flex flex-wrap items-center gap-2 text-lg font-bold text-success-ink"><Check className="size-5.5" aria-hidden />{t("اتدفع")} <bdi dir="ltr" className="num">{paid.invoice_number}</bdi></p>
        <div className="border-y-2 border-foreground py-4">
          <p className="text-lg font-semibold">{account.gt(0) ? t("على حساب العميل") : change.gt(0) ? t("ادّي العميل") : t("المبلغ كامل")}</p>
          <Amount v={account.gt(0) ? account : change.gt(0) ? change : D(total).minus(payment.rounding)} className="text-6xl leading-tight" />
          {change.gt(0) && <p className="text-xl"><span className="num">{asNotes(change)}</span></p>}
        </div>
        {change.gt(0) && <p className="text-muted-foreground">{tf(shared ? "استلمت {got} · المطلوب {total}" : "استلمت {got} · الفاتورة {total}", { got: money(got), total: money(total) })}</p>}
        {shared && <p>{tf("الحساب كله اتدفع: {total}", { total: money(paid.total) })}</p>}
        {paid.order.kind === "table" && !paid.order.handed_over && <p>{t("لسه ليهم أكل ما وصلش. الترابيزة تفضى لما تقول إنه وصلهم.")}</p>}
      </>)}
      <div className="mt-auto flex flex-wrap gap-2 pt-1">
        <Button type="button" variant="outline" className="h-12 flex-1 text-base" onClick={() => void printReceipt(paid.sale_id)}><Printer className="size-5" aria-hidden />{t("اطبع الإيصال")}</Button>
        <Button type="button" className="h-12 flex-1 text-base" onClick={onClose}>{t("تمام")}</Button>
      </div>
    </div>
  );
}

/** «ادفع 1,045». */
export function PayButton({ total, disabled, onClick }: { total: string; disabled?: boolean; onClick: () => void }) {
  const { t } = useErpText();
  return (
    <button type="button" disabled={disabled} onClick={onClick} className={cn(mainButton, filled, "justify-between")}>
      <span>{t("ادفع")}</span><span className="num text-2xl lg:text-3xl">{plain(total)}</span>
    </button>
  );
}
